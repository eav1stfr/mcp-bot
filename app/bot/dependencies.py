import hmac
import logging
from typing import Annotated, Any

from aiogram.types import Update
from fastapi import Body, Depends, Header
from pydantic import ValidationError

from app.bot.client import bot
from app.bot.constants import SECRET_HEADER, BotErrorMessage
from app.common.dependencies import DBSessionDep
from app.common.exceptions import Unauthorized
from app.config.bot_config import config
from app.users.models import User
from app.users.repository import UserRepository

_logger = logging.getLogger(__name__)


def verify_webhook_secret(
    secret: Annotated[str | None, Header(alias=SECRET_HEADER)] = None,
) -> None:
    """Refuse a request that didn't come from Telegram.

    Raising is fine here: Telegram always sends the right secret, so only
    a forged request gets the 401.
    """
    expected = config.TELEGRAM_WEBHOOK_SECRET.get_secret_value()
    if secret is None or not hmac.compare_digest(
        secret.encode(), expected.encode()
    ):
        raise Unauthorized(BotErrorMessage.INVALID_SECRET)


def get_update(raw: Annotated[dict[str, Any], Body()]) -> Update | None:
    """The update, bound to the bot so handlers can call message.answer().

    None if it can't be parsed: a 422 would make Telegram redeliver it
    forever.
    """
    try:
        return Update.model_validate(raw, context={"bot": bot})
    except ValidationError:
        _logger.warning("Dropped an update that failed validation")
        return None


UpdateDep = Annotated[Update | None, Depends(get_update)]


def get_update_actor(update: UpdateDep, session: DBSessionDep) -> User | None:
    """The known user who sent the update; None for anyone else.

    Unlike the REST API's get_actor this doesn't raise: the webhook must
    answer 200 even to strangers, or Telegram keeps redelivering.
    """
    if update is None:
        return None
    event = update.message or update.callback_query
    if event is None or event.from_user is None:
        return None
    return UserRepository(session).get_by_telegram_id(event.from_user.id)


UpdateActorDep = Annotated[User | None, Depends(get_update_actor)]
VerifyWebhookSecret = Depends(verify_webhook_secret)
"""Route dependency: the request carries Telegram's secret header"""
