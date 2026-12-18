"""Access control for the local API.

The proxy listens on localhost, but any web page open in the user's browser can
still reach localhost (blind cross-site POSTs, DNS rebinding). These checks make
those requests fail while leaving normal API clients (no Origin header) alone.
"""
import hmac
import json
import os
from urllib.parse import urlparse

DEFAULT_HOSTS = ("127.0.0.1", "localhost", "::1")
OPEN_PATHS = {"/health"}


def host_name(value):
    value = (value or "").strip().lower()
    if value.startswith("["):
        return value[1:value.find("]")] if "]" in value else value
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


def allowed_hosts_from_env(environ=os.environ):
    extra = [h.strip().lower() for h in environ.get("GEMINI_ALLOWED_HOSTS", "").split(",") if h.strip()]
    return frozenset(DEFAULT_HOSTS) | frozenset(extra)


class AccessControl:
    """Pure ASGI middleware, so streaming responses are not buffered."""

    def __init__(self, app, allowed_hosts=None, token=None):
        self.app = app
        self.allowed_hosts = frozenset(allowed_hosts) if allowed_hosts is not None else allowed_hosts_from_env()
        self.token = token if token is not None else os.environ.get("GEMINI_API_TOKEN") or None

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        problem = self.check(scope, headers)
        if problem is None:
            return await self.app(scope, receive, send)
        status, message = problem
        body = json.dumps({"error": {"message": message, "type": "access_denied"}}).encode()
        extra = [(b"www-authenticate", b"Bearer")] if status == 401 else []
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"application/json"),
                                (b"content-length", str(len(body)).encode())] + extra})
        await send({"type": "http.response.body", "body": body})

    def check(self, scope, headers):
        if host_name(headers.get("host")) not in self.allowed_hosts:
            return 403, "Host not allowed (set GEMINI_ALLOWED_HOSTS to add names)"
        origin = headers.get("origin")
        if origin is not None and (urlparse(origin).hostname or "") not in self.allowed_hosts:
            return 403, "Cross-origin requests are not allowed"
        if scope["method"] == "POST":
            media_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if media_type != "application/json":
                return 403, "POST requests must use Content-Type: application/json"
        if self.token and scope["path"] not in OPEN_PATHS:
            supplied = headers.get("authorization", "")
            scheme, _, value = supplied.partition(" ")
            if scheme.lower() != "bearer" or not hmac.compare_digest(value.encode(), self.token.encode()):
                return 401, "Missing or invalid bearer token"
        return None
