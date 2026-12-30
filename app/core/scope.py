"""Privacy: the only place that decides what a person may see or change.

Every view gets its rows through these helpers, never through Model.objects directly. A row that
someone may not see raises Http404, so another person's data is indistinguishable from data that
does not exist.
"""
from datetime import date, timedelta

from django.db.models import Min, Q
from django.http import Http404
from django.shortcuts import get_object_or_404

from . import rules
from .models import (Activity, Attendance, Category, DayNote, Entry, EntryComment, ExtraDay, Holiday, Incident, Item, ItemPicture, ItemRequest,
                     LeaveDay, LeaveFile, LeaveRequest, Logo, Photo, StockChange, Task, TaskComment, Unlock, User, Workspace)


def entries(viewer):
    return Entry.objects.all() if viewer.is_admin else Entry.objects.filter(user=viewer)


def tasks(viewer):
    return Task.objects.all() if viewer.is_admin else Task.objects.filter(assignee=viewer)


def task_comments(viewer):
    """The conversation is the task's progress: whoever has the task now reads all of it."""
    return TaskComment.objects.all() if viewer.is_admin else TaskComment.objects.filter(task__assignee=viewer)


# ---------- tasks ----------

TASK_FIELDS = ("title", "brief", "due", "assignee", "status", "progress")  # what tasks.change changes
TASK_EDIT = ("title", "brief", "due", "assignee")  # the pencil fields on the task page
TASK_RIGHTS = (*TASK_FIELDS, "delete", "comment")


def task(viewer, pk):
    """A task the viewer may open: any for admins, an employee's own. Anyone else's is not found."""
    return get_object_or_404(tasks(viewer).select_related("assignee", "created_by"), pk=pk)


def task_rights(viewer, t):
    """What the viewer may do on a task. Admins: everything. The assignee: status, progress and comments, and on
    a task they added themselves everything but the assignee. Nobody else: nothing."""
    if viewer.is_admin:
        return set(TASK_RIGHTS)
    if t.assignee_id != viewer.pk:
        return set()
    return set(TASK_RIGHTS) - {"assignee"} if t.self_added else {"status", "progress", "comment"}


def may_open_task(viewer, t):
    """A task chip or feed item leads to the task only for those who may open it."""
    return viewer.is_admin or t.assignee_id == viewer.pk


def require_task_right(viewer, t, right):
    if right not in task_rights(viewer, t):
        raise Http404


def require_task_maker(viewer):
    """Admins create tasks for anyone; people who log work add their own."""
    if not (viewer.is_authenticated and (viewer.is_admin or viewer.logs_work)):
        raise Http404


def assignees(viewer):
    """Who the viewer may give a task to: admins anyone active who logs work, others only themselves."""
    if viewer.is_admin:
        return loggers()
    return User.objects.filter(pk=viewer.pk, logs_work=True, is_active=True)


def task_assignee(viewer, pk):
    if not str(pk).isdigit():
        raise Http404
    return get_object_or_404(assignees(viewer), pk=pk)


def require_author(viewer, c):
    """Comments are changed only by their author."""
    if c.author_id != viewer.pk:
        raise Http404


def own_task_comment(viewer, pk):
    return get_object_or_404(task_comments(viewer).select_related("task", "author"), pk=pk, author=viewer)


def attendance(viewer):
    return Attendance.objects.all() if viewer.is_admin else Attendance.objects.filter(user=viewer)


def day_notes(viewer):
    return DayNote.objects.all() if viewer.is_admin else DayNote.objects.filter(user=viewer)


def comments(viewer):
    return EntryComment.objects.all() if viewer.is_admin else EntryComment.objects.filter(entry__user=viewer)


