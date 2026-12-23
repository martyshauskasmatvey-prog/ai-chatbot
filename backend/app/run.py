"""Единый запуск API и/или ботов мессенджеров.

Примеры:
    python -m app.run --api
    python -m app.run --api --telegram --discord
"""

import argparse
import threading

import uvicorn

from app.config import settings


def _start_telegram() -> None:
    from app.integrations.telegram_bot import main

    main()


def _start_discord() -> None:
    from app.integrations.discord_bot import main

    main()


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Chatbot launcher")
    parser.add_argument("--api", action="store_true", help="Запустить FastAPI")
    parser.add_argument("--telegram", action="store_true", help="Запустить Telegram-бота")
    parser.add_argument("--discord", action="store_true", help="Запустить Discord-бота")
    args = parser.parse_args()
    if not any(vars(args).values()):
        args.api = True

    threads = []
    if args.telegram:
        threads.append(threading.Thread(target=_start_telegram, name="telegram", daemon=True))
    if args.discord:
        threads.append(threading.Thread(target=_start_discord, name="discord", daemon=True))
    for t in threads:
        t.start()

    if args.api:
        uvicorn.run("app.main:app", host=settings.api_host, port=settings.api_port)
    else:
        for t in threads:
            t.join()


if __name__ == "__main__":
    main()
