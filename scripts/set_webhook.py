"""Point Telegram at the webhook and set the bot's command menu.

Usage:
    uv run python -m scripts.set_webhook https://<public host>
    uv run python -m scripts.set_webhook --info
    uv run python -m scripts.set_webhook --delete

Run it again whenever the public URL or TELEGRAM_WEBHOOK_SECRET changes.
"""
import argparse
import asyncio

from aiogram import Bot
from aiogram.types import BotCommand

from app.bot.constants import ALLOWED_UPDATES, COMMANDS, WEBHOOK_PATH
from app.config.bot_config import config


async def run(args: argparse.Namespace) -> None:
    async with Bot(config.TELEGRAM_BOT_TOKEN.get_secret_value()) as bot:
        if args.delete:
            await bot.delete_webhook()
            print("Webhook deleted")
        elif args.base_url:
            url = args.base_url.rstrip("/") + WEBHOOK_PATH
            await bot.set_webhook(
                url,
                secret_token=config.TELEGRAM_WEBHOOK_SECRET.get_secret_value(),
                allowed_updates=ALLOWED_UPDATES,
                drop_pending_updates=args.drop_pending,
            )
            await bot.set_my_commands(
                [
                    BotCommand(command=name, description=text)
                    for name, text in COMMANDS.items()
                ]
            )
            print(f"Webhook set to {url}")

        info = await bot.get_webhook_info()
        print(
            f"url={info.url or '-'} pending={info.pending_update_count} "
            f"last_error={info.last_error_message or '-'}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("base_url", nargs="?", help="e.g. https://x.vercel.app")
    group.add_argument("--delete", action="store_true")
    group.add_argument("--info", action="store_true")
    parser.add_argument(
        "--drop-pending",
        action="store_true",
        help="discard updates Telegram queued while no webhook was set",
    )
    asyncio.run(run(parser.parse_args()))


if __name__ == "__main__":
    main()