def feed(viewer):
    """Employees get only items about their own work: their own actions, or an admin's on their work. About their
    own stationery the storekeeper's too, who may be an employee; and the storekeeper, while they are, what they were
    told about other people's requests. About incidents and swapped days, what they were told."""
    if viewer.is_admin:
        return Activity.objects.all()
    mine = (Q(actor=viewer) | Q(subject=viewer, actor__role__in=["admin", "super"])
            | Q(subject=viewer, kind=Activity.STATIONERY))
    told = Activity.notify.through.objects.filter(user=viewer).values("activity")
    mine |= Q(kind=Activity.LEAVE, nameless=True, pk__in=told)  # a day off swapped for another, for the whole office
    # an incident recorded (the first aider and its people), only while they may still open it
    mine |= Q(kind=Activity.SAFETY, pk__in=told) & (Q(incident__isnull=True) | Q(incident__in=incidents(viewer)))
    if storekeeper() == viewer:
        mine |= Q(kind=Activity.STATIONERY, pk__in=told)
    return Activity.objects.filter(mine)


def updates(viewer):
    """What others did that the viewer should know about. Employees: everything an admin did on their work.
    Admins: other people's comments, blocked and self-added tasks, and unlocks; the rest is only in Activity.
    Leave and stationery are Updates only for the people each step names (`Activity.notify`)."""
    others = feed(viewer).exclude(actor=viewer)
    named = Q(kind__in=Activity.NAMED, notify=viewer)
    rest = others.exclude(kind__in=Activity.NAMED)
    if viewer.is_admin:
        rest = rest.filter(kind__in=Activity.ADMIN_UPDATES)
    return others.filter(Q(pk__in=rest) | named).distinct()


def require_admin(viewer):
    """Admin pages (Overview, Team log, Tasks, Attendance for everyone)."""
    if not (viewer.is_authenticated and viewer.is_admin):
        raise Http404


def require_super_admin(viewer):
    """Workspace's settings and every change to people. Admins only read its People list."""
    if not (viewer.is_authenticated and viewer.is_super_admin):
        raise Http404


def may_see_profile(viewer, person_pk):
    """A profile, with its phone and photo: your own, or anyone's for admins."""
    return viewer.is_authenticated and (viewer.is_admin or viewer.pk == person_pk)


def profile(viewer, pk):
    if not may_see_profile(viewer, pk):
        raise Http404
    return get_object_or_404(User, pk=pk)


def photo(viewer, pk):
    """The photo's JPEG bytes, only to those who may see the profile."""
    ph = get_object_or_404(Photo, user=profile(viewer, pk))
    return bytes(ph.data)


PROFILE_OWN = ("name", "phone")  # only the person themselves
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


def logo():
    """The office's logo. Anyone may have it, signed in or not: the sign-in page shows it."""
    return bytes(get_object_or_404(Logo, pk=1).data)


def holidays():
    """The days off that are holidays. A holiday the office works (an extra working day on it) is not one."""
    return set(Holiday.objects.exclude(day__in=ExtraDay.objects.values("day")).values_list("day", flat=True))


def holiday_names():
    """{day: name} of the holidays that are days off."""
    return dict(Holiday.objects.exclude(day__in=ExtraDay.objects.values("day")).values_list("day", "name"))


def holiday_name(day):
    if ExtraDay.objects.filter(day=day).exists():
        return None
    return Holiday.objects.filter(day=day).values_list("name", flat=True).first()


def worked_holidays():
    """{day: name} of holidays the office works: each has an extra working day on it."""
    return dict(Holiday.objects.filter(day__in=ExtraDay.objects.values("day")).values_list("day", "name"))


