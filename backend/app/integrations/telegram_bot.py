"""Telegram-бот: общая история с веб-чатом хранится в SQLite.

Запуск: python -m app.integrations.telegram_bot
"""

import asyncio

from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, filters

from app.config import settings
from app.core.llm import generate_reply
from app.core.storage import store


async def start(update: Update, context) -> None:
    await update.message.reply_text("Привет! Я AI-ассистент. Напиши сообщение 🤖")


async def clear(update: Update, context) -> None:
    store.delete(f"tg-{update.effective_user.id}")
    await update.message.reply_text("История диалога очищена 🧹")


async def handle_message(update: Update, context) -> None:
    conv = store.get_or_create(f"tg-{update.effective_user.id}", "ru", "telegram")
    conv.add("user", update.message.text)
    store.append_message(conv.id, "user", update.message.text)
    reply = await asyncio.to_thread(generate_reply, conv)
    store.append_message(conv.id, "assistant", reply)
    await update.message.reply_text(reply[:4000] or "...")


def main() -> None:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN не задан в .env")
    app = Application.builder().token(settings.telegram_bot_token).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("clear", clear))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    app.run_polling()


if __name__ == "__main__":
    main()
