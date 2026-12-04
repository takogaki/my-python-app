from urllib.parse import urlsplit

from django.core.exceptions import ValidationError


def is_safe_video_url(value):
    try:
        parsed = urlsplit(value)
    except ValueError:
        return False
    return bool(
        parsed.scheme in {"http", "https"}
        and parsed.hostname
        and parsed.username is None
        and parsed.password is None
    )


def validate_video_url(value):
    if value and not is_safe_video_url(value):
        raise ValidationError("認証情報を含まない http または https の動画URLを入力してください。")
    return value


COLLECTION_VIDEO_HOSTS = {
    "youtube.com", "youtu.be", "facebook.com", "fb.watch", "instagram.com",
    "tiktok.com", "linevoom.line.me", "x.com", "twitter.com", "pococha.com",
    "17.live", "live.nicovideo.jp", "nico.ms", "nicovideo.jp", "whoo.ooo",
}


def is_collection_video(value):
    if not is_safe_video_url(value):
        return False
    host = urlsplit(value).hostname.rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in COLLECTION_VIDEO_HOSTS)
