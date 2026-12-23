"""Тесты API (stdlib unittest + FastAPI TestClient, без загрузки LLM)."""

import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi.testclient import TestClient

from app import main
from app.core import llm
from app.core.storage import ConversationStore


class TestChatAPI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ConversationStore(Path(self.tmp.name) / "test.db")
        self.patcher = mock.patch.multiple(
            "app.api.chat", store=self.store
        )
        self.main_patcher = mock.patch("app.main.store", self.store)
        self.mode_patcher = mock.patch.object(llm.settings, "llm_mode", "demo")
        self.patcher.start()
        self.main_patcher.start()
        self.mode_patcher.start()
        self.client = TestClient(main.app)

    def tearDown(self):
        self.patcher.stop()
        self.main_patcher.stop()
        self.mode_patcher.stop()
        self.store.close()
        self.tmp.cleanup()

    def test_health(self):
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["status"], "ok")
        self.assertTrue(body["demo_active"])

    def test_chat_persists_history(self):
        r = self.client.post("/api/chat", json={"message": "Привет!", "language": "ru"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["language"], "ru")
        self.assertEqual(data["mode"], "demo")
        self.assertIn("Привет!", data["reply"])
        self.assertGreaterEqual(data["latency_ms"], 0)
        self.assertGreaterEqual(data["tokens_approx"], 1)

        conv_id = data["conversation_id"]
        msgs = self.client.get(f"/api/conversations/{conv_id}").json()["messages"]
        self.assertEqual([m["role"] for m in msgs], ["user", "assistant"])

        r2 = self.client.post(
            "/api/chat", json={"message": "Второй вопрос", "conversation_id": conv_id}
        )
        self.assertEqual(r2.json()["conversation_id"], conv_id)
        msgs = self.client.get(f"/api/conversations/{conv_id}").json()["messages"]
        self.assertEqual(len(msgs), 4)

    def test_stream_sse(self):
        r = self.client.post(
            "/api/chat/stream", json={"message": "Поток", "language": "en"}
        )
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/event-stream", r.headers["content-type"])
        blocks = [b for b in r.text.strip().split("\n\n") if b.strip()]
        events = {}
        deltas = []
        for block in blocks:
            lines = block.splitlines()
            event = next(l.split(":", 1)[1].strip() for l in lines if l.startswith("event:"))
            data_line = next(l.split(":", 1)[1].strip() for l in lines if l.startswith("data:"))
            import json
            payload = json.loads(data_line)
            if event == "delta":
                deltas.append(payload["text"])
            else:
                events[event] = payload
        self.assertIn("meta", events)
        self.assertIn("done", events)
        self.assertEqual("".join(deltas).strip(), events["done"]["reply"])
        self.assertIn("Demo mode", events["done"]["reply"])

    def test_conversations_crud(self):
        cid = self.client.post("/api/chat", json={"message": "hi"}).json()["conversation_id"]
        items = self.client.get("/api/conversations").json()
        self.assertTrue(any(i["id"] == cid for i in items))
        r = self.client.delete(f"/api/conversations/{cid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.get(f"/api/conversations/{cid}").status_code, 404)

    def test_validation(self):
        self.assertEqual(self.client.post("/api/chat", json={"message": ""}).status_code, 422)
        self.assertEqual(
            self.client.post("/api/chat", json={"message": "x", "language": "EN"}).status_code,
            422,
        )

    def test_rate_limit(self):
        with mock.patch.object(main.limiter, "max_per_minute", 2):
            main.limiter.hits.clear()
            self.assertEqual(self.client.post("/api/chat", json={"message": "1"}).status_code, 200)
            self.assertEqual(self.client.post("/api/chat", json={"message": "2"}).status_code, 200)
            self.assertEqual(self.client.post("/api/chat", json={"message": "3"}).status_code, 429)
            main.limiter.hits.clear()


if __name__ == "__main__":
    unittest.main()
