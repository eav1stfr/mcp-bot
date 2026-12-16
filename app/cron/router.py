import logging

from fastapi import APIRouter

from app.common.dependencies import DBSessionDep
from app.cron.constants import CLEANUP_PATH
from app.cron.dependencies import VerifyCronSecret
from app.cron.schemas import CleanupRetrieve
from app.cron.service import Service

_logger = logging.getLogger(__name__)

cron_router = APIRouter(tags=["cron"])


@cron_router.get(
    CLEANUP_PATH,
    dependencies=[VerifyCronSecret],
    include_in_schema=False,
)
def cleanup(session: DBSessionDep) -> CleanupRetrieve:
    """Called once a day by Vercel's cron (see vercel.json).

    GET, because that's the only method Vercel's cron sends.
    """
    result = Service(session).cleanup()
    _logger.info("Cleanup deleted %s", result.model_dump())
    return result
