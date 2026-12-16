import hmac
from typing import Annotated

from fastapi import Depends, Header

from app.common.exceptions import Unauthorized
from app.config.cron_config import config
from app.cron.constants import CronErrorMessage


def verify_cron_secret(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Refuse a request that didn't come from Vercel's cron"""
    expected = f"Bearer {config.CRON_SECRET.get_secret_value()}"
    if authorization is None or not hmac.compare_digest(
        authorization.encode(), expected.encode()
    ):
        raise Unauthorized(CronErrorMessage.INVALID_SECRET)


VerifyCronSecret = Depends(verify_cron_secret)
