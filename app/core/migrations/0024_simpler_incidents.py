"""Incidents become plain records: no status, follow-up, authority or notes to add; each person has their own result.
Nothing written is lost: what has no field of its own any more goes into "What was done about it" (`action`). Who
closed an incident, and when, stays in Activity."""
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def day(d):
    return f"{d.day} {d:%b %Y}"


numbers = {}  # the highest incident number ever given, kept while SQLite rebuilds the table


def keep_number(apps, schema_editor):
    """SQLite forgets it with each rebuild, and would give a deleted incident's number to a new one."""
    with schema_editor.connection.cursor() as c:
        c.execute("SELECT seq FROM sqlite_sequence WHERE name = 'core_incident'")
        numbers["last"] = (c.fetchone() or (0,))[0]


def restore_number(apps, schema_editor):
    with schema_editor.connection.cursor() as c:
        c.execute("DELETE FROM sqlite_sequence WHERE name = 'core_incident'")
        c.execute("INSERT INTO sqlite_sequence (name, seq) VALUES ('core_incident', %s)", [numbers["last"]])


def forward(apps, schema_editor):
    Incident, Person = apps.get_model("core", "Incident"), apps.get_model("core", "IncidentPerson")
    for i in Incident.objects.select_related("owner"):
        people, visitors = list(i.people.order_by("name")), [v.strip() for v in i.visitors.splitlines() if v.strip()]
        alone, result = len(people) + len(visitors) == 1, ""
        lines = [i.first_aid.strip()]
        # one answer was for the whole incident: it is someone's own only when they were the only one. Whether they
        # had first aid was never asked, only written about ("None needed"), so that stays words
        if alone and i.hospital:
            result = "hospital"
        if i.hospital and not result:
            lines.append("Someone went to hospital.")
        elif i.hospital is False and not result:
            lines.append("Nobody went to hospital.")
        if i.told:
            lines.append("An authority was told." if i.told == "yes" else "No authority was told.")
        if i.follow_up:
            if i.why.strip():
                lines.append(f"Why it happened: {i.why.strip()}")
            by = [x for x in (i.owner and f"by {i.owner.name}", i.due and f"due {day(i.due)}",
                              f"done {day(i.done)}" if i.done else "not done yet") if x]
            lines.append(f"Follow-up: {i.action.strip()} ({', '.join(by)})")
        i.action = "\n".join(x for x in lines if x)
        i.kind = "near_miss" if i.kind == "unsafe" else i.kind
        i.save(update_fields=["action", "kind"])
        Person.objects.bulk_create([Person(incident=i, user=p, result=result) for p in people]
                                   + [Person(incident=i, name=v[:80], result=result) for v in visitors])


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0023_incidents"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(keep_number),
        migrations.CreateModel(
            name="IncidentPerson",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("name", models.CharField(blank=True, max_length=80)),
                ("result", models.CharField(blank=True, choices=[("ok", "Not hurt"), ("first_aid", "First aid"), ("hospital", "Hospital")], max_length=10)),
                ("incident", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="involved", to="core.incident")),
                ("user", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"ordering": ["pk"]},
        ),
        migrations.AddConstraint(
            model_name="incidentperson",
            constraint=models.UniqueConstraint(fields=("incident", "user"), name="once_per_incident"),
        ),
        migrations.AddField("incident", "edited", models.DateTimeField(blank=True, null=True)),
        migrations.AddField("incident", "edited_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.AlterField("incident", "place", models.CharField(blank=True, max_length=120)),
        migrations.AlterField("incident", "kind", models.CharField(choices=[("illness", "Illness"), ("injury", "Injury"), ("fire", "Fire or emergency"), ("spill", "Spill or leak"), ("near_miss", "Near miss or hazard"), ("other", "Other")], max_length=10)),
        migrations.RunPython(forward),
        *(migrations.RemoveField("incident", f) for f in ("people", "visitors", "first_aid", "hospital", "told", "status", "closed_by", "closed", "follow_up", "why", "owner", "due", "done")),
        migrations.RunPython(restore_number),
    ]
