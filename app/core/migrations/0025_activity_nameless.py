"""An Update that first aid left an item low no longer says who used it, the ones already sent included."""
from django.db import migrations, models

OLD, NEW = "used first aid that left ", "First aid was used and left "


def forward(apps, schema_editor):
    Activity = apps.get_model("core", "Activity")
    for a in Activity.objects.filter(kind="stationery", text__startswith=OLD):
        a.text, a.nameless = (NEW + a.text[len(OLD):])[:300], True
        a.save(update_fields=["text", "nameless"])


class Migration(migrations.Migration):

    dependencies = [("core", "0024_simpler_incidents")]

    operations = [
        migrations.AddField("activity", "nameless", models.BooleanField(default=False)),
        migrations.RunPython(forward, migrations.RunPython.noop),
    ]