def extra_days(first=None, last=None):
    """Every extra working day (in [first, last] when given) in date order, each with `instead` (the holiday it is
    in place of, or None), `needed` (it still falls on a day off: a changed weekend can leave it doing nothing) and
    `label` ('Extra working day', with the day off it makes up for and that holiday, or else its note)."""
    xs = ExtraDay.objects.select_related("added_by", "makes_up").order_by("day")
    hs = Holiday.objects.all()
    if first and last:
        xs, hs = xs.filter(day__range=(first, last)), hs.filter(day__range=(first, last))
    names, weekend = dict(hs.values_list("day", "name")), rules.office().weekend
    out = list(xs)
    for x in out:
        x.instead = names.get(x.day)
        x.needed = x.instead is not None or x.day.weekday() in weekend
        why = [f"making up for {rules.brief(x.makes_up.day)}"] if x.makes_up else []
        why += [f"in place of {x.instead}"] if x.instead else []
        x.label = " · ".join(["Extra working day", *(why or ([x.note] if x.note else []))])
    return out


def extra_labels():
    """{day: label} of the extra working days that do something now."""
    return {x.day: x.label for x in extra_days() if x.needed}


def made_up():
    """{day: 'made up on Sat 09 Jan'} of the days off the office works another day for."""
    return {off: f"made up on {rules.brief(d)}"
            for off, d in ExtraDay.objects.filter(makes_up__isnull=False).values_list("makes_up__day", "day")}


def coming_days(today, days=7):
    """One line for each extra working day and holiday in the `days` days after `today`, so nobody is caught out:
    'Sat 19 Dec: Extra working day · Annual function.'"""
    first, last = today + timedelta(days=1), today + timedelta(days=days)
    out = {x.day: x.label for x in extra_days(first, last) if x.needed}
    made = made_up()
    for d, name in Holiday.objects.filter(day__range=(first, last)).values_list("day", "name"):
        out.setdefault(d, " · ".join(["Holiday", name] + ([made[d]] if d in made else [])))
    return [f"{rules.brief(d)}: {out[d]}." for d in sorted(out)]


def calendar_admin():
    """The one admin who may also set holidays and extra working days, or None. Someone deactivated or no longer
    an admin is none."""
    p = Workspace.get().calendar_admin
    return p if p and p.is_active and p.is_admin else None


def may_set_calendar(viewer):
    return viewer.is_authenticated and (viewer.is_super_admin or calendar_admin() == viewer)


def require_calendar(viewer):
    """Adding and removing holidays and extra working days: the super admin and the admin they chose."""
    if not may_set_calendar(viewer):
        raise Http404


def days_with_entries(viewer, first, last):
    """Days in [first, last] on which anyone logged work, people who have left or stopped logging included:
    the Overview calendar's dots."""
    return set(entries(viewer).filter(day__gte=first, day__lte=last)
               .values_list("day", flat=True))


def past_lock(user, day):
    """The lock rule alone, ignoring any unlock."""
    ws = Workspace.get()
    if not ws.lock_days or ws.lock_days >= 9999:
        return False
    worked = set(Entry.objects.filter(user=user, day__gt=day).values_list("day", flat=True))
    worked |= set(Attendance.objects.filter(user=user, day__gt=day)
                  .filter(Q(time_in__isnull=False) | Q(time_out__isnull=False)).values_list("day", flat=True))
    # a full day of approved leave is like a holiday: it never counts, even if worked
    away = set(_approved_leave(user).filter(part=LeaveDay.FULL, day__gt=day).values_list("day", flat=True))
    return rules.past_lock(day, ws.lock_days, worked, holidays() | away, rules.today())


def open_unlock(user, day):
    """The unlock that keeps this day open, if any. It lasts until the end of its `until` day."""
    return Unlock.objects.filter(user=user, day=day, until__gte=rules.today()).select_related("by").first()


def is_locked(user, day):
    return past_lock(user, day) and not is_unlocked(user, day)


def is_unlocked(user, day):
    return open_unlock(user, day) is not None


def own_open_day(viewer, day):
    """A person who logs work writes only to their own, unlocked, non-future day. Admins never edit others' work."""
    if not viewer.logs_work or day > rules.today() or is_locked(viewer, day):
        raise Http404
    return day


def editable_entry(viewer, pk):
    e = get_object_or_404(Entry, pk=pk, user=viewer)
    own_open_day(viewer, e.day)
    return e


