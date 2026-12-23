from django.core.management.base import BaseCommand

from accounts.models import Profile, ProfileCompletionGrant
from accounts.profile_progress import profile_progress
from accounts.spirit import grant_existing_profile, profile_reward_amount


class Command(BaseCommand):
    help = "Preview profile completion rewards. Apply only with --apply."

    def add_arguments(self, parser):
        mode = parser.add_mutually_exclusive_group()
        mode.add_argument("--dry-run", action="store_true")
        mode.add_argument("--apply", action="store_true")

    def handle(self, *args, **options):
        candidates = Profile.objects.filter(user__is_active=True).exclude(
            user_id__in=ProfileCompletionGrant.objects.values("user_id"),
        ).select_related("user")
        count = total = 0
        for profile in candidates.iterator():
            if options["apply"]:
                grant = grant_existing_profile(profile.user_id)
                if grant is None:
                    continue
                amount = grant.amount
            else:
                if profile_progress(profile).missing:
                    continue
                amount = profile_reward_amount()
                if not amount:
                    continue
            count += 1
            total += amount
        mode = "applied" if options["apply"] else "dry-run"
        self.stdout.write(f"{mode}: {count} accounts, {total} SPIRIT")
