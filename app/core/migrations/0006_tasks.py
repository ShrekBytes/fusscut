import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models


def fill_creator(apps, schema_editor):
    """Self-added tasks were created by their assignee; the rest by an admin (the super admin if any)."""
    Task, User = apps.get_model("core", "Task"), apps.get_model("core", "User")
    admin = User.objects.filter(role__in=["super", "admin"]).order_by("-role", "pk").first()
    for t in Task.objects.all():
        t.created_by_id = t.assignee_id if t.self_added or admin is None else admin.pk
        t.save(update_fields=["created_by"])


class Migration(migrations.Migration):
    dependencies = [("core", "0005_activity_kind")]

    operations = [
        migrations.AddField("task", "created_by", models.ForeignKey(
            null=True, on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.RunPython(fill_creator, migrations.RunPython.noop),
        migrations.AlterField("task", "created_by", models.ForeignKey(
            on_delete=django.db.models.deletion.PROTECT, related_name="+", to=settings.AUTH_USER_MODEL)),
        migrations.RemoveField("task", "self_added"),
        migrations.RemoveField("task", "code"),
        migrations.AddField("task", "created", models.DateTimeField(default=django.utils.timezone.now)),
        migrations.AddField("task", "done_on", models.DateField(blank=True, null=True)),
        migrations.AddConstraint("task", models.CheckConstraint(
            condition=models.Q(progress__lte=100), name="task_progress_at_most_100")),
        migrations.CreateModel(
            name="TaskComment",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created", models.DateTimeField(default=django.utils.timezone.now)),
                ("text", models.TextField()),
                ("edited", models.DateTimeField(blank=True, null=True)),
                ("author", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="+",
                                             to=settings.AUTH_USER_MODEL)),
                ("task", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="comments",
                                           to="core.task")),
            ],
            options={"ordering": ["created"]},
        ),
    ]