# ---------- Team log (admins) ----------

def loggers():
    """People shown in the Team log picker: active and logging work."""
    return User.objects.filter(is_active=True, logs_work=True).order_by("name")


def is_current(person):
    """Active and logging work: someone whose record runs to today. Anyone else (deactivated, or no longer
    logging work) keeps their history, which ends on the last day they did something."""
    return person.is_active and person.logs_work


def has_history(person):
    """Did this person ever log work or type an office time?"""
    return User.objects.filter(pk=person.pk).filter(_worked_between(date.min, date.max)).exists()


def on_team_log(person):
    """Whose days an admin can read: anyone who logs work, and anyone who did before (their history stays)."""
    return person.logs_work or has_history(person)


def _gone_but_worked(first, last):
    """People no longer current (deactivated, or no longer logging work) who did something in [first, last]."""
    return User.objects.filter(_worked_between(first, last)).exclude(is_active=True, logs_work=True)


def roll_call_people(day):
    """Who the Overview lists for a day: everyone active who logs work, and on past days also people who
    have since left or stopped logging work, if they did something that day (their history stays). We don't
    know when someone left, so such a person with nothing that day is left out rather than counted absent."""
    people = loggers()
    if day >= rules.today():
        return people
    left = _gone_but_worked(day, day)
    return User.objects.filter(Q(pk__in=people) | Q(pk__in=left)).order_by("name")


def _worked_between(first, last):
    """People who did something in [first, last]: a live entry or a typed office time."""
    return (Q(entries__day__range=(first, last), entries__deleted_at__isnull=True)
            | Q(attendance__day__range=(first, last), attendance__time_in__isnull=False)
            | Q(attendance__day__range=(first, last), attendance__time_out__isnull=False))


# ---------- Attendance ----------

def require_attendance(viewer):
    """Attendance is for people who log work (their own month) and admins (everyone's)."""
    if not (viewer.is_authenticated and (viewer.logs_work or viewer.is_admin)):
        raise Http404


def attendance_person(viewer, pk):
    """Whose month: an employee only their own; admins anyone who logs work or did before (history stays)."""
    require_attendance(viewer)
    if viewer.is_admin:
        return _with_history(pk)
    if pk == viewer.pk and viewer.logs_work:
        return viewer
    raise Http404


def attendance_people(viewer, first, last):
    """Who the admins' Everyone view lists for a month: everyone active who logs work (for months that have
    started), and people who have left or stopped logging work who did something that month. Nobody shows
    in months after they left."""
    require_admin(viewer)
    people = loggers() if first <= rules.today() else User.objects.none()
    left = _gone_but_worked(first, last)
    return User.objects.filter(Q(pk__in=people) | Q(pk__in=left)).order_by("name")


def last_worked_day(viewer, person):
    """The last day with an entry or office time of someone deactivated or no longer logging work: their
    record ends there, so the days after never count as absent. None for current people (runs to today)."""
    if is_current(person):
        return None
    days = [entries(viewer).filter(user=person).order_by("-day").values_list("day", flat=True).first(),
            attendance(viewer).filter(user=person).filter(Q(time_in__isnull=False) | Q(time_out__isnull=False))
            .order_by("-day").values_list("day", flat=True).first()]
    days = [d for d in days if d]
    return max(days) if days else date.min


def first_worked_days(viewer):
    """{person's pk: the first day they logged work or typed an office time}. Nobody's joining date is kept, so this is
    where a year of attendance starts for them."""
    require_admin(viewer)
    typed = attendance(viewer).filter(Q(time_in__isnull=False) | Q(time_out__isnull=False))
    out = {}
    for rows in (entries(viewer), typed):
        for pk, day in rows.order_by().values_list("user").annotate(d=Min("day")):
            out[pk] = min(day, out.get(pk, day))
    return out


