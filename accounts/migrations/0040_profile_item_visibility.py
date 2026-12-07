from django.db import migrations, models
from django.db.models import F


def copy_joint_consent(apps, schema_editor):
    profile = apps.get_model("accounts", "Profile")
    profile.objects.using(schema_editor.connection.alias).update(show_gender=F("show_age"))


def restore_joint_consent(apps, schema_editor):
    profile = apps.get_model("accounts", "Profile")
    profile.objects.using(schema_editor.connection.alias).filter(show_gender=False).update(show_age=False)


class Migration(migrations.Migration):
    dependencies = [("accounts", "0039_profile_show_bio")]

    operations = [
        # Keep the existing database column available during an app rollout.
        migrations.AlterField(
            model_name="profile",
            name="show_demographics",
            field=models.BooleanField(db_column="show_demographics", default=True),
        ),
        migrations.RenameField("profile", "show_demographics", "show_age"),
        migrations.AddField("profile", "show_gender", models.BooleanField(default=False)),
        migrations.RunPython(copy_joint_consent, restore_joint_consent),
        migrations.AlterField(
            model_name="profile",
            name="show_age",
            field=models.BooleanField(db_column="show_demographics", default=False),
        ),
        migrations.AddField("profile", "show_job", models.BooleanField(default=False)),
        migrations.AddField("profile", "show_industry", models.BooleanField(default=False)),
        migrations.AddField("profile", "show_drinking", models.BooleanField(default=False)),
        migrations.AddField("profile", "show_smoking", models.BooleanField(default=False)),
        migrations.AddField("profile", "show_income", models.BooleanField(default=False)),
        migrations.AddField("profile", "show_purpose", models.BooleanField(default=False)),
    ]
