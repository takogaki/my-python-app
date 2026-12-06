import ipaddress
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.core.validators import URLValidator


ANONYMOUS_VIDEO_HOSTS = {
    "youtube.com", "youtu.be", "tiktok.com", "line.me", "pococha.com",
    "17.live", "live.nicovideo.jp", "nico.ms", "whoo.ooo", "instagram.com",
    "twitter.com", "x.com", "facebook.com", "fb.watch",
}


COLLECTION_VIDEO_HOSTS = {
    "youtube.com", "youtu.be", "facebook.com", "fb.watch", "instagram.com",
    "tiktok.com", "linevoom.line.me", "x.com", "twitter.com", "pococha.com",
    "17.live", "live.nicovideo.jp", "nico.ms", "nicovideo.jp", "whoo.ooo",
}

def validate_video_url(value, *, supported_only=False):
    if not value:
        return value
    try:
        URLValidator(schemes=["http", "https"])(value)
        if "\\" in value or any(ord(char) <= 32 or ord(char) == 127 for char in value):
            raise ValueError
        parsed = urlsplit(value)
        host = parsed.hostname.rstrip(".")
        if parsed.username is not None or parsed.password is not None:
            raise ValueError
        if parsed.port not in (None, {"http": 80, "https": 443}[parsed.scheme]):
            raise ValueError
    except (ValidationError, ValueError, AttributeError) as error:
        raise ValidationError("認証情報を含まない正しい動画URLを入力してください。") from error

    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if host == "localhost" or host.endswith((".localhost", ".local")) or (address and not address.is_global):
        raise ValidationError("公開されている動画URLを入力してください。")
    if supported_only and not any(host == domain or host.endswith("." + domain) for domain in ANONYMOUS_VIDEO_HOSTS):
        raise ValidationError("匿名投稿では対応する動画サービスのURLを入力してください。")
    return value

def is_safe_video_url(value):
    if not value:
        return False
    try:
        validate_video_url(value)
    except ValidationError:
        return False
    return True


def is_collection_video(value):
    if not is_safe_video_url(value):
        return False
    host = urlsplit(value).hostname.rstrip(".")
    return any(host == domain or host.endswith(f".{domain}") for domain in COLLECTION_VIDEO_HOSTS)