def first_record_day(viewer):
    """The earliest day with an entry or office time the viewer may see: how far back the months go."""
    days = [entries(viewer).order_by("day").values_list("day", flat=True).first(),
            attendance(viewer).filter(Q(time_in__isnull=False) | Q(time_out__isnull=False))
            .order_by("day").values_list("day", flat=True).first()]
    days = [d for d in days if d]
    return min(days) if days else rules.today()


def team_person(viewer, pk):
    """Whose day an admin reads in Team log: anyone who logs work or did before (history stays)."""
    require_admin(viewer)
    return _with_history(pk)


def _with_history(pk):
    person = get_object_or_404(User, pk=pk)
    if not on_team_log(person):
        raise Http404
    return person


def team_entry(viewer, pk):
    """An entry an admin comments on from Team log: anyone's, since an entry is history."""
    require_admin(viewer)
    return get_object_or_404(Entry, pk=pk)


# ---------- comments: only the author changes them, at any time ----------

def own_comment(viewer, pk):
    return get_object_or_404(comments(viewer).select_related("entry", "author"), pk=pk, author=viewer)


def own_day_note(viewer, pk):
    return get_object_or_404(day_notes(viewer).select_related("user", "author"), pk=pk, author=viewer)


# ---------- unlock ----------

def unlock(admin, user, day):
    """Reopen a locked day until the end of the next working day. Recorded in Activity."""
    require_admin(admin)
    if not user.logs_work or day > rules.today() or not past_lock(user, day):
        raise Http404
    from datetime import timedelta

    hol, until = holidays(), rules.today() + timedelta(days=1)
    while rules.is_off(until, hol):
        until += timedelta(days=1)
    Unlock.objects.update_or_create(user=user, day=day, defaults={"by": admin, "until": until})
    Activity.objects.create(actor=admin, subject=user, day=day, kind=Activity.UNLOCK, text=f"unlocked {{whose}} day, {rules.short(day)}")
    return until


def relock(admin, user, day):
    """Lock an unlocked day again before it relocks by itself."""
    require_admin(admin)
    if not Unlock.objects.filter(user=user, day=day).delete()[0]:
        raise Http404
    Activity.objects.create(actor=admin, subject=user, day=day, kind=Activity.LOCK,
                            text=f"locked {{whose}} day again, {rules.short(day)}")


# ---------- leave ----------

def admins():
    """The active admins (the super admin included): who can review or approve leave."""
    return User.objects.filter(is_active=True, role__in=[User.ADMIN, User.SUPER]).order_by("name")


def leave_reviewer():
    """The admin who checks leave requests first, or None: until there is one, leave requests are off. Someone
    deactivated or no longer an admin is no reviewer."""
    rv = Workspace.get().leave_reviewer
    return rv if rv and rv.is_active and rv.is_admin else None


def require_leave(viewer):
    """The Leave page, Apply and every change to a request: people who log work, for their own leave."""
    if not (viewer.is_authenticated and viewer.logs_work):
        raise Http404


def own_leave(viewer):
    """The viewer's own requests, newest first."""
    return LeaveRequest.objects.filter(user=viewer)


def may_open_leave(viewer, req):
    """A request's page: the person, and admins, who see everyone's leave. Its reason and files: `may_read_leave`."""
    return viewer.is_authenticated and (req.user_id == viewer.pk or viewer.is_admin)


def may_read_leave(viewer, req):
    """A request's reason and files: the person, the reviewer, and the approvers it was forwarded to."""
    if not viewer.is_authenticated:
        return False
    if req.user_id == viewer.pk:
        return True
    rv = leave_reviewer()
    return (rv is not None and rv.pk == viewer.pk) or req.approvers.filter(pk=viewer.pk, is_active=True).exists()


def leave_request(viewer, pk):
    req = get_object_or_404(LeaveRequest.objects.select_related("user", "decided_by"), pk=pk)
    if not may_open_leave(viewer, req):
        raise Http404
    return req


