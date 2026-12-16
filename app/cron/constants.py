from enum import StrEnum

CLEANUP_PATH = "/cron/cleanup"
"""Must match `path` in vercel.json exactly: Vercel's cron doesn't follow
redirects, and the app doesn't redirect slashes"""


class CronErrorMessage(StrEnum):
    INVALID_SECRET = "Invalid cron secret"  # noqa: S105
