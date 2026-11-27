from datetime import date
from pathlib import Path
from secrets import token_urlsafe

from PIL import Image, ImageDraw
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.utils import timezone

from accounts.models import Job, JobCategory, Profile, Tag, TagCategory


class Command(BaseCommand):
    help = "Create three regular users for blog QA in this worktree's local SQLite database."

    def add_arguments(self, parser):
        parser.add_argument("--reset-passwords", action="store_true")

    def handle(self, *args, **options):
        local_db = (settings.BASE_DIR / "db.sqlite3").resolve()
        local_media = (settings.BASE_DIR / "media").resolve()
        if (
            settings.DJANGO_ENV != "development"
            or connection.vendor != "sqlite"
            or Path(connection.settings_dict["NAME"]).resolve() != local_db
            or not settings.USE_LOCAL_MEDIA
            or Path(settings.MEDIA_ROOT).resolve() != local_media
        ):
            raise CommandError("Use the development worktree SQLite database and local media.")

        users = get_user_model().objects
        entries = (
            ("a", "M", 1996, "#216056", "ソフトウェア開発", "読書"),
            ("b", "F", 1998, "#85436b", "デザイナー", "写真"),
            ("c", "M", 1991, "#415e8a", "事務", "散歩"),
        )
        results = []
        with transaction.atomic():
            jobs, _ = JobCategory.objects.get_or_create(name="掲示板QA用職業")
            interests, _ = TagCategory.objects.get_or_create(name="掲示板QA用の趣味")
            for suffix, gender, birth_year, color, occupation, hobby in entries:
                username = f"test_user_{suffix}"
                email = f"{username}@spirytus-test.invalid"
                profile_data = {
                    "first_name": f"テストユーザー{suffix.upper()}",
                    "birth_date": date(birth_year, 1, 1),
                    "gender": gender,
                    "is_active": True,
                    "activation_token": None,
                }
                user, created = users.get_or_create(
                    username=username,
                    defaults={"email": email, **profile_data, "agreed_terms_at": timezone.now()},
                )
                if user.email != email or user.is_staff or user.is_superuser:
                    raise CommandError(f"{username} already exists and is not a regular blog QA user.")

                if not created:
                    users.filter(pk=user.pk).update(
                        **profile_data, agreed_terms_at=user.agreed_terms_at or timezone.now(),
                    )
                password = None
                if created or options["reset_passwords"]:
                    password = token_urlsafe(18)
                    user.set_password(password)
                    user.save(update_fields=["password"])
                profile, _ = Profile.objects.get_or_create(user=user)
                relative_path = f"profiles/blog-qa/{username}.png"
                image_path = local_media / relative_path
                if not image_path.exists():
                    image_path.parent.mkdir(parents=True, exist_ok=True)
                    avatar = Image.new("RGB", (128, 128), color)
                    draw = ImageDraw.Draw(avatar)
                    draw.ellipse((45, 20, 83, 58), fill="white")
                    draw.rounded_rectangle((25, 64, 103, 111), radius=20, fill="white")
                    avatar.save(image_path)
                job, _ = Job.objects.get_or_create(category=jobs, name=occupation)
                tag, _ = Tag.objects.get_or_create(category=interests, name=hobby)
                profile.bio = f"{profile_data['first_name']}です。趣味は{hobby}です。"
                profile.job = job
                profile.profile_image = relative_path
                profile.save(update_fields=["bio", "job", "profile_image"])
                profile.tags.add(tag)
                results.append((username, password, user.received_likes_count))

        for username, password, count in results:
            self.stdout.write(f"{username}\t{password or '(existing password)'}\tprofile likes={count}")
