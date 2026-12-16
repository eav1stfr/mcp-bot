import logging

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.filters import Command, CommandObject, CommandStart
from aiogram.filters.callback_data import CallbackData
from aiogram.types import CallbackQuery, ErrorEvent, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from fastapi import HTTPException
from sqlmodel import Session
from starlette.concurrency import run_in_threadpool

from app.actions.service import Service as ActionsService
from app.agent.service import Service as AgentService
from app.bot.constants import COMMANDS, START_MESSAGE, BotErrorMessage
from app.bot.utils import (
    format_actions,
    format_movies,
    format_places,
    format_wishlist,
)
from app.movies.service import Service as MoviesService
from app.places.service import Service as PlacesService
from app.users.constants import Person
from app.users.models import User
from app.users.repository import UserRepository
from app.wishlists.service import Service as WishlistsService

_logger = logging.getLogger(__name__)

handlers_router = Router(name="commands")

# Every handler gets `actor` and `session` from the webhook route through
# dp.feed_update. Services are sync, so they run in the threadpool.


@handlers_router.message(CommandStart())
async def start(message: Message, actor: User, session: Session) -> None:
    partner = (
        await run_in_threadpool(UserRepository(session).get, actor.partner_id)
        if actor.partner_id
        else None
    )
    commands = "\n".join(f"/{name} - {text}" for name, text in COMMANDS.items())
    await message.answer(
        START_MESSAGE.format(
            name=actor.name,
            partner=partner.name if partner else "your partner",
            commands=commands,
        )
    )


@handlers_router.message(Command("wishlist"))
async def wishlist(
    message: Message, command: CommandObject, actor: User, session: Session
) -> None:
    """`/wishlist` is mine, `/wishlist partner` is theirs"""
    arg = (command.args or "").strip().lower()
    person = Person.PARTNER if arg == Person.PARTNER else Person.ME
    result = await run_in_threadpool(
        WishlistsService(session).get_wishlist, actor, person
    )
    await message.answer(format_wishlist(result))


@handlers_router.message(Command("movies"))
async def movies(message: Message, session: Session) -> None:
    result = await run_in_threadpool(MoviesService(session).list_movies, None)
    await message.answer(format_movies(result))


@handlers_router.message(Command("places"))
async def places(message: Message, session: Session) -> None:
    result = await run_in_threadpool(PlacesService(session).list_places, None)
    await message.answer(format_places(result))


@handlers_router.message(Command("actions"))
async def actions(message: Message, session: Session) -> None:
    result = await run_in_threadpool(
        ActionsService(session).list_actions, None, None, None
    )
    await message.answer(format_actions(result))


class ConfirmCallback(CallbackData, prefix="confirm"):
    """Button data: which proposed delete, and Delete or Cancel"""
    id: int
    approve: bool


@handlers_router.message(F.text & ~F.text.startswith("/"))
async def free_text(message: Message, actor: User, session: Session) -> None:
    """Anything that isn't a command goes to the agent"""
    await message.bot.send_chat_action(message.chat.id, ChatAction.TYPING)
    reply = await run_in_threadpool(
        AgentService(session).reply, actor, message.chat.id, message.text
    )
    await message.answer(reply.text)

    for confirmation in reply.confirmations:
        keyboard = InlineKeyboardBuilder()
        keyboard.button(
            text="Delete",
            callback_data=ConfirmCallback(id=confirmation.id, approve=True),
        )
        keyboard.button(
            text="Cancel",
            callback_data=ConfirmCallback(id=confirmation.id, approve=False),
        )
        await message.answer(
            confirmation.description, reply_markup=keyboard.as_markup()
        )


@handlers_router.callback_query(ConfirmCallback.filter())
async def confirm(
    query: CallbackQuery,
    callback_data: ConfirmCallback,
    actor: User,
    session: Session,
) -> None:
    text = await run_in_threadpool(
        AgentService(session).resolve_confirmation,
        actor,
        callback_data.id,
        callback_data.approve,
    )
    await query.answer()
    # Replacing the text also removes the buttons, so they can't be
    # pressed twice
    if isinstance(query.message, Message):
        await query.message.edit_text(text)


@handlers_router.errors()
async def on_error(event: ErrorEvent) -> None:
    """Tell the user something failed instead of going silent.

    Services raise HTTPException with a message meant for people, such as
    "User has no partner linked"; anything else is a bug and gets a
    generic reply.
    """
    error = event.exception
    if isinstance(error, HTTPException):
        text = str(error.detail)
    else:
        _logger.error(
            "Update %s failed", event.update.update_id, exc_info=error
        )
        text = BotErrorMessage.UNEXPECTED

    if event.update.message is not None:
        await event.update.message.answer(text)
    elif event.update.callback_query is not None:
        await event.update.callback_query.answer(text, show_alert=True)
