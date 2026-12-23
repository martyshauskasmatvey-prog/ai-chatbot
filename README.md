# AI Chatbot — многоязычный LLM-чат с веб-интерфейсом и мессенджерами

[![CI](https://github.com/martyshauskasmatvey-prog/ai-chatbot/actions/workflows/ci.yml/badge.svg)](.github/workflows/ci.yml)
![Python](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)

![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)

Полноценный чат-бот: локальная модель Hugging Face Transformers, потоковая выдача ответов (SSE),
несколько языков, постоянная история диалогов в SQLite и одновременно работающие интеграции
с **Telegram** и **Discord** на общей базе диалогов.

> **Демо-режим из коробки.** Если `torch`/`transformers` не установлены, бот автоматически
> отвечает локализованными демо-сообщениями — можно сразу проверить UI, API, SSE и ботов,
> не скачивая веса модели (`LLM_MODE=auto`).

## Возможности

- 💬 **Потоковые ответы** через Server-Sent Events (`/api/chat/stream`) с кнопкой «Стоп».
- 🌍 **5 языков** (RU / EN / DE / ES / ZH): системная подсказка модели + локализованный демо-режим.
- 💾 **SQLite-хранилище**: история не теряется при перезапуске и **общая для веба, Telegram и Discord**.
- 🗂 **Управление диалогами**: список, переключение, удаление, копирование сообщений, метрики ответа.
- 🤖 **Интеграции**: Telegram (`/start`, `/clear`) и Discord (`!clear`) запускаются вместе с API одной командой.
- 🔒 **Лимит запросов** на IP (настраивается), валидация входных данных, `/api/health` со статусом модели.
- 🧪 **6 автотестов** API + CI (GitHub Actions:syntax check, unittest, `npm run build`).
- 🐳 **Docker / docker-compose** с volume для БД и healthcheck.

## Скриншот

![AI Chatbot — streaming-чат и история диалогов](docs/screenshot.png)

## Архитектура

```mermaid
flowchart LR
  subgraph Clients
    W[React + Vite<br/>SSE-чат]
    TG[Telegram]
    DC[Discord]
  end

  subgraph Backend[FastAPI / app.run]
    API[REST + SSE API]
    RL[Rate limiter]
    LLM[core/llm.py<br/>Transformers / Demo]
    STORE[core/storage.py<br/>SQLite WAL]
  end

  W -->|HTTP / SSE| API
  TG -->|python-telegram-bot| LLM
  DC -->|discord.py| LLM
  API --> RL --> LLM
  API --> STORE
  LLM --> STORE
  LLM -->|TextIteratorStreamer| API
```

## Быстрый старт

### Вариант А — предпросмотр без загрузки модели (демо-режим)

**Windows (one command):** run `start-dev.cmd` (opens API + Web in two terminals).

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install fastapi uvicorn pydantic-settings httpx
python -m app.run --api
```

Второй терминал:

```bash
cd frontend
npm install
npm run dev
```

Откройте http://localhost:5173 (API: http://localhost:8000/docs).

### Вариант Б — полноценная LLM

```bash
cd backend
pip install -r requirements.txt   # torch + transformers + боты
copy .env.example .env            # задайте MODEL_NAME, при желании токены ботов
python -m app.run --api --telegram --discord
```

Модель загружается **лениво** при первом запросе (по умолчанию `TinyLlama/TinyLlama-1.1B-Chat-v1.0`).
Для GPU задайте `DEVICE=cuda`.

### Docker

```bash
docker compose up --build
```

## API

| Метод | Путь | Описание |
| --- | --- | --- |
| `POST` | `/api/chat` | Ответ целиком + `latency_ms`, `tokens_approx`, `mode` |
| `POST` | `/api/chat/stream` | Поток SSE: `meta` → `delta`… → `done` / `error` |
| `GET` | `/api/conversations` | Список диалогов с числом сообщений |
| `GET` | `/api/conversations/{id}` | Сообщения диалога |
| `DELETE` | `/api/conversations/{id}` | Удалить диалог |
| `GET` | `/api/health` | Статус сервера, режим, загружена ли модель |

Пример:

```bash
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message":"Привет!","language":"ru"}'
```

## Конфигурация (`backend/.env`)

| Переменная | По умолчанию | Назначение |
| --- | --- | --- |
| `LLM_MODE` | `auto` | `auto` / `transformers` / `demo` |
| `MODEL_NAME` | `TinyLlama/TinyLlama-1.1B-Chat-v1.0` | Модель Hugging Face |
| `DEVICE` | `cpu` | `cpu` или `cuda` |
| `MAX_NEW_TOKENS` | `256` | Лимит генерации |
| `TEMPERATURE` / `TOP_P` | `0.7` / `0.9` | Параметры сэмплирования |
| `DATA_DIR` | `data` | Каталог с SQLite БД |
| `RATE_LIMIT_PER_MINUTE` | `60` | Лимит запросов к `/api/chat*` с IP |
| `CORS_ORIGINS` | `localhost:5173,127.0.0.1:5173` | Разрешённые источники |
| `TELEGRAM_BOT_TOKEN` | — | Токен Telegram-бота |
| `DISCORD_BOT_TOKEN` | — | Токен Discord-бота |

## Тесты

```bash
cd backend
python -m unittest discover -s tests -v     # 6 тестов API, SSE, CRUD, валидации, rate limit
cd ../frontend
npm run build                               # проверка сборки
```

## Структура

```text
01-ai-chatbot/
├── .github/workflows/ci.yml
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI + rate limiter
│   │   ├── run.py               # единый запуск API / Telegram / Discord
│   │   ├── config.py
│   │   ├── api/chat.py          # REST + SSE + CRUD
│   │   ├── core/llm.py          # Transformers, TextIteratorStreamer, демо-режим
│   │   ├── core/storage.py      # SQLite WAL
│   │   └── integrations/{telegram_bot,discord_bot}.py
│   ├── tests/test_api.py
│   ├── requirements.txt
│   └── Dockerfile
├── frontend/src/{App.jsx,styles.css,main.jsx}
├── docker-compose.yml
└── LICENSE
```

## Дорожная карта (roadmap)

- [ ] RAG: ответы по загруженным документам (FAISS / pgvector).
- [ ] Авторизация пользователей и персональные лимиты.
- [ ] Переключение моделей из интерфейса + сравнение ответов.
- [ ] Экспорт диалогов в Markdown/PDF.
- [ ] Метрики Prometheus / Grafana и структурированное логирование.

## Лицензия

[MIT](LICENSE).
