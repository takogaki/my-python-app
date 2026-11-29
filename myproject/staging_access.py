"""Keep the staging access gate outside Django and all ASGI routes."""

import base64
import binascii
import hmac
from http.cookies import CookieError, SimpleCookie

from django.core import signing


class StagingAccess:
    cookie_name = "__Host-spirytus-stage"
    session_lifetime = 3600
    response_headers = (
        (b"cache-control", b"private, no-store"),
        (b"x-robots-tag", b"noindex, nofollow, noarchive"),
    )

    def __init__(self, application, host, password):
        self.application = application
        self.host = host.encode("ascii")
        self.origin = b"https://" + self.host
        self.password = password.encode()

    def authorized(self, authorization):
        scheme, _, encoded = authorization.partition(b" ")
        if scheme.lower() != b"basic":
            return False
        try:
            username, separator, password = base64.b64decode(encoded, validate=True).partition(b":")
        except (ValueError, binascii.Error):
            return False
        return bool(username and separator and hmac.compare_digest(password, self.password))

    def has_access_cookie(self, headers):
        try:
            cookie = SimpleCookie(headers.get(b"cookie", b"").decode("latin-1"))
            if self.cookie_name in cookie:
                signing.TimestampSigner(key=self.password, salt="staging-access").unsign(
                    cookie[self.cookie_name].value, max_age=self.session_lifetime,
                )
                return True
        except (CookieError, signing.BadSignature):
            pass
        return False

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get("headers", ()))
        same_host = headers.get(b"host") in (self.host, self.host + b":443")
        authenticated = same_host and self.authorized(headers.get(b"authorization", b""))
        authorized = authenticated or (same_host and self.has_access_cookie(headers))
        if scope["type"] == "websocket":
            if not authorized or headers.get(b"origin") != self.origin:
                await receive()
                await send({"type": "websocket.close", "code": 4403})
                return
            await self.application(scope, receive, send)
            return

        if scope["type"] != "http":
            await self.application(scope, receive, send)
            return

        if scope.get("path") == "/_stage/health" and scope.get("method") in ("GET", "HEAD"):
            await send({"type": "http.response.start", "status": 200, "headers": list(self.response_headers)})
            await send({"type": "http.response.body", "body": b""})
            return

        if not authorized:
            status = 401 if same_host else 400
            headers = list(self.response_headers)
            if status == 401:
                headers.append((b"www-authenticate", b'Basic realm="SPIRYTUS Staging"'))
            await send({"type": "http.response.start", "status": status, "headers": headers})
            await send({"type": "http.response.body", "body": b"Restricted staging service"})
            return

        async def private_response(message):
            if message["type"] == "http.response.start":
                keys = {key for key, _ in self.response_headers}
                headers = [(key, value) for key, value in message["headers"] if key.lower() not in keys]
                headers.extend(self.response_headers)
                if authenticated:
                    value = signing.TimestampSigner(key=self.password, salt="staging-access").sign("granted")
                    cookie = f"{self.cookie_name}={value}; Path=/; Secure; HttpOnly; SameSite=Strict"
                    headers.append((b"set-cookie", cookie.encode("ascii")))
                message = {**message, "headers": headers}
            await send(message)

        await self.application(scope, receive, private_response)
