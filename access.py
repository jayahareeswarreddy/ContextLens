"""Single-team deployment behind a TLS reverse proxy."""
import base64
import hmac
import os
import re
import time
from collections import deque
from contextlib import closing

from starlette.datastructures import Headers
from starlette.responses import JSONResponse

INGEST = {"/api/spans", "/v1/traces"}


class Access:
    def __init__(self, app, host, users, key):
        self.app, self.host = app, host
        self.users, self.key = users, key
        self.windows = {}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = Headers(scope=scope)
        path = scope["path"]

        async def deny(status, message, extra=None):
            await JSONResponse({"detail": message}, status, headers=extra)(scope, receive, send)

        origin = headers.get("origin")
        if origin and origin != "https://" + self.host:
            return await deny(403, "Invalid origin")
        if path not in ("/healthz", "/readyz"):
            auth = headers.get("authorization", "").encode("latin1")
            ingestion = path in INGEST and scope["method"] == "POST"
            if ingestion:
                if not hmac.compare_digest(auth, self.key):
                    return await deny(401, "Invalid ingestion key", {"WWW-Authenticate": "Bearer"})
            elif not any(hmac.compare_digest(auth, value) for value in self.users):
                return await deny(401, "Sign in required", {"WWW-Authenticate": 'Basic realm="ContextLens"'})
            elif scope["method"] not in ("GET", "HEAD") and not origin:
                return await deny(403, "Origin required")
            expensive = path in ("/api/generate", "/api/analyze") or path.startswith("/guard/")
            group = "compute" if expensive else "write" if ingestion else "dashboard"
            window = self.windows.setdefault(group, deque())
            now = time.monotonic()
            while window and window[0] <= now - 60:
                window.popleft()
            if len(window) >= {"compute": 20, "write": 3000, "dashboard": 1200}[group]:
                return await deny(429, "Team request limit reached", {"Retry-After": "60"})
            window.append(now)

        async def secure(event):
            if event["type"] == "http.response.start":
                event["headers"] = list(event["headers"]) + [
                    (b"cache-control", b"no-store"), (b"x-frame-options", b"DENY"),
                    (b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer")]
            await send(event)
        await self.app(scope, receive, secure)


def configure(app, db, env=os.environ):
    @app.get("/healthz", include_in_schema=False)
    def health():
        return {"ok": True}

    @app.get("/readyz", include_in_schema=False)
    def ready():
        try:
            with closing(db()) as conn:
                conn.execute("SELECT run FROM spans LIMIT 1").fetchone()
        except Exception:
            return JSONResponse({"ok": False}, 503)
        return {"ok": True}

    mode = env.get("CONTEXTLENS_MODE", "local")
    if mode == "local":
        return ["localhost", "127.0.0.1", "testserver"]
    host = env.get("LENS_HOST", "")
    key = env.get("LENS_INGEST_KEY", "")
    users = env.get("LENS_USERS", "").split(",")
    if (mode != "production" or not env.get("DATABASE_URL")
            or not re.fullmatch(r"[a-z0-9][a-z0-9.-]+", host)
            or not re.fullmatch(r"[A-Za-z0-9_-]{32,}", key)
            or not all(re.fullmatch(r"[\w.-]+:[A-Za-z0-9_-]{32,}", u, re.ASCII) for u in users)
            or len({u.split(":")[0] for u in users}) != len(users)
            or len({key, *(u.split(":")[1] for u in users)}) != len(users)+1):
        raise RuntimeError("Invalid production configuration. See PRODUCTION.md")
    app.add_middleware(Access, host=host, key=("Bearer "+key).encode(),
                       users=[b"Basic "+base64.b64encode(u.encode()) for u in users])
    return [host, "127.0.0.1"]
