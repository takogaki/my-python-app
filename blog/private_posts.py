from io import BytesIO

from PIL import Image, ImageOps

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import connection, transaction
from django.db.models import Sum

from .models import PrivateImage, PrivatePost, PrivateVideo

IMAGE_TYPES = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}


def _bytes_used(images, videos):
    return sum(qs.aggregate(total=Sum("size"))["total"] or 0 for qs in (images, videos))


@transaction.atomic
def create_private_post(owner, post, images, video):
    quota = getattr(settings, "BLOG_PRIVATE_MEDIA_QUOTA_BYTES", 25 * 1024 * 1024)
    global_quota = getattr(settings, "BLOG_PRIVATE_MEDIA_TOTAL_BYTES", 128 * 1024 * 1024)
    incoming = sum(image.size for image in images) + (video.size if video else 0)
    if incoming:
        # Serialize storage quota accounting across database connections.
        if connection.vendor == "postgresql":
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_xact_lock(%s)", [713855001])
        get_user_model().objects.select_for_update().get(pk=owner.pk)
        images_qs, videos_qs = PrivateImage.objects.all(), PrivateVideo.objects.all()
        used = _bytes_used(images_qs.filter(post__owner=owner), videos_qs.filter(post__owner=owner))
        if used + incoming > quota:
            raise ValidationError("プライベートメディアの保存容量を超えています。不要な投稿を削除してください。")
        total = _bytes_used(images_qs, videos_qs)
        if total + incoming > global_quota:
            raise ValidationError("プライベートメディアの保存先に空きがありません。")
    entry = PrivatePost.objects.create(
        owner=owner, title=post.title, body=post.body, video_url=post.video_url or "",
    )
    for image in images:
        if image.image.width * image.image.height > 20_000_000:
            raise ValidationError("プライベート画像は1枚2000万画素以下にしてください。")
        image.seek(0)
        preview = BytesIO()
        try:
            with Image.open(image) as original:
                thumb = ImageOps.exif_transpose(original)
                thumb.thumbnail((480, 480))
                thumb.save(preview, "WEBP", quality=78)
        except (OSError, ValueError) as error:
            raise ValidationError("プレビュー用の画像を読み取れませんでした。") from error
        image.seek(0)
        thumbnail = preview.getvalue()
        incoming += len(thumbnail)
        if used + incoming > quota or total + incoming > global_quota:
            raise ValidationError("プライベートメディアの保存先に空きがありません。")
        PrivateImage.objects.create(
            post=entry, data=image.read(), thumbnail=thumbnail,
            size=image.size + len(thumbnail), content_type=IMAGE_TYPES[image.image.format],
        )
    if video:
        video.seek(0)
        PrivateVideo.objects.create(post=entry, data=video.read(), size=video.size)
    return entry
