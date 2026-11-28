import io
import re
import unicodedata

from django_redis.exceptions import ConnectionInterrupted
from redis.exceptions import RedisError

from PIL import Image, ImageOps, UnidentifiedImageError
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.core.files.base import ContentFile
from django.core.files.images import ImageFile
from django.utils.crypto import get_random_string


def within_limit(action, user_id, limit, window):
    key = f"recruit-rate:{action}:{user_id}"
    try:
        if cache.add(key, 1, timeout=window):
            return True
        try:
            return cache.incr(key) <= limit
        except ValueError:
            return cache.add(key, 1, timeout=window)
    except (ConnectionInterrupted, RedisError, OSError):
        # No per-process fallback: process hopping must not bypass the limit.
        return False


def clean_recruit_image(upload):
    if upload is None:
        return None
    if upload.size > 10 * 1024 * 1024:
        raise ValidationError("募集写真は10 MB以内にしてください。")
    try:
        with Image.open(upload) as source:
            if source.width * source.height > 25_000_000:
                raise ValidationError("募集写真の解像度が高すぎます。")
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((1920, 1920))
            buffer = io.BytesIO()
            # Re-encode from pixels and omit all source metadata, including EXIF GPS.
            image.save(buffer, format="JPEG", quality=85)
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise ValidationError("募集写真に使用できる画像を選択してください。") from exc
    name = f"{get_random_string(24)}.jpg"
    return ImageFile(ContentFile(buffer.getvalue()), name=name)



LOCATION_HINT = re.compile(
    r"(?:google\.[a-z.]+/maps|maps\.google\.[a-z.]+|maps\.app\.goo\.gl|goo\.gl/maps|"
    r"openstreetmap\.org|maps\.apple\.com|map\.yahoo\.co\.jp)|"
    r"\d{1,4}(?:丁目|番地|番地?\d)|\d{1,4}[-−ー]\d{1,4}[-−ー]\d{1,4}|"
    r"-?\d{1,3}\.\d{3,}\s*[,、]\s*-?\d{1,3}\.\d{3,}",
    re.IGNORECASE,
)


def public_location_warning(title, description, industry, place):
    public = unicodedata.normalize("NFKC", "\n".join((title, description, industry)))
    private = unicodedata.normalize("NFKC", place).strip()
    return bool(LOCATION_HINT.search(public) or (len(private) >= 3 and private in public))
