from enum import StrEnum

WEBHOOK_PATH = "/telegram/webhook"

SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"  # noqa: S105

ALLOWED_UPDATES = ["message", "callback_query"]
"""Update types the webhook asks Telegram for; the rest aren't sent"""

COMMANDS = {
    "wishlist": "your wishlist (/wishlist partner for your partner's)",
    "movies": "our movie list",
    "places": "places to visit",
    "actions": "date ideas",
}
"""Slash commands shown in Telegram's menu (set by scripts/set_webhook)
and listed at the end of the /start message"""

START_MESSAGE = """\
Hi, {name}!

This is our little shared space for everything we don't want to forget:

Wishlists: add things you'd love to get, and peek at what {partner} wants \
when you need a gift idea.
Movies: heard about a film you want to watch together? Save it here, and \
rate it after you've watched it.
Places: a café, a park, a city to visit someday. Keep them all in one \
list, and leave a review once you've been.
Date ideas: things to do together, marked indoor or outdoor and cheap or \
pricey, so when you're bored or out of money, just ask me for an idea.

You don't need commands, just write to me like to a friend:
• "add Dune 2 to our movies"
• "what's on {partner}'s wishlist?"
• "I give Dune 2 an 8"
• "we want to be outside and have no money, any ideas?"

I understand Russian too.

Quick lists:
{commands}"""
"""Greeting for /start; plain text, so names need no escaping"""


class BotErrorMessage(StrEnum):
    INVALID_SECRET = "Invalid webhook secret"  # noqa: S105
    UNEXPECTED = "Something went wrong, try again."
