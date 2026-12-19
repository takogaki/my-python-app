from django.contrib import admin
from django.urls import include, path, re_path
from django.conf import settings
from django.contrib.staticfiles.views import serve as serve_static
from django.http import Http404
from django.http.request import split_domain_port
from django.views.static import serve as serve_file
from diary.views import index
from videos.views import feed
from django.contrib.sitemaps.views import sitemap
from .sitemaps import StaticViewSitemap
from django.views.generic import TemplateView
from django.views.generic.base import RedirectView

handler400 = "myproject.error_views.bad_request"
handler403 = "myproject.error_views.forbidden"
handler404 = "myproject.error_views.not_found"
handler500 = "myproject.error_views.server_error"

sitemaps = {
    'static': StaticViewSitemap,
}

urlpatterns = [
    path("live/", TemplateView.as_view(template_name="base/live_directory.html"), name="live_directory"),
    path("robots.txt", TemplateView.as_view(template_name="robots.txt", content_type="text/plain")),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}),

    path(
        "service-worker.js",
        TemplateView.as_view(
            template_name="service-worker.js",
            content_type="application/javascript"
        ),
    ),

    # 🔥 トップをfeedにする
    path("", RedirectView.as_view(url="/feed/", permanent=False)),
    path("feed/", feed, name="feed"),

    # 🔥 indexは別URLに逃がす
    path("index/", index, name="index"),

    path('user_messages/', include('user_messages.urls')),  
    path("admin/", admin.site.urls),
    path("diary/", include("diary.urls")),
    path('blog/', include('blog.urls')),  
    path('accounts/', include('accounts.urls')),
    path('accounts/', include('django.contrib.auth.urls')),
    path("videochat/", include("videochat.urls")),
    path("notifications/", include("notifications.urls")),
    path("videos/", include("videos.urls")),

    # 位置情報 GPS
    path("locations/", include("locations.urls")),

    # ランダム通話
    path("random-call/", include("random_call.urls")),
]

def serve_development_asset(request, path, media=False):
    host, _ = split_domain_port(request.get_host())
    if host not in {"localhost", "127.0.0.1", "[::1]"}:
        raise Http404
    if media:
        return serve_file(request, path, document_root=settings.MEDIA_ROOT)
    return serve_static(request, path, insecure=True)


if settings.DJANGO_ENV == "development":
    if settings.USE_LOCAL_MEDIA:
        urlpatterns += [
            re_path(r"^media/(?P<path>.+)$", serve_development_asset, {"media": True}),
        ]
    if not settings.DEBUG:
        # The runserver static handler normally requires DEBUG. Keep local assets
        # available while leaving Django's debug error pages disabled.
        urlpatterns += [
            re_path(r"^static/(?P<path>.+)$", serve_development_asset),
        ]
