"""Discord-бот: общая история с веб-чатом хранится в SQLite.

Запуск: python -m app.integrations.discord_bot
"""

import asyncio

import discord

from app.config import settings
from app.core.llm import generate_reply
from app.core.storage import store

intents = discord.Intents.default()
intents.message_content = True
client = discord.Client(intents=intents)


@client.event
async def on_ready() -> None:
    print(f"Discord bot ready as {client.user}")


@client.event
async def on_message(message: discord.Message) -> None:
    if message.author == client.user or message.author.bot:
        return
    if message.content.strip() == "!clear":
        store.delete(f"dc-{message.author.id}")
        await message.channel.send("История диалога очищена 🧹")
        return
    conv = store.get_or_create(f"dc-{message.author.id}", "ru", "discord")
    conv.add("user", message.content)
    store.append_message(conv.id, "user", message.content)
    reply = await asyncio.to_thread(generate_reply, conv)
    store.append_message(conv.id, "assistant", reply)
    # Лимит Discord — 2000 символов на сообщение
    await message.channel.send(reply[:2000] or "...")


def main() -> None:
    if not settings.discord_bot_token:
        raise RuntimeError("DISCORD_BOT_TOKEN не задан в .env")
    client.run(settings.discord_bot_token)


if __name__ == "__main__":
    main()
