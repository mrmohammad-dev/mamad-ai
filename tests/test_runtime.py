import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi import HTTPException

from mamad_ai.documents import retrieve, tokens
from mamad_ai.runtime import Completion, Generation, Runtime, Settings
from mamad_ai.store import Store, ident
from tests.test_workspace import REQUEST, Engine


class Retrieval(unittest.TestCase):
    def test_persian_normalization(self):
        self.assertEqual(tokens("هزينه‌ی كالا ۱۲۳"), tokens("هزینهی کالا 123"))
        rows = [{"content": "بخش اول"}, {"content": "شمارهٔ ۳۲۱"}, {"content": "شمارهٔ ١٢٣"}]
        self.assertEqual(retrieve(rows, "123"), rows[2:])
        self.assertEqual(retrieve(rows, "متن"), rows)
        self.assertEqual(retrieve([], "چیزی"), [])

    def test_configuration(self):
        with patch.dict(
            "os.environ", {"MAMAD_ENGINE": "llama.cpp", "MAMAD_DOWNLOAD": "0"}, clear=True
        ):
            settings = Settings.load()
            self.assertEqual(settings.url, "http://127.0.0.1:8090")
            self.assertFalse(settings.allow_download)
        with self.assertRaises(ValueError):
            Settings(Path("."), parallel=0)


class Cancellation(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_turn_is_not_saved(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        data = Path(tmp.name)
        runtime = Runtime(Settings(data), httpx.MockTransport(Engine()))
        self.addAsyncCleanup(runtime.client.aclose)
        store = Store(data / "test.sqlite")
        uid = store.session(store.new_session())["id"]
        request = Completion(**REQUEST)
        turn = Generation(
            store,
            runtime,
            uid,
            request,
            {"id": ident(), "new": True, "question": "hello", "sources": []},
        )
        await turn.start()
        stream = turn.stream()
        self.assertIn("درود", await anext(stream))
        with self.assertRaises(HTTPException) as exc:
            await Generation(store, runtime, uid, request).start()
        self.assertEqual(exc.exception.status_code, 429)
        await stream.aclose()
        self.assertFalse(runtime.pool.locked())
        self.assertFalse(store.rows("SELECT * FROM chats"))
        self.assertEqual(store.stats(uid, 0)["recent"][0]["status"], "stopped")
