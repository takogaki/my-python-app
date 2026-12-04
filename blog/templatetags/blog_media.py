from urllib.parse import urlsplit

from cloudinary.utils import cloudinary_url
from django import template
from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.core.files.storage import FileSystemStorage

from blog.validators import is_safe_video_url

register = template.Library()


@register.filter
def safe_blog_video(value):
    return bool(value) and is_safe_video_url(value)


@register.filter
def blog_image_url(image):
    if not image:
        return ""

    try:
        source = urlsplit(image.name)
    except ValueError:
        return ""
    if getattr(settings, "STAGING_LOCAL_MEDIA", False):
        return image.url
    if source.scheme or source.netloc:
        if source.scheme == "https" and source.netloc == "res.cloudinary.com":
            return image.name
        return ""

    storage = image.storage
    if isinstance(storage, FileSystemStorage) and settings.CLOUDINARY_PUBLIC_CLOUD_NAME:
        try:
            exists_locally = storage.exists(image.name)
        except SuspiciousFileOperation:
            return ""
        if not exists_locally:
            # Historical Cloudinary records hold a public ID rather than a URL.
            return cloudinary_url(
                image.name,
                cloud_name=settings.CLOUDINARY_PUBLIC_CLOUD_NAME,
                secure=True,
                resource_type="image",
            )[0]
    return image.url


@register.filter
def blog_image_srcset(url):
    """Only derive responsive URLs from plain, versioned public uploads."""
    if not url:
        return ""
    parsed = urlsplit(url)
    sections = parsed.path.split("/")
    if (
        parsed.scheme != "https" or parsed.netloc != "res.cloudinary.com"
        or parsed.query or parsed.fragment or len(sections) < 6
        or sections[2:4] != ["image", "upload"]
        or not sections[4].startswith("v") or not sections[4][1:].isdigit()
    ):
        return ""
    base = f"https://res.cloudinary.com/{sections[1]}/image/upload"
    asset = "/".join(sections[4:])
    return ", ".join(
        f"{base}/c_limit,w_{width}/f_auto/q_auto/{asset} {width}w" for width in (480, 800, 1200, 1600)
    )
