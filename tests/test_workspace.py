import io
import json
import tempfile
import unittest
from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from pypdf import PdfWriter

from mamad_ai.app import create_app
from mamad_ai.runtime import Settings, sse

MODEL = "qwen2.5:0.5b"
CHAT = {"model": MODEL, "message": "سلام"}
REQUEST = {"model": MODEL, "messages": [{"role": "user", "content": "Hi"}]}
CREDENTIALS = {"name": "sample-1", "password": "testing-long-password"}


def events(response):
    assert response.status_code == 200, response.text
    return [
        json.loads(line[5:])
        for line in response.text.splitlines()
        if line.startswith("data:") and line.strip() != "data: [DONE]"
    ]


class Engine:
    def __init__(self):
        self.sent = []
        self.mode = "ok"

    def __call__(self, r):
        if self.mode == "offline":
            raise httpx.ConnectError("offline")
        if r.url.path == "/api/tags":
            return httpx.Response(
                200,
                json={
                    "models": [
                        {"name": MODEL, "size": 400},
                        {"name": "remote:cloud"},
                        {"name": "gpt-cloud"},
                        {"name": "test", "remote_host": "https://example.com"},
                    ]
                },
            )
        if r.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": MODEL}]})
        if r.url.path == "/api/pull":
            return httpx.Response(200, text='{"total":50,"completed":25}\n{"status":"success"}\n')
        assert r.url.path == "/v1/chat/completions"
        self.sent.append(json.loads(r.content))
        if self.mode == "long":
            return httpx.Response(400)
        text = sse({"choices": [{"delta": {"content": "درود "}}]})
        if self.mode == "broken":
            return httpx.Response(200, text=text)
        if self.mode == "empty":
            return httpx.Response(200, text=sse("[DONE]"))
        if self.mode == "invalid":
            return httpx.Response(200, text="data: bad json\n")
        text += sse({"choices": [{"delta": {"content": "دوست من"}, "finish_reason": "stop"}]})
        if self.mode != "estimate":
            text += sse({"choices": [], "usage": {"prompt_tokens": 12, "completion_tokens": 4}})
        return httpx.Response(200, text=text + sse("[DONE]"))


