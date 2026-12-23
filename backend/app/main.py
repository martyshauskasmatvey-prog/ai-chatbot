from collections import defaultdict, deque
from contextlib import asynccontextmanager
from time import monotonic

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.chat import health as api_health
from app.api.chat import router as chat_router
from app.config import settings
from app.core.storage import store


class RateLimiter:
    """Простой скользящий лимит запросов на IP для /api/chat*."""

    def __init__(self, max_per_minute: int) -> None:
        self.max_per_minute = max_per_minute
        self.hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str) -> bool:
        now = monotonic()
        bucket = self.hits[key]
        while bucket and now - bucket[0] > 60:
            bucket.popleft()
        if len(bucket) >= self.max_per_minute:
            return False
        bucket.append(now)
        return True


limiter = RateLimiter(settings.rate_limit_per_minute)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    store.close()


app = FastAPI(
    title="AI Chatbot",
    description="Многоязычный LLM-чат с веб-интерфейсом, SSE-потоком и интеграциями с Telegram/Discord",
    version="0.2.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def rate_limit(request: Request, call_next):
    if request.url.path.startswith("/api/chat"):
        client = request.client.host if request.client else "unknown"
        if not limiter.check(client):
            return JSONResponse(
                status_code=429,
                content={"detail": "Слишком много запросов. Повторите через минуту."},
                headers={"Retry-After": "60"},
            )
    return await call_next(request)


app.include_router(chat_router)


@app.get("/health", include_in_schema=False)
def root_health():
    """Алиас для оркестраторов и проб готовности."""
    return api_health()
