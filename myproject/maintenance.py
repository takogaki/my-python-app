"""Emergency deployment entry points: deny application traffic before Django."""

import os


STAGING_SERVICE_ID = "srv-dc5877l6e07s739q6v70"
STAGING_HOST = b"spirytus-staging.onrender.com"
HEALTH_PATH = "/_stage/health"

BODY = "現在メンテナンス中です。時間をおいて再度お試しください。".encode()
HEADERS = [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store"),
           ("Retry-After", "300")]


def is_staging_health_check(scope):
    if (
        os.environ.get("RENDER_SERVICE_ID") != STAGING_SERVICE_ID
        or scope["method"] not in ("GET", "HEAD")
        or scope["path"] != HEALTH_PATH
        or scope.get("raw_path", HEALTH_PATH.encode()) != HEALTH_PATH.encode()
        or scope.get("query_string", b"")
    ):
        return False
    hosts = [value.lower() for key, value in scope.get("headers", ()) if key.lower() == b"host"]
    return hosts in ([STAGING_HOST], [STAGING_HOST + b":443"])


async def maintenance_asgi(scope, receive, send):
    if scope["type"] == "websocket":
        await receive()
        await send({"type": "websocket.close", "code": 1013})
        return
    if scope["type"] == "lifespan":
        while True:
            event = await receive()
            if event["type"] == "lifespan.startup":
                await send({"type": "lifespan.startup.complete"})
            elif event["type"] == "lifespan.shutdown":
                await send({"type": "lifespan.shutdown.complete"})
                return
    elif scope["type"] == "http":
        if is_staging_health_check(scope):
            await send({"type": "http.response.start", "status": 200, "headers": [
                (b"cache-control", b"no-store"),
                (b"x-robots-tag", b"noindex, nofollow"),
            ]})
            await send({"type": "http.response.body", "body": b""})
            return
        await send({"type": "http.response.start", "status": 503,
                    "headers": [(key.lower().encode(), value.encode()) for key, value in HEADERS]})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else BODY})


def maintenance_wsgi(environ, start_response):
    start_response("503 Service Unavailable", HEADERS)
    return [b"" if environ["REQUEST_METHOD"] == "HEAD" else BODY]
