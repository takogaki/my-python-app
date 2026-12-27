import os
from urllib.parse import urlsplit

from django.conf import settings


def positive_setting(name, default):
    return max(1, int(getattr(settings, name, os.environ.get(name, default))))


def spirit_rules():
    from accounts.models import SpiritRule

    amount = positive_setting("RANDOM_CALL_SPIRIT_AMOUNT", 1)
    cap = positive_setting("RANDOM_CALL_SPIRIT_DAILY_CAP", 30)
    rule = SpiritRule.resolve("call.minute", default_amount=amount)
    return (
        positive_setting("RANDOM_CALL_SPIRIT_SECONDS", 60),
        rule.unit_amount, rule.daily_cap or cap,
    )


def unavailable_in_staging():
    return bool(getattr(settings, "STAGING_HOST", None) and not settings.REDIS_URL)


def enabled():
    default = "0" if os.environ.get("RENDER") else "1"
    return os.environ.get("RANDOM_CALL_ENABLED", default) == "1"


def use_legacy_call(user_id):
    return bool(os.environ.get("RENDER")) and (not enabled() or not account_allowed(user_id))


def allowed_origins():
    origins = ["https://the-spirytus-sns.com", "https://www.the-spirytus-sns.com"]
    for value in os.environ.get("RANDOM_CALL_ALLOWED_ORIGINS", "").split(","):
        origin = value.strip().rstrip("/")
        try:
            parsed = urlsplit(origin)
            port = parsed.port
        except ValueError:
            continue
        if (
            parsed.scheme == "https" and parsed.hostname and not parsed.hostname.startswith(".")
            and "*" not in parsed.netloc and not parsed.username and not parsed.password
            and not parsed.path and not parsed.query and not parsed.fragment
            and (port is None or 0 < port <= 65535)
        ):
            origins.append(origin.lower())
    return origins


def local_hostname(hostname):
    return hostname in ("127.0.0.1", "localhost", "::1")


def max_call_seconds():
    return min(14400, max(60, positive_setting("RANDOM_CALL_MAX_SECONDS", 1800)))


def reconnect_seconds():
    return min(60, max(10, positive_setting("RANDOM_CALL_RECONNECT_SECONDS", 30)))


def account_allowed(user_id):
    value = os.environ.get("RANDOM_CALL_TEST_USER_IDS")
    if value is None:
        return not os.environ.get("RENDER") or os.environ.get("RANDOM_CALL_PUBLIC") == "1"
    return str(user_id) in {item.strip() for item in value.split(",") if item.strip().isascii() and item.strip().isdigit()}


def relax_seconds():
    return min(300, positive_setting("RANDOM_CALL_RELAX_SECONDS", 30))
