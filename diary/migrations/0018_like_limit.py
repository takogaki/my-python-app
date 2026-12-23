from django.db import migrations


def install(apps, editor):
    # Preserve grandfathered rows without allowing new excess or a counter reset.
    if editor.connection.vendor == "postgresql":
        editor.execute("""
            CREATE FUNCTION diary_guard_likes() RETURNS trigger LANGUAGE plpgsql AS $$
            BEGIN
              IF (TG_OP = 'INSERT' AND NEW.like_count > 10) OR
                 (TG_OP = 'UPDATE' AND (NEW.like_count < OLD.like_count OR
                  (NEW.like_count > 10 AND NEW.like_count <> OLD.like_count))) THEN
                RAISE EXCEPTION 'diary like limit' USING ERRCODE='23514';
              END IF;
              RETURN NEW;
            END $$""")
        editor.execute("""CREATE TRIGGER diary_like_limit BEFORE INSERT OR UPDATE
            ON diary_likerecord FOR EACH ROW EXECUTE FUNCTION diary_guard_likes()""")
    elif editor.connection.vendor == "sqlite":
        for op, condition in [
            ("INSERT", "NEW.like_count > 10"),
            ("UPDATE", "NEW.like_count < OLD.like_count OR (NEW.like_count > 10 AND NEW.like_count <> OLD.like_count)"),
        ]:
            editor.execute(f"""CREATE TRIGGER diary_like_limit_{op} BEFORE {op}
                ON diary_likerecord WHEN {condition}
                BEGIN SELECT RAISE(ABORT, 'diary like limit'); END""")
    else:
        raise NotImplementedError("Diary guard requires PostgreSQL or SQLite")


def remove(apps, editor):
    if editor.connection.vendor == "postgresql":
        editor.execute("DROP TRIGGER diary_like_limit ON diary_likerecord")
        editor.execute("DROP FUNCTION diary_guard_likes()")
    else:
        for op in ("INSERT", "UPDATE"):
            editor.execute(f"DROP TRIGGER IF EXISTS diary_like_limit_{op}")


class Migration(migrations.Migration):
    dependencies = [("diary", "0017_likerecord_legacy_units")]
    operations = [migrations.RunPython(install, remove)]
