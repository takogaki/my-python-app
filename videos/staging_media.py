"""Authenticated Cloudinary originals for synthetic Feed uploads on staging."""

import re
from struct import unpack
from urllib.parse import urlsplit
from uuid import uuid4

import cloudinary
import cloudinary.uploader
from pathlib import Path
from django.core.files.storage import default_storage
from PIL import Image, UnidentifiedImageError
from django.core.exceptions import ValidationError
from myproject.staging_storage import local_response
import requests
from asgiref.sync import sync_to_async
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from .models import PostVideo, PostVideoImage, Recruit
from .recruit_access import is_blocked, visible_recruits
from .recruit_discovery import audience_visible_recruits
from .recruit_safety import within_limit

MAX_BYTES = 20 * 1024 * 1024
ASSET = re.compile(r"spirytus-stage-feed/[a-zA-Z0-9_-]+\.(?:jpg|png|webp|gif|mp4|webm)\Z")
TYPES = {
    "jpg": "image/jpeg", "png": "image/png", "webp": "image/webp",
    "gif": "image/gif", "mp4": "video/mp4", "webm": "video/webm",
}


def enabled():
    return getattr(settings, "STAGING_FEED_MEDIA", False)


def _validate_local_video(upload, extension):
    header = upload.read(4096)
    upload.seek(0)
    if extension == ".mp4" and len(header) >= 16:
        size, kind = unpack(">I4s", header[:8])
        if kind == b"ftyp" and 16 <= size <= min(upload.size, len(header)):
            return
    if extension == ".webm" and header.startswith(b"\x1a\x45\xdf\xa3") and b"\x42\x82\x84webm" in header:
        return
    raise ValidationError("有効なMP4またはWebM動画を指定してください。")


def delete_original(resource):
    if getattr(settings, "STAGING_LOCAL_MEDIA", False):
        default_storage.delete(f"{resource.public_id}.{resource.format}")
    else:
        cloudinary.uploader.destroy(
            resource.public_id, type="authenticated", resource_type=resource.resource_type,
        )


