from aiogram import Bot, Dispatcher

from app.bot.handlers import handlers_router
from app.config.bot_config import config

bot = Bot(token=config.TELEGRAM_BOT_TOKEN.get_secret_value())
"""Its HTTP session opens on the first call and is closed in the app's
lifespan"""

dp = Dispatcher()
dp.include_router(handlers_router)
