"""Privacy: the only place that decides what a person may see or change.

Every view gets its rows through these helpers, never through Model.objects directly. A row that
someone may not see raises Http404, so another person's data is indistinguishable from data that
does not exist.
"""
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404

from . import rules
from .models import Activity, Attendance, DayNote, Entry, EntryComment, Holiday, Task, Unlock, Workspace


def entries(viewer):
    return Entry.objects.all() if viewer.is_owner else Entry.objects.filter(user=viewer)


def tasks(viewer):
    return Task.objects.all() if viewer.is_owner else Task.objects.filter(assignee=viewer)


def attendance(viewer):
    return Attendance.objects.all() if viewer.is_owner else Attendance.objects.filter(user=viewer)


def day_notes(viewer):
    return DayNote.objects.all() if viewer.is_owner else DayNote.objects.filter(user=viewer)


def comments(viewer):
    return EntryComment.objects.all() if viewer.is_owner else EntryComment.objects.filter(entry__user=viewer)


def feed(viewer):
    """Members get only items about their own work: their own actions, or the owner's on their work."""
    if viewer.is_owner:
        return Activity.objects.all()
    return Activity.objects.filter(Q(actor=viewer) | Q(subject=viewer, actor__role="owner"))


def holidays():
    return set(Holiday.objects.values_list("day", flat=True))


def is_locked(user, day):
    ws = Workspace.get()
    if not ws.lock_days or ws.lock_days >= 9999:
        return False
    worked = set(Entry.objects.filter(user=user, day__gt=day).values_list("day", flat=True))
    worked |= set(Attendance.objects.filter(user=user, day__gt=day).values_list("day", flat=True))
    if not rules.past_lock(day, ws.lock_days, worked, holidays(), rules.today()):
        return False
    return not Unlock.objects.filter(user=user, day=day).exists()


def own_open_day(viewer, day):
    """A member writes only to their own, unlocked, non-future day. The owner never edits others' work."""
    if viewer.is_owner or not viewer.logs_work or day > rules.today() or is_locked(viewer, day):
        raise Http404
    return day


def editable_entry(viewer, pk):
    e = get_object_or_404(Entry, pk=pk, user=viewer)
    own_open_day(viewer, e.day)
    return e


def commentable_entry(viewer, pk):
    return get_object_or_404(entries(viewer), pk=pk)


def owner():
    from .models import User

    return User.objects.filter(role=User.OWNER).first()
