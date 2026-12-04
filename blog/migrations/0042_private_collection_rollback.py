from django.db import migrations


def change_owner_delete_action(apps, schema_editor, *, action="CASCADE"):
    if schema_editor.connection.vendor != "postgresql":
        return
    labels = (("PrivatePost", "owner"), ("PrivateImage", "post"), ("PrivateVideo", "post"))
    quote = schema_editor.quote_name
    with schema_editor.connection.cursor() as cursor:
        for model_name, field_name in labels:
            model = apps.get_model("blog", model_name)
            field = model._meta.get_field(field_name)
            table = model._meta.db_table
            target = field.target_field
            target_table = target.model._meta.db_table
            constraints = schema_editor.connection.introspection.get_constraints(cursor, table)
            constraint, = (
                name for name, info in constraints.items()
                if info["columns"] == [field.column]
                and info["foreign_key"] == (target_table, target.column)
            )
            schema_editor.execute(f"ALTER TABLE {quote(table)} DROP CONSTRAINT {quote(constraint)}")
            schema_editor.execute(
                f"ALTER TABLE {quote(table)} ADD CONSTRAINT {quote(constraint)} "
                f"FOREIGN KEY ({quote(field.column)}) REFERENCES {quote(target_table)} ({quote(target.column)}) "
                f"ON DELETE {action} DEFERRABLE INITIALLY DEFERRED"
            )


def reverse_owner_delete_action(apps, schema_editor):
    change_owner_delete_action(apps, schema_editor, action="NO ACTION")


class Migration(migrations.Migration):
    dependencies = [("blog", "0041_reporting_private_collection")]

    # The previous app version does not know the new collection models.
    operations = [migrations.RunPython(change_owner_delete_action, reverse_owner_delete_action)]
