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


def validate_mp4(upload):
    """Validate bounded ISO BMFF boxes without decoding untrusted video."""
    if upload.size > 10 * 1024 * 1024:
        raise ValidationError("動画の容量は10MB以下にしてください。")
    try:
        header = upload.read(16)
        size = int.from_bytes(header[:4], "big")
        if (len(header) != 16 or header[4:8] != b"ftyp" or not 16 <= size <= min(upload.size, 512)
                or header[8:12] not in {b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V ", b"dash"}):
            raise ValidationError("MP4形式の動画を選択してください。")
        position = size
        boxes = set()
        for _ in range(2048):
            if position == upload.size:
                break
            upload.seek(position)
            header = upload.read(8)
            size = int.from_bytes(header[:4], "big")
            if len(header) != 8 or size < 8 or position + size > upload.size:
                raise ValidationError("MP4ファイルを読み取れませんでした。")
            boxes.add(header[4:8])
            position += size
        if position != upload.size or not {b"moov", b"mdat"}.issubset(boxes):
            raise ValidationError("MP4ファイルを読み取れませんでした。")
    finally:
        upload.seek(0)
