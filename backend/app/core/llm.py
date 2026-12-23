"""Обёртка над локальной LLM из Hugging Face Transformers.

- Ленивая загрузка модели: сервер стартует мгновенно, модель грузится при первом запросе.
- Демо-режим: если зависимости/модель недоступны, возвращает локализованный ответ-заглушку,
  чтобы веб-интерфейс и интеграции можно было проверить без скачивания гигабайтов весов.
- Потоковая генерация (SSE) через TextIteratorStreamer.
"""

from __future__ import annotations

import importlib.util
import threading
from collections.abc import Iterator
from functools import lru_cache

from app.config import settings
from app.core.storage import Conversation

LANGUAGE_HINTS = {
    "ru": "Отвечай на русском языке.",
    "en": "Reply in English.",
    "de": "Antworte auf Deutsch.",
    "es": "Responde en español.",
    "zh": "请用中文回答。",
}

DEMO_TEMPLATES = {
    "ru": "Демо-режим (LLM не загружена). Вы написали: «{text}». Установите requirements.txt, чтобы включить модель.",
    "en": 'Demo mode (LLM not loaded). You said: "{text}". Install requirements.txt to enable the model.',
    "de": 'Demo-Modus (LLM nicht geladen). Sie schrieben: "{text}". Installieren Sie requirements.txt für die Modellantworten.',
    "es": 'Modo demo (LLM no cargada). Escribiste: "{text}". Instala requirements.txt para habilitar el modelo.',
    "zh": '演示模式（未加载模型）。您说：「{text}」。安装 requirements.txt 以启用模型。',
}


@lru_cache(maxsize=1)
def get_components():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, pipeline

    tokenizer = AutoTokenizer.from_pretrained(settings.model_name)
    if tokenizer.pad_token is None:
        tokenizer.pad_token = tokenizer.eos_token

    model = AutoModelForCausalLM.from_pretrained(settings.model_name)
    device = -1 if settings.device == "cpu" else 0
    pipe = pipeline("text-generation", model=model, tokenizer=tokenizer, device=device)
    return pipe, tokenizer


def is_model_loaded() -> bool:
    return get_components.cache_info().currsize > 0


def _deps_available() -> bool:
    return (
        importlib.util.find_spec("transformers") is not None
        and importlib.util.find_spec("torch") is not None
    )


def model_status() -> dict:
    demo_active = settings.llm_mode == "demo" or (
        settings.llm_mode == "auto" and not (_deps_available() or is_model_loaded())
    )
    return {
        "mode": settings.llm_mode,
        "model": settings.model_name,
        "model_loaded": is_model_loaded(),
        "demo_active": demo_active,
    }


def build_prompt(conversation: Conversation, tokenizer=None) -> str:
    hint = LANGUAGE_HINTS.get(conversation.language, LANGUAGE_HINTS["en"])
    system = {"role": "system", "content": f"Ты полезный ассистент. {hint}"}
    messages = [system, *conversation.as_prompt_messages()]
    tok = tokenizer
    if tok is None:
        try:
            _, tok = get_components()
        except Exception:
            tok = None
    if tok is not None and getattr(tok, "chat_template", None):
        return tok.apply_chat_template(
            messages, tokenize=False, add_generation_prompt=True
        )
    return "\n".join(f"{m['role']}: {m['content']}" for m in messages) + "\nassistant:"


def demo_reply(conversation: Conversation) -> str:
    last_user = next(
        (m.content for m in reversed(conversation.messages) if m.role == "user"), ""
    )
    template = DEMO_TEMPLATES.get(conversation.language, DEMO_TEMPLATES["en"])
    return template.format(text=last_user[:300])


def _stream_transformers(conversation: Conversation, pipe, tokenizer) -> Iterator[str]:
    from transformers import TextIteratorStreamer

    prompt = build_prompt(conversation, tokenizer)
    streamer = TextIteratorStreamer(
        tokenizer, skip_prompt=True, skip_special_tokens=True
    )
    kwargs = dict(
        prompt,
        streamer=streamer,
        max_new_tokens=settings.max_new_tokens,
        do_sample=True,
        temperature=settings.temperature,
        top_p=settings.top_p,
        pad_token_id=tokenizer.pad_token_id,
    )
    thread = threading.Thread(target=lambda: pipe(**kwargs), daemon=True)
    thread.start()
    for chunk in streamer:
        if chunk:
            yield chunk


def _resolve_backend():
    if settings.llm_mode == "demo":
        return None
    try:
        return get_components()
    except (ImportError, OSError) as exc:
        if settings.llm_mode == "auto":
            return None
        raise RuntimeError(
            "Не удалось загрузить модель; установите зависимости из requirements.txt "
            "или задайте LLM_MODE=demo"
        ) from exc


def stream_reply(conversation: Conversation) -> Iterator[str]:
    """Потоково выдаёт куски ответа (демо-режим или реальная LLM)."""
    components = _resolve_backend()
    if components is None:
        text = demo_reply(conversation)
        # Разбиваем по словам для эффекта печати в SSE
        parts = text.split(" ")
        for i, part in enumerate(parts):
            yield part + (" " if i < len(parts) - 1 else "")
        return
    pipe, tokenizer = components
    yield from _stream_transformers(conversation, pipe, tokenizer)


def generate_reply(conversation: Conversation) -> str:
    return "".join(stream_reply(conversation)).strip()
