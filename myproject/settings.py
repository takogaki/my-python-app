from pathlib import Path
from ipaddress import ip_network
import os
import dj_database_url
from dotenv import load_dotenv

load_dotenv()

# ==============================
# 📁 パス設定
# ==============================
BASE_DIR = Path(__file__).resolve().parent.parent

# ==============================
# 🌍 環境設定
# ==============================
DJANGO_ENV = os.environ.get("DJANGO_ENV", "development")
DEBUG = DJANGO_ENV != "production" and os.environ.get("DJANGO_DEBUG") == "True"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-secret-key-unsafe")

# ==============================
# 🌐 ホスト設定
# ==============================
ALLOWED_HOSTS = [
    "localhost",
    "127.0.0.1",
    "my-python-app-0t2k.onrender.com",
    ".onrender.com",
    ".ngrok-free.app",
    "the-spirytus-sns.com",
    "www.the-spirytus-sns.com",
]

RENDER_EXTERNAL_HOSTNAME = os.environ.get("RENDER_EXTERNAL_HOSTNAME")
if RENDER_EXTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_EXTERNAL_HOSTNAME)

RENDER_INTERNAL_HOSTNAME = os.environ.get("RENDER_INTERNAL_HOSTNAME")
if RENDER_INTERNAL_HOSTNAME:
    ALLOWED_HOSTS.append(RENDER_INTERNAL_HOSTNAME)

SITE_URL = os.environ.get(
    "SITE_URL",
    ""
)

# ==============================
# 📦 静的ファイル（最重要）
# ==============================
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

# 共通 static フォルダ
STATICFILES_DIRS = [
    BASE_DIR / "static",
]

# 開発中は finder を使う（WhiteNoiseと相性◎）
STATICFILES_FINDERS = [
    "django.contrib.staticfiles.finders.FileSystemFinder",
    "django.contrib.staticfiles.finders.AppDirectoriesFinder",
]

# ==============================
# ☁️ ストレージ設定
# ==============================
CLOUDINARY_STORAGE = {
    name: os.environ.get(f"CLOUDINARY_{name}")
    for name in ("CLOUD_NAME", "API_KEY", "API_SECRET")
}
CLOUDINARY_PUBLIC_CLOUD_NAME = CLOUDINARY_STORAGE["CLOUD_NAME"]
cloudinary_credentials = all(CLOUDINARY_STORAGE.values())
if not cloudinary_credentials and os.environ.get("CLOUDINARY_URL"):
    # Let the SDK read its URL without overwriting it with empty values.
    CLOUDINARY_STORAGE = {}
    cloudinary_credentials = True

USE_LOCAL_MEDIA = DJANGO_ENV == "development" and not cloudinary_credentials
if USE_LOCAL_MEDIA:
    MEDIA_URL = "/media/"
    MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {
        "BACKEND": (
            "django.core.files.storage.FileSystemStorage" if USE_LOCAL_MEDIA
            else "cloudinary_storage.storage.MediaCloudinaryStorage"
        ),
    },
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

# ==============================
# 🔐 セキュリティ設定
# ==============================
if DJANGO_ENV == "production":
    SECURE_SSL_REDIRECT = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

    CSRF_COOKIE_SECURE = True
    SESSION_COOKIE_SECURE = True   # HTTPSなら必須
    SESSION_COOKIE_HTTPONLY = True

    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"

    CSRF_TRUSTED_ORIGINS = [
        "http://127.0.0.1:8000",
        "https://the-spirytus-sns.com",
        "https://www.the-spirytus-sns.com",
    ]

    SECURE_BROWSER_XSS_FILTER = True
    X_FRAME_OPTIONS = "SAMEORIGIN"
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 31536000
else:
    SECURE_SSL_REDIRECT = False

    SESSION_COOKIE_SECURE = False
    CSRF_COOKIE_SECURE = False

    SESSION_COOKIE_SAMESITE = "Lax"
    CSRF_COOKIE_SAMESITE = "Lax"

    CSRF_TRUSTED_ORIGINS = [
        "http://127.0.0.1:8000",
        "http://localhost:8000",
        "http://0.0.0.0:8000",
    ]

# ==============================
# 💳 Stripe
# ==============================
STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY")
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET")

# ==============================
# 📦 アプリ
# ==============================
INSTALLED_APPS = [
    "daphne",

    "csp",
    "channels",
    "cloudinary",

    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "cloudinary_storage",  # Cloudinary handles media only; keep Django collectstatic.
    "django.contrib.sitemaps",

    "accounts",
    "diary",
    "blog",
    "videochat",
    "user_messages",
    "notifications",
    'videos',

    # 広告関連
    "advertisements",

    # 位置情報 GPS
    'locations',

    # ランダム通話
    "random_call",
]

# ==============================
# 🧱 ミドルウェア
# ==============================
CSRF_FAILURE_VIEW = "myproject.error_views.csrf_failure"

MIDDLEWARE = [
    "csp.middleware.CSPMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",

    "myproject.middleware.VisitorSessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",

    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "myproject.preview.PreviewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",

    "django.middleware.clickjacking.XFrameOptionsMiddleware",

    "accounts.middleware.TermsAgreementMiddleware",
]

# ==============================
# 🎨 テンプレート
# ==============================
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "accounts.context_processors.user_count",
                "accounts.context_processors.visitor_counts",
                "videos.context_processors.recruit_unread_count",
                "advertisements.context_processors.external_ads",
                "accounts.context_processors.notification_unread_count",
            ],
        },
    },
]

ROOT_URLCONF = "myproject.urls"
WSGI_APPLICATION = "myproject.wsgi.application"
ASGI_APPLICATION = "myproject.asgi.application"

