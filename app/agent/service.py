import json
import logging
from dataclasses import dataclass
from functools import cache
from typing import Any

from openai import OpenAI
from openai.types.responses import Response, ResponseFunctionToolCall
from sqlmodel import Session

from app.actions.service import Service as ActionsService
from app.agent.constants import AgentMessage, ConfirmAction
from app.agent.models import PendingConfirmation
from app.agent.prompts import build_system_prompt
from app.agent.repository import (
    ChatMessageRepository,
    PendingConfirmationRepository,
)
from app.agent.tools import TOOLS, ToolContext, run_tool
from app.common.utils import ensure_timezone_aware, get_now_utc
from app.config.agent_config import config
from app.movies.service import Service as MoviesService
from app.places.service import Service as PlacesService
from app.users.models import User
from app.users.repository import UserRepository
from app.wishlists.service import Service as WishlistsService

_logger = logging.getLogger(__name__)

MAX_OUTPUT_TOKENS = 4000
"""A ceiling, reasoning included: replies are short and billed by use"""

PROMPT_CACHE_KEY = "couple-bot-agent"
"""Same key on every request, so OpenAI routes them to the same prompt
cache (tools and rules are identical each time)"""


@cache
def _client() -> OpenAI:
    """Built on first use, so the app starts without a key"""
    key = config.OPENAI_API_KEY
    return OpenAI(api_key=key.get_secret_value() if key else None)


@dataclass
class AgentReply:
    text: str
    confirmations: list[PendingConfirmation]
    """Deletes to show buttons for, after the text"""


class Service:
    """Turns a free-text message into tool calls and a reply"""

    def __init__(self, session: Session):
        self.session = session
        self.history_repo = ChatMessageRepository(session)
        self.confirmation_repo = PendingConfirmationRepository(session)
        self.user_repo = UserRepository(session)

    def reply(self, actor: User, chat_id: int, text: str) -> AgentReply:
        """Run one turn: up to AGENT_MAX_ITERATIONS model calls.

        Sync on purpose (the services are), so the bot runs it in the
        threadpool.
        """
        partner = (
            self.user_repo.get(actor.partner_id) if actor.partner_id else None
        )
        instructions = build_system_prompt(actor, partner)
        items: list[Any] = [
            {"role": m.role.value, "content": m.content}
            for m in self.history_repo.get_recent(
                chat_id, config.CHAT_HISTORY_LIMIT
            )
        ]
        items.append({"role": "user", "content": text})
        ctx = ToolContext(session=self.session, actor=actor)

        reply_text = AgentMessage.TOO_MANY_STEPS.value
        for _ in range(config.AGENT_MAX_ITERATIONS):
            response = _client().responses.create(
                model=config.LLM_MODEL,
                instructions=instructions,
                input=items,
                tools=TOOLS,
                reasoning={"effort": config.LLM_REASONING_EFFORT},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                prompt_cache_key=PROMPT_CACHE_KEY,
                # Nothing is kept on OpenAI's side; the reasoning comes back
                # encrypted and is sent again with the next call of the turn
                store=False,
                include=["reasoning.encrypted_content"],
            )
            self._log_usage(response)

            calls = [
                item
                for item in response.output
                if isinstance(item, ResponseFunctionToolCall)
            ]
            if not calls:
                reply_text = self._final_text(response)
                break

            # Reasoning and function_call items go back unchanged
            items.extend(response.output)
            for call in calls:
                content, is_error = self._run_call(ctx, call)
                _logger.info(
                    "Tool %s(%s) error=%s", call.name, call.arguments, is_error
                )
                items.append(
                    {
                        "type": "function_call_output",
                        "call_id": call.call_id,
                        "output": content,
                    }
                )

        self.history_repo.add_turn(chat_id, text, reply_text)
        return AgentReply(text=reply_text, confirmations=ctx.proposed)

    @staticmethod
    def _run_call(
        ctx: ToolContext, call: ResponseFunctionToolCall
    ) -> tuple[str, bool]:
        try:
            args = json.loads(call.arguments or "{}")
        except json.JSONDecodeError:
            return "Invalid input: arguments are not valid JSON", True
        if not isinstance(args, dict):
            return "Invalid input: arguments must be an object", True
        content, is_error = run_tool(ctx, call.name, args)
        # The Responses API has no error flag, so say it in the text
        return (f"Error: {content}" if is_error else content), is_error

    @staticmethod
    def _log_usage(response: Response) -> None:
        usage = response.usage
        if usage is None:
            return
        _logger.info(
            "Agent call: status=%s in=%s cached=%s out=%s reasoning=%s",
            response.status,
            usage.input_tokens,
            usage.input_tokens_details.cached_tokens,
            usage.output_tokens,
            usage.output_tokens_details.reasoning_tokens,
        )

    @staticmethod
    def _final_text(response: Response) -> str:
        if response.status != "completed":
            _logger.warning(
                "Agent stopped: %s %s",
                response.status,
                response.incomplete_details,
            )
        return response.output_text.strip() or AgentMessage.NO_ANSWER.value

    def resolve_confirmation(
        self, actor: User, confirmation_id: int, approve: bool
    ) -> str:
        """Carry out or drop a proposed delete; returns the text to show.

        Only the user it was proposed to can press its buttons, and only
        once: the row is deleted either way.
        """
        confirmation = self.confirmation_repo.get(confirmation_id)
        if (
            confirmation is None
            or confirmation.user_id != actor.id
            or ensure_timezone_aware(confirmation.expires_at) < get_now_utc()
        ):
            return AgentMessage.CONFIRMATION_GONE.value

        description = confirmation.description
        self.confirmation_repo.delete(confirmation.id)
        if not approve:
            return f"{description}\n{AgentMessage.CANCELLED}"

        self._delete(actor, confirmation)
        return f"{description}\nDeleted."

    def _delete(self, actor: User, confirmation: PendingConfirmation) -> None:
        target = confirmation.target_id
        match confirmation.action:
            case ConfirmAction.DELETE_WISHLIST_ITEM:
                WishlistsService(self.session).delete_item(actor, target)
            case ConfirmAction.DELETE_MOVIE:
                MoviesService(self.session).delete_movie(target)
            case ConfirmAction.DELETE_PLACE:
                PlacesService(self.session).delete_place(target)
            case ConfirmAction.DELETE_ACTION:
                ActionsService(self.session).delete_action(target)