def leave_file(viewer, pk):
    """A file sent with a request, only to those who may read the request."""
    f = get_object_or_404(LeaveFile.objects.select_related("request"), pk=pk)
    if not may_read_leave(viewer, f.request):
        raise Http404
    return f


def _approved_leave(people):
    """Days of approved leave of one person or several. Waiting, rejected, withdrawn and cancelled leave never
    changes a day."""
    who = {"request__user__in": people} if isinstance(people, (list, tuple)) else {"request__user": people}
    return LeaveDay.objects.filter(request__status=LeaveRequest.APPROVED, **who)


def approved_leave(viewer, people, first, last):
    """Approved leave of `people` in [first, last] for Attendance and the Overview: {user pk: {day: LeaveDay}},
    each with its request. Employees only ever get their own."""
    if not viewer.is_admin:
        people = [p for p in people if p.pk == viewer.pk]
    out = {}
    for d in _approved_leave(list(people)).filter(day__range=(first, last)).select_related("request"):
        out.setdefault(d.request.user_id, {})[d.day] = d
    return out


def leave_requests(viewer):
    """Everyone's requests: the admins' Leave page (waiting on them, the month, balances)."""
    require_admin(viewer)
    return LeaveRequest.objects.all()


def leave_people(viewer, year):
    """The admins' balances for `year`: everyone active who logs work, and anyone else with leave that year
    (their history stays)."""
    require_admin(viewer)
    had = LeaveRequest.objects.filter(status__in=LeaveRequest.HOLDS, days__day__year=year).values("user")
    return User.objects.filter(Q(is_active=True, logs_work=True) | Q(pk__in=had)).order_by("name")


def leave_person(viewer, pk):
    """Whose year an admin reads: anyone who logs work, or anyone who ever asked for leave (history stays)."""
    require_admin(viewer)
    person = get_object_or_404(User, pk=pk)
    if not (person.logs_work or LeaveRequest.objects.filter(user=person).exists()):
        raise Http404
    return person


def require_allowances(viewer):
    """Leave allowances: admins read them, the super admin sets them (workspace.set_allowances)."""
    require_admin(viewer)


# ---------- stationery ----------

def storekeeper():
    """The one person who keeps the items and hands them over, or None. Someone deactivated is no storekeeper."""
    p = Workspace.get().storekeeper
    return p if p and p.is_active else None


def stationery_approver():
    """The one admin who decides on item requests, or None. Someone deactivated or no longer an admin is none."""
    p = Workspace.get().stationery_approver
    return p if p and p.is_active and p.is_admin else None


def may_read_stock(viewer):
    """Stock, every item and what everyone has taken: the storekeeper and admins."""
    return viewer.is_authenticated and (viewer.is_admin or storekeeper() == viewer)


def require_stock(viewer):
    if not may_read_stock(viewer):
        raise Http404


def require_storekeeper(viewer):
    """Every change to an item or its stock, and handing over."""
    if not viewer.is_authenticated or storekeeper() != viewer:
        raise Http404


def require_stationery_approver(viewer):
    if not viewer.is_authenticated or stationery_approver() != viewer:
        raise Http404


def items(viewer):
    """Every item with its stock, retired ones too."""
    require_stock(viewer)
    return Item.objects.select_related("category")


def categories(viewer):
    """The categories items are sorted into, but the fixed ones (Category.FIXED)."""
    require_stock(viewer)
    return Category.objects.all()


def requestable_items():
    """What anyone may ask for. Pages for employees show only their names, units and pictures, never `stock`."""
    return Item.objects.filter(requestable=True, first_aid=False, retired=False)


def first_aid_items():
    """What is in the first-aid box, with its stock and date: anyone signed in sees it, as it is about health, not
    privacy. Whether one is low or due is for those who read stock (see safety_views)."""
    return Item.objects.filter(first_aid=True, retired=False)


