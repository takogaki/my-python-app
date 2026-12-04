"""Ephemeral, private storage for synthetic staging media."""

import fcntl
import mimetypes
import shutil
import re
from pathlib import Path
from uuid import uuid4

from asgiref.sync import sync_to_async
from django.conf import settings
from django.core.files.storage import FileSystemStorage, default_storage
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.urls import reverse


class StagingQuotaExceeded(Exception):
    pass


class StagingStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(location=settings.STAGING_MEDIA_ROOT)

    def generate_filename(self, filename):
        folder, _, name = filename.rpartition("/")
        extension = Path(name).suffix.lower()
        return f"{folder}/{uuid4().hex}{extension}"

    def url(self, name):
        return reverse("stage_local_media", kwargs={"name": name})

    def _save(self, name, content):
        if not name.startswith(("videos/", "recruits/", "post_images/", "blog_videos/")):
            raise ValueError("This upload is disabled on staging.")
        root = Path(self.location)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        lock_path = root / ".quota.lock"
        with lock_path.open("a") as lock:
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
            used = sum(entry.stat().st_size for entry in root.rglob("*") if entry.is_file())
            limit = getattr(settings, "STAGING_MEDIA_QUOTA_BYTES", 128 * 1024 * 1024)
            if (content.size > 20 * 1024 * 1024 or used + content.size > limit
                    or shutil.disk_usage(root).free - content.size < 32 * 1024 * 1024):
                raise StagingQuotaExceeded
            return super()._save(name, content)


def local_response(request, name):
    try:
        length = default_storage.size(name)
    except FileNotFoundError as exc:
        raise Http404 from exc
    if not 0 < length <= 20 * 1024 * 1024:
        raise Http404
    start, end = 0, length - 1
    value = request.headers.get("Range")
    if value:
        match = re.fullmatch(r"bytes=([0-9]{0,9})-([0-9]{0,9})", value)
        if match and match[1]:
            start = int(match[1])
            end = min(int(match[2]), end) if match[2] else end
        elif match and match[2] and int(match[2]):
            start = max(0, length - int(match[2]))
        else:
            start = length
        if start >= length or start > end:
            return HttpResponse(status=416, headers={"Content-Range": f"bytes */{length}"})
    size = end - start + 1

    async def stream():
        with default_storage.open(name, "rb") as source:
            source.seek(start)
            remaining = size
            while remaining:
                chunk = await sync_to_async(source.read, thread_sensitive=False)(min(remaining, 65536))
                if not chunk:
                    break
                remaining -= len(chunk)
                yield chunk

    headers = {
        "Content-Length": str(size), "Accept-Ranges": "bytes",
        "X-Content-Type-Options": "nosniff",
    }
    if value:
        headers["Content-Range"] = f"bytes {start}-{end}/{length}"
    content_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
    if request.method == "HEAD":
        return HttpResponse(status=206 if value else 200, headers=headers, content_type=content_type)
    return StreamingHttpResponse(stream(), status=206 if value else 200, headers=headers, content_type=content_type)


class StagingUploadScope:
    """Keep legacy upload handlers out of the synthetic staging workflow."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        if isinstance(exception, StagingQuotaExceeded):
            return HttpResponse("検証用メディアの容量上限に達しました。", status=507)

    def process_view(self, request, view_func, view_args, view_kwargs):
        match = request.resolver_match
        if match.view_name in {
            "accounts:kyc_submit", "accounts:admin_kyc_list",
            "accounts:admin_kyc_approve", "accounts:admin_kyc_reject",
            "admin:accounts_kycsubmission_changelist",
        } or match.view_name.startswith("admin:accounts_kycsubmission_"):
            raise Http404
        if request.method in {"POST", "PUT", "PATCH"} and request.content_type == "multipart/form-data":
            if match.view_name not in {"video_upload", "recruit_create", "recruit_edit", "blog:frontpage", "blog:post_create"} and request.FILES:
                return HttpResponse("この検証環境では、この画面からファイルを送信できません。", status=403)
