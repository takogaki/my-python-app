from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("accounts", "0038_profile_catalog_availability")]

    operations = [
        migrations.AddField(
            model_name="profile",
            name="show_bio",
            field=models.BooleanField(default=False),
        ),
    ]
