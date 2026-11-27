from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [("blog", "0035_postimage")]

    operations = [
        migrations.AddField(
            model_name="comment",
            name="reply_target",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.SET_NULL,
                related_name="direct_replies",
                to="blog.comment",
            ),
        ),
        migrations.AddField(
            model_name="comment",
            name="reply_target_name",
            field=models.CharField(blank=True, default="", max_length=150),
            preserve_default=False,
        ),
    ]
