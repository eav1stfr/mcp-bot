from enum import StrEnum

WEBHOOK_PATH = "/telegram/webhook"

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"  # noqa: S105

ALLOWED_UPDATES = ["message", "callback_query"]
"""Update types the webhook asks Telegram for; the rest aren't sent"""

COMMANDS = {
    "wishlist": "My wishlist (/wishlist partner for theirs)",
    "movies": "Our movie list",
    "places": "Places to visit",
    "actions": "Date ideas",
}
"""Slash commands shown in Telegram's menu (set by scripts/set_webhook)"""


class BotErrorMessage(StrEnum):
    INVALID_SECRET = "Invalid webhook secret"  # noqa: S105
    UNEXPECTED = "Something went wrong, try again."