class Workspace(unittest.TestCase):
    def setUp(self):
        path = tempfile.TemporaryDirectory()
        self.addCleanup(path.cleanup)
        self.path = Path(path.name)
        self.engine = Engine()
        self.client = self.make_client()

    def make_client(self, **kwargs):
        app = create_app(Settings(self.path, **kwargs), httpx.MockTransport(self.engine))
        client = self.enterContext(TestClient(app, headers={"X-Mamad": "1"}))
        self.assertEqual(client.post("/api/session").status_code, 200)
        return client

    def issue(self):
        return self.client.post("/api/keys", json={"label": "test"}).json()

    def test_shell(self):
        self.assertIn("Mamad AI", self.client.get("/").text)
        self.assertEqual(self.client.get("/health").json(), {"status": "ok"})
        self.assertEqual(self.client.get("/assets/mark.svg").status_code, 200)
        self.assertEqual(self.client.get("/api/chats", headers={"X-Mamad": "0"}).status_code, 403)
        self.client.cookies.clear()
        self.assertEqual(self.client.get("/api/chats").status_code, 401)

    def test_history(self):
        c = self.client
        items = events(c.post("/api/chat", json=CHAT))
        self.assertEqual("".join(i.get("text", "") for i in items), "درود دوست من")
        cid = items[-1]["id"]
        events(c.post("/api/chat", json=dict(CHAT, chat_id=cid, message="باز هم")))
        sent = self.engine.sent[-1]
        self.assertEqual(
            [m["role"] for m in sent["messages"]], ["system", "user", "assistant", "user"]
        )
        self.assertIn("درود", sent["messages"][2]["content"])
        self.assertTrue(sent["stream"])
        self.assertEqual(c.patch("/api/chats/" + cid, json={"label": "New"}).status_code, 200)
        self.assertEqual(c.get("/api/chats").json()[0]["title"], "New")
        self.assertEqual(len(c.get("/api/chats/" + cid).json()["messages"]), 4)
        self.assertEqual(c.delete("/api/chats/" + cid).status_code, 200)
        self.assertFalse(c.get("/api/chats").json())
        self.assertFalse(c.app.state.store.rows("SELECT * FROM messages"))

    def test_register_and_restore(self):
        c = self.client
        events(c.post("/api/chat", json=CHAT))
        old = c.cookies.get("mamad_session")
        self.assertEqual(c.post("/api/register", json=CREDENTIALS).status_code, 200)
        self.assertIsNone(c.app.state.store.session(old))
        self.assertEqual(
            self.make_client().post("/api/register", json=CREDENTIALS).status_code, 409
        )
        self.assertNotIn(
            CREDENTIALS["password"], str(c.app.state.store.rows("SELECT * FROM users"))
        )
        self.assertEqual(c.post("/api/logout").status_code, 200)
        self.assertEqual(c.get("/api/chats").status_code, 401)
        self.assertEqual(
            c.post("/api/login", json=dict(CREDENTIALS, password="bad-password")).status_code, 401
        )
        self.assertEqual(c.post("/api/login", json=CREDENTIALS).status_code, 200)
        self.assertEqual(len(c.get("/api/chats").json()), 1)

    def test_isolation(self):
        other = self.make_client()
        fid = self.client.post("/api/files", files={"file": ("x.txt", b"private")}).json()["id"]
        cid = events(self.client.post("/api/chat", json=CHAT))[-1]["id"]
        kid = self.issue()["id"]
        for path in ["chats", "files", "keys"]:
            self.assertEqual(other.get("/api/" + path).json(), [])
        for path in ["files/" + fid, "chats/" + cid, "keys/" + kid]:
            self.assertEqual(other.delete("/api/" + path).status_code, 404)
        self.assertEqual(other.get("/api/chats/" + cid).status_code, 404)
        for kwargs in [{"file_ids": [fid]}, {"chat_id": cid}]:
            self.assertEqual(other.post("/api/chat", json=dict(CHAT, **kwargs)).status_code, 404)
        self.assertEqual(other.get("/api/usage").json()["recent"], [])

    def test_attachment(self):
        c = self.client
        raw = ("دریا " * 550 + "کد آزمایش ۲۷۴ است").encode()
        fid = c.post("/api/files", files={"file": ("../data.md", raw)}).json()["id"]
        result = events(c.post("/api/chat", json=dict(CHAT, message="آزمايش", file_ids=[fid])))[-1]
        self.assertEqual(result["sources"][0]["name"], "data.md")
        self.assertIn('[1] "data.md", page 1', self.engine.sent[-1]["messages"][-1]["content"])
        self.assertIn("۲۷۴", self.engine.sent[-1]["messages"][-1]["content"])
        self.assertEqual(c.delete("/api/files/" + fid).status_code, 200)
        self.assertFalse(c.app.state.store.rows("SELECT * FROM chunks"))
        self.assertIn(
            "۲۷۴",
            c.get("/api/chats/" + result["id"]).json()["messages"][-1]["sources"][0]["excerpt"],
        )

    def test_invalid_uploads(self):
        pdf = PdfWriter()
        pdf.add_blank_page(width=100, height=100)
        buf = io.BytesIO()
        pdf.write(buf)
        for name, raw, status in [
            ("t.txt", b"", 413),
            ("t.dat", b"hi", 415),
            ("x.md", b"\xff", 422),
            ("t.pdf", buf.getvalue(), 422),
            ("x.txt", b"x" * 400001, 413),
        ]:
            self.assertEqual(
                self.client.post("/api/files", files={"file": (name, raw)}).status_code, status
            )

    def test_developer_access(self):
        c = self.client
        self.assertEqual(c.get("/v1/models").status_code, 401)
        issued = self.issue()
        headers = {"Authorization": "Bearer " + issued["key"]}
        self.assertNotIn(issued["key"], c.get("/api/keys").text)
        self.assertNotIn(issued["key"], str(c.app.state.store.rows("SELECT * FROM keys")))
        models = c.get("/v1/models", headers=headers).json()["data"]
        self.assertEqual([m["id"] for m in models], [MODEL])
        reply = c.post("/v1/chat/completions", json=REQUEST, headers=headers).json()
        self.assertEqual(reply["usage"]["total_tokens"], 16)
        self.assertEqual(reply["choices"][0]["message"]["content"], "درود دوست من")
        stream = c.post("/v1/chat/completions", json=dict(REQUEST, stream=True), headers=headers)
        self.assertTrue(stream.text.endswith("data: [DONE]\n\n"))
        self.assertEqual(events(stream)[-1]["choices"][0]["finish_reason"], "stop")
        self.assertEqual(c.get("/api/chats").json(), [])
        today = c.get("/api/usage").json()["days"][-1]
        self.assertEqual((today["requests"], today["input"], today["output"]), (2, 24, 8))
        self.assertEqual(c.delete("/api/keys/" + issued["id"]).status_code, 200)
        self.assertEqual(c.get("/v1/models", headers=headers).status_code, 401)

    def test_engine_controls(self):
        c = self.client
        self.assertEqual(c.post("/api/models/pull", json={"label": "evil"}).status_code, 403)
        self.assertTrue(events(c.post("/api/models/pull", json={"label": MODEL}))[-1]["done"])
        self.assertEqual(c.post("/api/chat", json=dict(CHAT, model="unknown")).status_code, 404)
        alt = self.make_client(engine="llama.cpp")
        self.assertFalse(alt.get("/api/models").json()["can_pull"])
        self.assertEqual(alt.post("/api/models/pull", json={"label": MODEL}).status_code, 403)
        self.engine.mode = "offline"
        self.assertFalse(c.get("/api/models").json()["online"])
        self.assertEqual(c.post("/api/chat", json=CHAT).status_code, 503)

    def test_failed_streams_release_slot(self):
        c = self.client
        for mode in ["broken", "empty", "invalid", "long"]:
            self.engine.mode = mode
            self.assertIn("error", events(c.post("/api/chat", json=CHAT))[-1])
            self.assertFalse(c.app.state.engine.pool.locked())
        self.assertFalse(c.get("/api/chats").json())
        self.assertEqual({r["status"] for r in c.get("/api/usage").json()["recent"]}, {"failed"})

    def test_quota(self):
        c = self.make_client(daily=1)
        self.engine.mode = "broken"
        self.assertIn("error", events(c.post("/api/chat", json=CHAT))[-1])
        self.engine.mode = "estimate"
        self.assertIn("id", events(c.post("/api/chat", json=CHAT))[-1])
        self.assertEqual(c.get("/api/usage").json()["days"][-1]["estimated"], 1)
        self.assertEqual(c.post("/api/chat", json=CHAT).status_code, 429)
        self.assertFalse(c.app.state.engine.pool.locked())

    def test_limits(self):
        for change in [
            {"temperature": -1},
            {"message": " "},
            {"max_tokens": 4097},
            {"file_ids": ["a"] * 4},
        ]:
            self.assertEqual(
                self.client.post("/api/chat", json=dict(CHAT, **change)).status_code, 422
            )
        for url in [
            "https://example.com",
            "http://127.0.0.1@evil.invalid",
            "http://localhost:8000/x",
        ]:
            with self.assertRaises(ValueError):
                Settings(self.path, url=url)
