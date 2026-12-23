import asyncio
import json
import queue
import threading
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.core.llm import generate_reply, model_status, stream_reply
from app.core.storage import store

router = APIRouter(prefix="/api", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, max_length=64)
    language: str = Field(default="ru", pattern=r"^[a-z]{2}$")


class ChatResponse(BaseModel):
    conversation_id: str
    reply: str
    language: str
    mode: str
    latency_ms: int
    tokens_approx: int


def _prepare(payload: ChatRequest):
    conv = store.get_or_create(payload.conversation_id, payload.language, "web")
    store.append_message(conv.id, "user", payload.message)
    conv.add("user", payload.message)
    return conv


def _finalize(conv, reply: str, language: str, started: float) -> dict:
    store.append_message(conv.id, "assistant", reply)
    return {
        "conversation_id": conv.id,
        "reply": reply,
        "language": language,
        "mode": "demo" if model_status()["demo_active"] else "llm",
        "latency_ms": round((time.perf_counter() - started) * 1000),
        "tokens_approx": max(1, len(reply.split())),
    }


@router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    started = time.perf_counter()
    conv = _prepare(payload)
    try:
        reply = generate_reply(conv)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"LLM unavailable: {exc}") from exc
    return ChatResponse(**_finalize(conv, reply, payload.language, started))


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest):
    """Потоковый ответ в формате Server-Sent Events (meta / delta / done / error)."""
    started = time.perf_counter()
    conv = _prepare(payload)
    events: queue.Queue[tuple[str, str | None]] = queue.Queue()

    def produce():
        try:
            for chunk in stream_reply(conv):
                events.put(("delta", chunk))
            events.put(("done", None))
        except Exception as exc:
            events.put(("error", str(exc)))

    threading.Thread(target=produce, daemon=True).start()

    def sse(event: str, data: dict) -> str:
        return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"

    async def generator():
        yield sse("meta", {"conversation_id": conv.id, "language": payload.language})
        chunks: list[str] = []
        while True:
            kind, value = await asyncio.to_thread(events.get)
            if kind == "delta":
                chunks.append(value or "")
                yield sse("delta", {"text": value})
            elif kind == "error":
                yield sse("error", {"detail": value})
                return
            else:
                break
        result = _finalize(conv, "".join(chunks).strip(), payload.language, started)
        yield sse("done", result)

    return StreamingResponse(
        generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/conversations")
def list_conversations() -> list[dict]:
    return store.list_conversations()


@router.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> dict:
    rows = store.get_messages(conversation_id)
    if not rows:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"conversation_id": conversation_id, "messages": rows}


@router.delete("/conversations/{conversation_id}")
def delete_conversation(conversation_id: str) -> dict:
    if not store.delete(conversation_id):
        raise HTTPException(status_code=404, detail="Conversation not found")
    return {"deleted": conversation_id}


@router.get("/health")
def health() -> dict:
    return {"status": "ok", "version": "0.2.0", **model_status()}
