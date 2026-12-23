"""Простое хранение истории диалогов в памяти (MVP)."""

from collections import defaultdict, deque
from dataclasses import dataclass, field
from uuid import uuid4


@dataclass
class Message:
    role: str  # "user" | "assistant" | "system"
    content: str


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: str(uuid4()))
    language: str = "ru"
    messages: deque[Message] = field(default_factory=lambda: deque(maxlen=40))

    def add(self, role: str, content: str) -> None:
        self.messages.append(Message(role=role, content=content))

    def as_prompt_messages(self) -> list[dict[str, str]]:
        return [{"role": m.role, "content": m.content} for m in self.messages]


class ConversationStore:
    def __init__(self) -> None:
        self._conversations: dict[str, Conversation] = defaultdict(Conversation)

    def get(self, conversation_id: str | None, language: str = "ru") -> Conversation:
        key = conversation_id or str(uuid4())
        conv = self._conversations[key]
        conv.language = language
        return conv

    def list_ids(self) -> list[str]:
        return list(self._conversations)


store = ConversationStore()
