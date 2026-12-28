"""Emergency deployment entry points: deny application traffic before Django."""

BODY = "現在メンテナンス中です。時間をおいて再度お試しください。".encode()
HEADERS = [("Content-Type", "text/plain; charset=utf-8"), ("Cache-Control", "no-store"),
           ("Retry-After", "300")]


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
        await send({"type": "http.response.start", "status": 503,
                    "headers": [(key.lower().encode(), value.encode()) for key, value in HEADERS]})
        await send({"type": "http.response.body", "body": b"" if scope["method"] == "HEAD" else BODY})


def maintenance_wsgi(environ, start_response):
    start_response("503 Service Unavailable", HEADERS)
    return [b"" if environ["REQUEST_METHOD"] == "HEAD" else BODY]
