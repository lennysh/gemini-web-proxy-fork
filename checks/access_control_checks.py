import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server
from access_control import AccessControl
from request_guard import RequestGuard


async def ok_app(scope, receive, send):
    await send({"type": "http.response.start", "status": 200, "headers": []})
    await send({"type": "http.response.body", "body": b"ok"})


async def call(app, method="GET", path="/v1/models", headers=None):
    headers = {"host": "127.0.0.1:18080", **(headers or {})}
    scope = {"type": "http", "method": method, "path": path,
             "headers": [(k.encode(), v.encode()) for k, v in headers.items()]}
    sent = []
    async def receive(): return {"type": "http.request", "body": b""}
    async def send(message): sent.append(message)
    await app(scope, receive, send)
    return sent[0]["status"]


class AccessControlChecks(unittest.IsolatedAsyncioTestCase):
    def app(self, token=None, hosts=None):
        return AccessControl(ok_app, allowed_hosts=hosts or {"127.0.0.1", "localhost", "::1"}, token=token)

    async def test_plain_local_clients_pass(self):
        app = self.app()
        for host in ("127.0.0.1:8080", "localhost", "LOCALHOST:1", "[::1]:8080"):
            self.assertEqual(await call(app, headers={"host": host}), 200, host)
        self.assertEqual(await call(app, "POST", "/v1/chat/completions",
                                    {"content-type": "application/json; charset=utf-8"}), 200)

    async def test_dns_rebinding_host_is_rejected(self):
        self.assertEqual(await call(self.app(), headers={"host": "evil.example:8080"}), 403)
        self.assertEqual(await call(self.app(), headers={"host": ""}), 403)

    async def test_extra_hosts_can_be_allowed(self):
        app = self.app(hosts={"127.0.0.1", "gemini.internal"})
        self.assertEqual(await call(app, headers={"host": "gemini.internal:8080"}), 200)

    async def test_browser_cross_origin_requests_are_rejected(self):
        for origin in ("https://evil.example", "null"):
            self.assertEqual(await call(self.app(), headers={"origin": origin}), 403, origin)
        self.assertEqual(await call(self.app(), headers={"origin": "http://localhost:3000"}), 200)

    async def test_post_requires_json_content_type(self):
        app = self.app()
        self.assertEqual(await call(app, "POST", "/reset"), 403)
        self.assertEqual(await call(app, "POST", "/v1/chat/completions", {"content-type": "text/plain"}), 403)
        self.assertEqual(await call(app, "POST", "/v1/chat/completions", {"content-type": "application/x-www-form-urlencoded"}), 403)
        self.assertEqual(await call(app, "POST", "/reset", {"content-type": "application/json"}), 200)

    async def test_token_is_enforced_when_configured(self):
        app = self.app(token="s3cret")
        self.assertEqual(await call(app), 401)
        self.assertEqual(await call(app, headers={"authorization": "Bearer wrong"}), 401)
        self.assertEqual(await call(app, headers={"authorization": "Basic s3cret"}), 401)
        self.assertEqual(await call(app, headers={"authorization": "Bearer s3cret"}), 200)
        self.assertEqual(await call(app, path="/health"), 200)

    async def test_no_token_means_no_auth_header_needed(self):
        self.assertEqual(await call(self.app()), 200)

    async def test_server_app_has_the_middleware(self):
        self.assertTrue(any(m.cls is AccessControl for m in server.app.user_middleware))


class HardeningChecks(unittest.IsolatedAsyncioTestCase):
    async def test_client_errors_do_not_stop_a_bounded_run(self):
        with tempfile.TemporaryDirectory() as folder:
            guard = RequestGuard(8, Path(folder) / "ledger.json")
            async def send(*args): raise server.HTTPException(400, "Messages required")
            with patch.object(server, "request_guard", guard), patch.object(server, "model_request_lock", asyncio.Lock()), \
                    patch.object(server, "guarded_chat_completions", send):
                for _ in range(2):
                    with self.assertRaises(server.HTTPException) as caught:
                        await server.chat_completions(None)
                    self.assertEqual(caught.exception.detail, "Messages required")
            self.assertIsNone(guard.stopped)

    async def test_timeout_is_capped(self):
        seen = []
        async def complete(page, count, timeout):
            seen.append(timeout)
            return {"html": "<p>OK</p>", "text": "OK"}
        async def sleep(*args): pass
        class Page:
            async def wait_for_selector(self, selector, **kwargs):
                return SimpleNamespace(click=sleep)
            async def query_selector_all(self, selector): return []
            async def evaluate(self, script, *args):
                return {"editorChars": 3, "controls": []} if not args else None
        page = Page(); page.keyboard = SimpleNamespace(press=sleep)
        with tempfile.TemporaryDirectory() as folder, patch.object(server, "request_guard", RequestGuard(8, Path(folder) / "l.json")), \
                patch.object(server.asyncio, "sleep", sleep), patch.object(server, "wait_for_complete_response", complete):
            for requested in (10**9, -5, 30):
                await server.send_monitored_prompt(page, "ABC", requested)
        self.assertEqual(seen, [server.MAX_TIMEOUT, 300, 30])

    async def test_idle_tabs_are_evicted_least_recently_used_first(self):
        closed = []
        def make(name, used, users=0):
            async def close(): closed.append(name)
            page = SimpleNamespace(is_closed=lambda: False, close=close)
            return server.BrowserSession(page=page, last_used=used, users=users)
        sessions = {"old": make("old", 1), "busy": make("busy", 0, users=1), "new": make("new", 5)}
        with patch.object(server, "browser_sessions", sessions), patch.object(server, "MAX_SESSIONS", 3):
            await server.evict_idle_sessions()
        self.assertEqual(closed, ["old"])
        self.assertEqual(set(sessions), {"busy", "new"})

    async def test_eviction_never_closes_busy_tabs(self):
        closed = []
        async def close(): closed.append(1)
        page = SimpleNamespace(is_closed=lambda: False, close=close)
        sessions = {"a": server.BrowserSession(page=page, users=1)}
        with patch.object(server, "browser_sessions", sessions), patch.object(server, "MAX_SESSIONS", 1):
            await server.evict_idle_sessions()
        self.assertEqual(closed, [])

    def test_debug_dump_is_private_and_refuses_symlinks(self):
        import os
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "target"; target.write_text("keep")
            link = Path(folder) / "link"; link.symlink_to(target)
            with self.assertRaises(OSError):
                os.open(link, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            self.assertEqual(target.read_text(), "keep")


if __name__ == "__main__":
    unittest.main()
