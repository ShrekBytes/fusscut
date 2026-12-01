"""Tasks: every change to a task, its conversation and its feed items. Who may do what is decided in
`scope` (task_rights); each function here checks it first, so a view can't forget."""
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from . import rules, scope
from .models import COMMENT_MAX, HUES, TOO_LONG, Activity, Task, TaskComment, lit


def _log(actor, t, kind, text):
    Activity.objects.create(actor=actor, subject=t.assignee, kind=kind, text=text[:300], task=t)


def _title(v):
    v = " ".join((v or "").split())
    if not v:
        raise ValidationError("Give the task a title.")
    if len(v) > 200:
        raise ValidationError("Keep the title under 200 characters.")
    return v


def _due(v, was=None):
    """A due date from today on; an unchanged one may stay in the past."""
    try:
        d = v if isinstance(v, date) else date.fromisoformat(v or "")
    except ValueError:
        raise ValidationError("Pick a due date.")
    if d < rules.today() and d != was:
        raise ValidationError("Pick a due date from today on.")
    return d


@transaction.atomic
def create(actor, title, assignee_pk, due, brief=""):
    """An admin assigns a task to anyone who logs work; anyone who logs work adds one for themselves."""
    scope.require_task_maker(actor)
    who = scope.task_assignee(actor, assignee_pk or actor.pk)
    title, due = _title(title), _due(due)
    t = Task.objects.create(title=title, assignee=who, created_by=actor, due=due, brief=(brief or "").strip())
    t.hue = HUES[(t.pk - 1) % len(HUES)]  # in order, so tasks made one after another differ
    t.save(update_fields=["hue"])
    if t.self_added:
        _log(actor, t, Activity.SELF_ADDED, f"added {t.code} {lit(t.title)}")
    else:
        _log(actor, t, Activity.TASK, f"assigned {t.code} {lit(t.title)} to {{who}}")
    return t


STATUS = dict(Task.STATUS)


def _progress(v):
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise ValidationError("Progress is a number from 0 to 100.")
    if not 0 <= n <= 100:
        raise ValidationError("Progress is a number from 0 to 100.")
    return n


@transaction.atomic
def change(actor, t, field, v):
    """Change one thing on a task, if the actor may. Returns a short message for the toast."""
    scope.require_task_right(actor, t, field)
    if field == "title":
        t.title = _title(v)
        t.save(update_fields=["title"])
        _log(actor, t, Activity.TASK, f"renamed {t.code} to {lit(t.title)}")
        return "Title saved"
    if field == "brief":
        t.brief = (v or "").strip()
        t.save(update_fields=["brief"])
        _log(actor, t, Activity.TASK, f"changed the brief of {t.code} {lit(t.title)}")
        return "Brief saved"
    if field == "due":
        t.due = _due(v, was=t.due)
        t.save(update_fields=["due"])
        _log(actor, t, Activity.TASK, f"moved the due date of {t.code} {lit(t.title)} to {rules.WS[t.due.weekday()]} "
                                      f"{rules.short(t.due)}")
        return "Due date saved"
    if field == "assignee":
        if str(v) == str(t.assignee_id):
            return "Saved"  # also when the assignee has since been deactivated
        who = scope.task_assignee(actor, v)
        t.assignee = who
        t.save(update_fields=["assignee"])
        _log(actor, t, Activity.TASK, f"reassigned {t.code} to {{who}}")  # only the new assignee hears of it
        return f"{t.code} moved to {who.first}"
    if field == "status":
        if v not in STATUS:
            raise ValidationError("Pick a status.")
        if v == t.status:
            return f"{t.code} is {STATUS[v].lower()}"
        t.status = v
        t.done_on = rules.today() if v == "done" else None
        if v == "done":
            t.progress = 100
        t.save(update_fields=["status", "done_on", "progress"])
        _log(actor, t, Activity.BLOCKED if v == "blocked" else Activity.TASK,
             f"marked {t.code} {lit(t.title)} as {STATUS[v].lower()}")
        return f"{t.code} is now {STATUS[v].lower()}"
    if field == "progress":
        n = _progress(v)
        if n == t.progress:
            return f"{t.code} at {n}%"
        t.progress = n
        if (n and t.status == "todo") or (n < 100 and t.status == "done"):
            t.status, t.done_on = "doing", None  # work has started, or a done task has more to do
        t.save(update_fields=["progress", "status", "done_on"])
        _log(actor, t, Activity.TASK, f"moved {t.code} {lit(t.title)} to {n}%")
        return f"{t.code} at {n}%"
    raise ValidationError("Nothing to change.")


@transaction.atomic
def delete(actor, t):
    """Deleting a task never deletes the time logged against it: its entries just lose the link."""
    scope.require_task_right(actor, t, "delete")
    _log(actor, t, Activity.TASK, f"deleted {t.code} {lit(t.title)}")  # the link to the task goes with it
    code = t.code
    t.delete()
    return code


# ---------- the conversation ----------

def _comment_text(v):
    v = (v or "").strip()
    if not v:
        raise ValidationError("Write something, or delete the comment.")
    if len(v) > COMMENT_MAX:
        raise ValidationError(TOO_LONG)
    return v


def comment(actor, t, text):
    """Admins and the assignee talk on a task; the other side hears of it in Updates."""
    scope.require_task_right(actor, t, "comment")
    c = TaskComment.objects.create(task=t, author=actor, text=_comment_text(text))
    _log(actor, t, Activity.COMMENT, f"commented on {t.code} {lit(t.title)}")
    return c


def edit_comment(actor, c, text):
    """Only the author, at any time."""
    scope.require_author(actor, c)
    text = _comment_text(text)
    if text != c.text:
        c.text, c.edited = text, timezone.now()
        c.save(update_fields=["text", "edited"])


def delete_comment(actor, c):
    scope.require_author(actor, c)
    c.delete()
