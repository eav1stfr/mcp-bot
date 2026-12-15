import logging

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from app.bot.client import bot, dp
from app.bot.constants import WEBHOOK_PATH
from app.bot.dependencies import UpdateActorDep, UpdateDep, VerifyWebhookSecret
from app.bot.repository import ProcessedUpdateRepository
from app.common.dependencies import DBSessionDep

_logger = logging.getLogger(__name__)

telegram_router = APIRouter(tags=["telegram"])


@telegram_router.post(
    WEBHOOK_PATH,
    dependencies=[VerifyWebhookSecret],
    include_in_schema=False,
)
async def telegram_webhook(
    update: UpdateDep, actor: UpdateActorDep, session: DBSessionDep
) -> dict[str, bool]:
    """Handle one update inside the request.

    Always answers 200 once the secret checks out: any other status makes
    Telegram deliver the update again. Strangers are ignored without a
    reply.
    """
    if update is None or actor is None:
        return {"ok": True}

    repo = ProcessedUpdateRepository(session)
    if not await run_in_threadpool(repo.claim, update.update_id):
        return {"ok": True}

    try:
        await dp.feed_update(bot, update, actor=actor, session=session)
    except Exception:
        _logger.exception("Update %s failed", update.update_id)
    return {"ok": True}
