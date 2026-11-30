"""Privacy: the only place that decides what a person may see or change.

Every view gets its rows through these helpers, never through Model.objects directly. A row that
someone may not see raises Http404, so another person's data is indistinguishable from data that
does not exist.
"""
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404

from . import rules
from .models import Activity, Attendance, DayNote, Entry, EntryComment, Holiday, Photo, Task, Unlock, User, Workspace


def entries(viewer):
    return Entry.objects.all() if viewer.is_admin else Entry.objects.filter(user=viewer)


def tasks(viewer):
    return Task.objects.all() if viewer.is_admin else Task.objects.filter(assignee=viewer)


def attendance(viewer):
    return Attendance.objects.all() if viewer.is_admin else Attendance.objects.filter(user=viewer)


def day_notes(viewer):
    return DayNote.objects.all() if viewer.is_admin else DayNote.objects.filter(user=viewer)


def comments(viewer):
    return EntryComment.objects.all() if viewer.is_admin else EntryComment.objects.filter(entry__user=viewer)


def feed(viewer):
    """Employees get only items about their own work: their own actions, or an admin's on their work."""
    if viewer.is_admin:
        return Activity.objects.all()
    return Activity.objects.filter(Q(actor=viewer) | Q(subject=viewer, actor__role__in=["admin", "super"]))


def require_admin(viewer):
    """Admin pages (Overview, Team log, Tasks, Attendance for everyone)."""
    if not (viewer.is_authenticated and viewer.is_admin):
        raise Http404


def require_super_admin(viewer):
    """Workspace: people, roles and office settings."""
    if not (viewer.is_authenticated and viewer.is_super_admin):
        raise Http404


def may_see_profile(viewer, person_pk):
    """A profile, with its phone, emergency contact and photo: your own, or anyone's for admins."""
    return viewer.is_authenticated and (viewer.is_admin or viewer.pk == person_pk)


def profile(viewer, pk):
    if not may_see_profile(viewer, pk):
        raise Http404
    return get_object_or_404(User, pk=pk)


def photo(viewer, pk):
    """The photo's JPEG bytes, only to those who may see the profile."""
    ph = get_object_or_404(Photo, user=profile(viewer, pk))
    return bytes(ph.data)


PROFILE_OWN = ("name", "phone", "emergency")  # only the person themselves
PROFILE_SUPER = ("email", "designation")  # only the super admin, anyone's including their own


def profile_fields(viewer, person):
    """The profile fields `viewer` may change on `person`'s profile."""
    if not may_see_profile(viewer, person.pk):
        return []
    own = PROFILE_OWN if viewer.pk == person.pk else ()
    return [*own, *(PROFILE_SUPER if viewer.is_super_admin else ())]


def require_profile_field(viewer, person, field):
    if field not in profile_fields(viewer, person):
        raise Http404


def require_own_profile(viewer, person):
    """Photo and password: only ever your own."""
    if not (viewer.is_authenticated and viewer.pk == person.pk):
        raise Http404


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
    return not is_unlocked(user, day)


def is_unlocked(user, day):
    return Unlock.objects.filter(user=user, day=day, until__gte=rules.today()).exists()


def own_open_day(viewer, day):
    """A person who logs work writes only to their own, unlocked, non-future day. Admins never edit others' work."""
    if not viewer.logs_work or day > rules.today() or is_locked(viewer, day):
        raise Http404
    return day


def editable_entry(viewer, pk):
    e = get_object_or_404(Entry, pk=pk, user=viewer)
    own_open_day(viewer, e.day)
    return e



def unlock(admin, user, day):
    """Reopen a locked day until the end of the next working day. Recorded in Activity."""
    if not admin.is_admin:
        raise Http404
    from datetime import timedelta

    from .models import Activity

    hol, until = holidays(), rules.today() + timedelta(days=1)
    while rules.is_off(until, hol):
        until += timedelta(days=1)
    Unlock.objects.update_or_create(user=user, day=day, defaults={"by": admin, "until": until})
    whose = "their own day" if admin == user else f"{user.first}'s day"
    Activity.objects.create(actor=admin, subject=user, day=day, text=f"unlocked {rules.short(day)}, {whose}")


def day_status(person, day):
    """One person's day for Attendance and the Overview, using the Workspace settings as they are now."""
    ws = Workspace.get()
    att = Attendance.objects.filter(user=person, day=day).first()
    has_time = bool(att and (att.time_in is not None or att.time_out is not None))
    in_office = has_time or Entry.objects.filter(user=person, day=day).exists()
    return rules.day_status(day, in_office, att.time_in if att else None, ws.office_start, ws.grace, holidays())
