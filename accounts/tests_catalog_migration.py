from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class CatalogUpgradeTests(TransactionTestCase):
    def test_upgrade_keeps_legacy_ids_and_disables_only_duplicate_choices(self):
        before = ("accounts", "0037_profile_allow_matching_profile_declined_fields_and_more")
        after = ("accounts", "0038_profile_catalog_availability")
        executor = MigrationExecutor(connection)
        self.addCleanup(lambda: MigrationExecutor(connection).migrate([after]))
        executor.migrate([before])
        old = executor.loader.project_state([before]).apps
        user = old.get_model("accounts", "CustomUser").objects.create(username="legacy")
        category = old.get_model("accounts", "JobCategory").objects.create(name="建設")
        jobs = old.get_model("accounts", "Job").objects
        first = jobs.create(name="Architect", category=category, order=1)
        duplicate = jobs.create(name=" architect ", category=category, order=2)
        profile = old.get_model("accounts", "Profile").objects.create(user=user, job=duplicate, bio="既存の自己紹介")
        grants = old.get_model("accounts", "ProfileCompletionGrant").objects
        reward = grants.create(user=user, amount=50)

        executor = MigrationExecutor(connection)
        executor.migrate([after])
        new = executor.loader.project_state([after]).apps
        job = new.get_model("accounts", "Job")
        self.assertTrue(job.objects.get(pk=first.pk).is_active)
        self.assertFalse(job.objects.get(pk=duplicate.pk).is_active)
        updated = new.get_model("accounts", "Profile").objects.get(pk=profile.pk)
        self.assertEqual((updated.job_id, updated.bio), (duplicate.pk, "既存の自己紹介"))
        self.assertEqual(new.get_model("accounts", "ProfileCompletionGrant").objects.get(pk=reward.pk).amount, 50)

    def test_previous_profile_upgrade_copies_legacy_tags_without_replacing_levels(self):
        before = ("accounts", "0036_job_jobcategory_alter_profile_job_job_category")
        executor = MigrationExecutor(connection)
        targets = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(targets))
        executor.migrate([before])
        old = executor.loader.project_state([before]).apps
        user = old.get_model("accounts", "CustomUser").objects.create(username="legacy-tags")
        profile = old.get_model("accounts", "Profile").objects.create(user=user)
        category = old.get_model("accounts", "TagCategory").objects.create(name="趣味")
        tags = old.get_model("accounts", "Tag").objects
        copied = tags.create(name="映画", category=category)
        existing = tags.create(name="音楽", category=category)
        profile.tags.add(copied, existing)
        old.get_model("accounts", "ProfileTag").objects.create(profile=profile, tag=existing, level=3)

        executor = MigrationExecutor(connection)
        executor.migrate(targets)
        new = executor.loader.project_state(targets).apps
        levels = new.get_model("accounts", "ProfileTag").objects.filter(profile_id=profile.pk)
        self.assertEqual(dict(levels.values_list("tag_id", "level")), {copied.pk: 2, existing.pk: 3})
        self.assertFalse(new.get_model("accounts", "ProfileCompletionGrant").objects.filter(user_id=user.pk).exists())