def save_original(upload, resource_type):
    if getattr(settings, "STAGING_LOCAL_MEDIA", False):
        extension = Path(upload.name).suffix.lower()
        if resource_type == "image":
            try:
                with Image.open(upload) as image:
                    extension = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif"}[image.format]
                    image.verify()
            except (OSError, KeyError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
                raise ValidationError("画像形式を確認してください。") from exc
        else:
            _validate_local_video(upload, extension)
        upload.seek(0)
        name = default_storage.save(f"videos/{uuid4().hex}{extension}", upload)
        stem, _, media_format = name.rpartition(".")
        return cloudinary.CloudinaryResource(
            public_id=stem, format=media_format, type="authenticated", resource_type=resource_type,
        )
    resource = cloudinary.uploader.upload_resource(
        upload, type="authenticated", resource_type=resource_type,
        public_id=f"spirytus-stage-feed/{uuid4().hex}", overwrite=False,
        allowed_formats=["jpg", "png", "webp", "gif"] if resource_type == "image" else ["mp4", "webm"],
    )
    return resource


def cloud_original(name, resource_type, range_header=None, head=False):
    url = cloudinary.CloudinaryResource(
        public_id=name, type="authenticated", resource_type=resource_type,
    ).build_url(sign_url=True, secure=True, cloud_name=settings.CLOUDINARY_PUBLIC_CLOUD_NAME,
                private_cdn=False, secure_distribution=None, cname=None)
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.netloc != "res.cloudinary.com":
        raise ValueError("Unexpected media origin")
    return requests.request(
        "HEAD" if head else "GET", url, stream=True, timeout=(3, 8), allow_redirects=False,
        headers={"Range": range_header} if range_header else {},
    )


@login_required
@never_cache
@require_safe
def feed_original(request, kind, pk):
    if not enabled() or kind not in ("image", "video"):
        raise Http404
    if kind == "image":
        image = get_object_or_404(PostVideoImage.objects.select_related("post"), pk=pk)
        post, resource = image.post, image.image
        if not resource or resource.type != "authenticated" or resource.resource_type != "image":
            raise Http404
        name = f"{resource.public_id}.{resource.format}"
    else:
        post = get_object_or_404(PostVideo, pk=pk, media_type="video")
        name = post.video.name or ""
    if not post.user.is_active or is_blocked(request.user.pk, post.user_id):
        raise Http404
    if not within_limit("stage-feed-media", request.user.pk, 90, 60):
        return HttpResponse(status=429)
    if getattr(settings, "STAGING_LOCAL_MEDIA", False):
        if not re.fullmatch(r"videos/[a-f0-9]{32}\.(?:jpg|png|webp|gif|mp4|webm)", name):
            raise Http404
        return local_response(request, name)
    if not ASSET.fullmatch(name):
        raise Http404
    range_header = request.headers.get("Range")
    if range_header and not re.fullmatch(r"bytes=(?:[0-9]{1,9}-[0-9]{0,9}|-[0-9]{1,9})", range_header):
        return HttpResponse(status=416)
    try:
        upstream = cloud_original(name, kind, range_header, request.method == "HEAD")
        length = int(upstream.headers.get("Content-Length", "0"))
        if upstream.status_code == 416:
            upstream.close()
            return HttpResponse(status=416)
        if upstream.status_code not in (200, 206) or not 0 < length <= MAX_BYTES:
            upstream.close()
            return HttpResponse(status=502)
    except (requests.RequestException, ValueError):
        return HttpResponse(status=502)

    async def chunks():
        remaining = length
        source = iter(upstream.iter_content(65536))
        try:
            while remaining:
                chunk = await sync_to_async(next, thread_sensitive=False)(source, b"")
                if not chunk or len(chunk) > remaining:
                    break
                remaining -= len(chunk)
                yield chunk
        except requests.RequestException:
            return
        finally:
            upstream.close()

    if request.method == "HEAD":
        upstream.close()
        response = HttpResponse(status=upstream.status_code)
    else:
        response = StreamingHttpResponse(chunks(), status=upstream.status_code)
        response._resource_closers.append(upstream.close)
    response["Content-Type"] = TYPES[name.rsplit(".", 1)[1]]
    response["Content-Length"] = str(length)
    response["X-Content-Type-Options"] = "nosniff"
    for header in ("Accept-Ranges", "Content-Range"):
        if header in upstream.headers:
            response[header] = upstream.headers[header]
    return response


@login_required
@never_cache
@require_safe
def staging_local_media(request, name):
    if not getattr(settings, "STAGING_LOCAL_MEDIA", False):
        raise Http404
    if re.fullmatch(r"(?:post_images/[a-f0-9]{32}\.(?:png|jpe?g|webp)|blog_videos/[a-f0-9]{32}\.mp4)", name):
        from blog.models import Post, PostImage

        if name.startswith("post_images/"):
            exists = PostImage.objects.filter(image=name, post__is_hidden=False).exists()
        else:
            exists = Post.objects.filter(video_file=name, is_hidden=False).exists()
        if not exists:
            raise Http404
        if not within_limit("stage-blog-media", request.user.pk, 90, 60):
            return HttpResponse(status=429)
        return local_response(request, name)
    if not re.fullmatch(r"recruits/[a-f0-9]{32}\.jpg", name):
        raise Http404
    recruit = get_object_or_404(Recruit, image=name)
    if recruit.user_id != request.user.pk:
        visible = visible_recruits(Recruit.objects.filter(is_active=True, pk=recruit.pk), request.user)
        if not audience_visible_recruits(visible, request.user).exists():
            raise Http404
    if not within_limit("stage-feed-media", request.user.pk, 90, 60):
        return HttpResponse(status=429)
    return local_response(request, name)
