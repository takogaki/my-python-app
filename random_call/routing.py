from channels.security.websocket import OriginValidator
from django.conf import settings
from django.urls import re_path

from .config import allowed_origins, use_legacy_call
from .legacy_consumer import RandomCallConsumer as LegacyRandomCallConsumer
from .consumers import RandomCallConsumer

origins = allowed_origins()
if settings.DEBUG:
    origins.extend(["localhost", "127.0.0.1", "::1"])

legacy_application = LegacyRandomCallConsumer.as_asgi()


async def legacy_websocket(scope, receive, send):
    user = scope["user"]
    if not user.is_authenticated or not use_legacy_call(user.pk):
        await send({"type": "websocket.close", "code": 4001})
        return
    await legacy_application(scope, receive, send)


websocket_urlpatterns = [
    re_path(r"^ws/random-call/$", OriginValidator(legacy_websocket, origins)),
    re_path(r"^ws/random-call/filtered/$", OriginValidator(RandomCallConsumer.as_asgi(), origins)),
]
