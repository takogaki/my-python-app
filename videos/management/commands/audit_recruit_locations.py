from collections import Counter

from django.core.management.base import BaseCommand

from videos.models import Recruit


from videos.recruit_safety import public_location_warning


class Command(BaseCommand):
    help = "Count possible legacy recruitment location disclosures without printing content or reading media."

    def add_arguments(self, parser):
        parser.add_argument("--review-ids", action="store_true", help="Print only IDs needing manual review.")

    def handle(self, *args, **options):
        counts = Counter()
        queryset = Recruit.objects.only(
            "title", "description", "industry", "place", "prefecture", "latitude", "longitude", "image"
        )
        for recruit in queryset.iterator(chunk_size=500):
            counts["total"] += 1
            counts["private_place"] += bool(recruit.place)
            counts["private_coordinates"] += recruit.latitude is not None and recruit.longitude is not None
            counts["unrecognized_public_area"] += bool(recruit.prefecture and not recruit.public_area)
            counts["images_requiring_review"] += bool(recruit.image)
            flagged = public_location_warning(recruit.title, recruit.description, recruit.industry, recruit.place)
            counts["public_text_requiring_review"] += flagged
            if options["review_ids"] and (flagged or recruit.image or recruit.prefecture and not recruit.public_area):
                self.stdout.write(f"review_id: {recruit.pk}")
        for field in (
            "total", "private_place", "private_coordinates", "unrecognized_public_area",
            "images_requiring_review", "public_text_requiring_review",
        ):
            self.stdout.write(f"{field}: {counts[field]}")
