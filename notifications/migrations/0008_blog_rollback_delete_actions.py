from django.conf import settings
from django.db import migrations


RELATIONS = (
    ("blog", "Comment", "reply_target", "SET NULL"),
    ("blog", "CommentLike", "comment", "CASCADE"),
    ("blog", "CommentLike", "user", "CASCADE"),
    ("notifications", "Notification", "comment", "SET NULL"),
)


def _apply(apps, schema_editor, reverse=False):
    if schema_editor.connection.vendor != "postgresql":
        return
    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        for app, name, field_name, action in RELATIONS:
            model = apps.get_model(app, name)
            field = model._meta.get_field(field_name)
            table = model._meta.db_table
            target = field.target_field
            target_table = target.model._meta.db_table
            constraints = schema_editor.connection.introspection.get_constraints(cursor, table)
            matches = [
                name for name, info in constraints.items()
                if info["columns"] == [field.column]
                and info["foreign_key"] == (target_table, target.column)
            ]
            if len(matches) != 1:
                raise RuntimeError(f"Expected one foreign key for {table}.{field.column}")
            constraint = quote(matches[0])
            delete_action = "NO ACTION" if reverse else action
            schema_editor.execute(f"ALTER TABLE {quote(table)} DROP CONSTRAINT {constraint}")
            schema_editor.execute(
                f"ALTER TABLE {quote(table)} ADD CONSTRAINT {constraint} "
                f"FOREIGN KEY ({quote(field.column)}) "
                f"REFERENCES {quote(target_table)} ({quote(target.column)}) "
                f"ON DELETE {delete_action} DEFERRABLE INITIALLY DEFERRED"
            )


def enable_rollback_delete_actions(apps, schema_editor):
    # The pre-release ORM does not know these relations when deleting a row.
    _apply(apps, schema_editor)


def restore_default_delete_actions(apps, schema_editor):
    _apply(apps, schema_editor, reverse=True)


class Migration(migrations.Migration):
    dependencies = [
        ("blog", "0040_alter_comment_reply_target_name"),
        ("notifications", "0007_notification_comment"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(enable_rollback_delete_actions, restore_default_delete_actions),
    ]
