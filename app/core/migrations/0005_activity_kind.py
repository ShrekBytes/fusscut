from django.db import migrations, models

KINDS = [("comment", "Comment"), ("unlock", "Unlock"), ("lock", "Lock again"), ("change", "Change on an unlocked day"),
         ("task", "Task change"), ("blocked", "Task blocked"), ("self_added", "Self-added task")]


def backfill(apps, schema_editor):
    """Feed items written before kinds existed: read the kind from the text they were written with."""
    Activity = apps.get_model("core", "Activity")
    for a in Activity.objects.all():
        t = a.text
        a.kind = ("comment" if t.startswith("commented") else "unlock" if t.startswith("unlocked")
                  else "lock" if t.startswith("locked") else "change" if " on unlocked " in t
                  else "blocked" if t.endswith("as blocked") else "self_added" if t.startswith("added T-") else "task")
        a.save(update_fields=["kind"])


class Migration(migrations.Migration):
    dependencies = [("core", "0004_comment_edited")]

    operations = [
        migrations.AddField("activity", "kind", models.CharField(choices=KINDS, default="task", max_length=12),
                            preserve_default=False),
        migrations.RunPython(backfill, migrations.RunPython.noop),
    ]