def item_picture(viewer, pk):
    """An item's picture: those who read stock; others for what they may ask for, once asked for, or first aid."""
    if not may_read_stock(viewer):
        get_object_or_404(Item, Q(pk__in=requestable_items()) | Q(pk__in=own_item_requests(viewer).values("item"))
                          | Q(pk__in=first_aid_items()), pk=pk)
    return bytes(get_object_or_404(ItemPicture, pk=pk).data)


def own_item_requests(viewer):
    return ItemRequest.objects.filter(user=viewer)


def given_requests(viewer):
    """Everyone's requests that were approved: to hand over, or taken. Waiting ones are the approver's, and rejected
    and withdrawn ones stay between them and the person."""
    require_stock(viewer)
    return ItemRequest.objects.filter(status__in=[ItemRequest.APPROVED, ItemRequest.HANDED])


def office_use(viewer):
    """Stock the storekeeper used without a request: nobody's in particular."""
    require_stock(viewer)
    return StockChange.objects.filter(kind=StockChange.USE)


def stationery_people(viewer, year):
    """Everyone active, and anyone else who took something that year (their history stays)."""
    took = given_requests(viewer).filter(status=ItemRequest.HANDED, closed__year=year).values("user")
    return User.objects.filter(Q(is_active=True) | Q(pk__in=took)).order_by("name")


def stationery_person(viewer, pk):
    require_stock(viewer)
    return get_object_or_404(User, pk=pk)


def item_request(viewer, pk):
    """A request someone may act on: their own; a waiting or decided one for the approver; one that was approved
    for the storekeeper. What each may do with it is checked in `stationery`."""
    r = get_object_or_404(ItemRequest.objects.select_related("user", "item", "decided_by", "closed_by"), pk=pk)
    if not (r.user_id == viewer.pk or stationery_approver() == viewer
            or (storekeeper() == viewer and r.decided_by_id and r.status != ItemRequest.REJECTED)):
        raise Http404
    return r


# ---------- safety ----------

def first_aider():
    """The one person who is told of every incident and may see and correct them all, or None. Someone deactivated is
    none; then the admins do it."""
    p = Workspace.get().first_aider
    return p if p and p.is_active else None


def keeps_incidents(viewer):
    """Reads and edits every incident: the first aider and admins. Nothing outside Safety."""
    return viewer.is_authenticated and (viewer.is_admin or first_aider() == viewer)


def require_incidents(viewer):
    if not keeps_incidents(viewer):
        raise Http404


def incidents(viewer):
    """Every incident for the first aider and admins; for anyone else those they recorded or are involved in."""
    if keeps_incidents(viewer):
        return Incident.objects.all()
    return Incident.objects.filter(Q(reported_by=viewer) | Q(involved__user=viewer)).distinct()


def incident(viewer, pk):
    return get_object_or_404(incidents(viewer).select_related("reported_by", "edited_by"), pk=pk)


def may_open_incident(viewer, inc):
    return incidents(viewer).filter(pk=inc.pk).exists()


def incident_rights(viewer, inc):
    """What the viewer may do on an incident they may open: edit it (whoever recorded it, the first aider and admins)
    and delete it (the super admin)."""
    out = set()
    if keeps_incidents(viewer) or inc.reported_by_id == viewer.pk:
        out.add("edit")
    if viewer.is_super_admin:
        out.add("delete")
    return out


def require_edit_incident(viewer, inc):
    if "edit" not in incident_rights(viewer, inc):
        raise Http404


def day_status(person, day):
    """One person's day for Attendance and the Overview, using the Workspace settings as they are now."""
    ws = Workspace.get()
    att = Attendance.objects.filter(user=person, day=day).first()
    has_time = bool(att and (att.time_in is not None or att.time_out is not None))
    in_office = has_time or Entry.objects.filter(user=person, day=day).exists()
    leave = _approved_leave(person).filter(day=day).first()
    return rules.day_status(day, in_office, att.time_in if att else None, ws.office_start, ws.grace, holidays(),
                            leave=leave.part if leave else None, absent_at=ws.absent_at)