# ==============================
# 🗄️ DB
# ==============================
if "DATABASE_URL" in os.environ:
    DATABASES = {
        "default": dj_database_url.config(conn_max_age=0, ssl_require=True)
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

# ==============================
# 🔑 認証
# ==============================
AUTH_USER_MODEL = "accounts.CustomUser"

LOGIN_URL = "/accounts/login/"
LOGIN_REDIRECT_URL = "/after-login/"
LOGOUT_REDIRECT_URL = "/accounts/login/"

# ==============================
# 🌍 言語・時間
# ==============================
LANGUAGE_CODE = "ja"
TIME_ZONE = "Asia/Tokyo"
USE_I18N = True
USE_TZ = True

# ==============================
# 🔌 Channels（WebSocket）
# ==============================
REDIS_URL = os.environ.get("REDIS_URL")

if REDIS_URL:
    # 本番（Redisあり）
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels_redis.core.RedisChannelLayer",
            "CONFIG": {
                "hosts": [REDIS_URL],
            },
        },
    }
else:
    # 🔥 開発（Redisなし）
    CHANNEL_LAYERS = {
        "default": {
            "BACKEND": "channels.layers.InMemoryChannelLayer",
        },
    }

# ==============================
# ⚡ キャッシュ・セッション
# ==============================
BLOG_TRUSTED_PROXY_NETWORKS = tuple(
    str(ip_network(value.strip()))
    for value in os.environ.get("BLOG_TRUSTED_PROXY_NETWORKS", "").split(",")
    if value.strip()
)

# Session rows remain in Django's database so a Redis outage can still be
# handled by the application and does not block login or logout.
SESSION_ENGINE = "django.contrib.sessions.backends.db"

if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "SOCKET_CONNECT_TIMEOUT": 2,
                "SOCKET_TIMEOUT": 2,
            },
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        }
    }

# ==============================
# 📧 メール
# ==============================
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = "smtp.gmail.com"
EMAIL_PORT = 587
EMAIL_USE_TLS = True
EMAIL_TIMEOUT = 5
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD")

DEFAULT_FROM_EMAIL = EMAIL_HOST_USER
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# 500エラー通知先
ADMIN_EMAIL = os.environ.get("ADMIN_EMAIL")

ADMINS = [
    ("SPIRYTUS管理者", ADMIN_EMAIL),
] if ADMIN_EMAIL else []

# ==============================
# 🚨 エラー通知
# ==============================

ERROR_NOTIFICATION_ENVIRONMENT = "production" if DJANGO_ENV == "production" else "development"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,

    "filters": {
        "require_debug_false": {"()": "django.utils.log.RequireDebugFalse"},
    },
    "handlers": {
        "optional_statistics": {"class": "logging.StreamHandler", "level": "WARNING"},
        "mail_admins": {
            "level": "ERROR",
            "class": "myproject.error_notifications.SafeAdminEmailHandler",
            "filters": ["require_debug_false"],
        },
    },

    "loggers": {
        "myproject.optional_statistics": {
            "handlers": ["optional_statistics"], "level": "WARNING", "propagate": False,
        },
        "blog.views": {
            "handlers": ["mail_admins"],
            "level": "ERROR",
        },
        "django.request": {
            "handlers": ["mail_admins"],
            "level": "ERROR",
            "propagate": False,
        },
    },
}

# ==============================
# 🛡️ CSP（セキュリティ）
# ==============================
EXTERNAL_ADS_ENABLED = True

CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": ("'self'",),
        "script-src": (
            "'self'", "'unsafe-inline'",
            "https://www.youtube.com",
            "https://www.tiktok.com",
            "https://pagead2.googlesyndication.com",  # 広告用（必要なら）
            "https://unpkg.com",
        ),
        "style-src": ("'self'", "'unsafe-inline'", "https://unpkg.com",),
        "img-src": (
            "'self'", "data:",
            "https://res.cloudinary.com",
            "https://*.a8.net",
            "https://tile.openstreetmap.org",
            "https://*.tile.openstreetmap.org",
            "https://unpkg.com",
        ),

        # 🔥🔥🔥 これが最重要 🔥🔥🔥
        "connect-src": (
            "'self'",
            "ws://127.0.0.1:8000",
            "ws://localhost:8000",
            "wss://the-spirytus-sns.com",
            "https://ep1.adtrafficquality.google",
        ),
    }
}

# ==============================
# 🎥 アップロード制限（開発用）
# ==============================

# メモリ上限（大きい動画OKにする）
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_621_440  # Non-file request data
FILE_UPLOAD_MAX_MEMORY_SIZE = 2_621_440  # Larger uploads spool to a temporary file

# 1リクエストのアップロードサイズ制限解除寄り
DATA_UPLOAD_MAX_NUMBER_FIELDS = 10000

# ==============================
# 🔧 その他
# ==============================
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# WhiteNoise（開発用）
WHITENOISE_AUTOREFRESH = True
WHITENOISE_USE_FINDERS = True

AUTHENTICATION_BACKENDS = [
    "accounts.backends.EmailOrUsernameBackend",
]

# Production intake stays closed pending private document storage.
KYC_SUBMISSIONS_ENABLED = USE_LOCAL_MEDIA
# Temporary containment until protected recruitment photo delivery is available.
RECRUIT_PHOTO_UPLOAD_ENABLED = False
RECRUIT_SHARE_MEETING_DETAILS = os.environ.get("RECRUIT_SHARE_MEETING_DETAILS") == "1"
PROFILE_COMPLETION_SPIRIT = int(os.environ.get("PROFILE_COMPLETION_SPIRIT", "50"))
