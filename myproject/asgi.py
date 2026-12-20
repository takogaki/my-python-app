import os
import django

from django.conf import settings

from channels.routing import ProtocolTypeRouter, URLRouter
from channels.auth import AuthMiddlewareStack
from django.core.asgi import get_asgi_application


os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE",
    "myproject.settings"
)

django.setup()


from .preview import preview_sockets
import user_messages.routing
import accounts.routing
import videos.routing
import random_call.routing
import videochat.routing



application = ProtocolTypeRouter({

    "http": get_asgi_application(),

    "websocket": AuthMiddlewareStack(
        preview_sockets(URLRouter(

            # 通常DM
            user_messages.routing.websocket_urlpatterns

            +

            # accounts関連WebSocket
            accounts.routing.websocket_urlpatterns

            +

            # 募集チャット
            videos.routing.websocket_urlpatterns

            +

            # ランダム通話
            random_call.routing.websocket_urlpatterns

            +

            # SPIRYTUS LIVE
            videochat.routing.websocket_urlpatterns

        ))
    ),
})

if getattr(settings, "STAGING_ACCESS_PASSWORD", None):
    from .staging_access import StagingAccess

    application = StagingAccess(application, settings.ALLOWED_HOSTS[0], settings.STAGING_ACCESS_PASSWORD)
