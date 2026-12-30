import json
from datetime import date, timedelta
from functools import cached_property, wraps

from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import SetPasswordForm
from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from . import excel, leave, rules, scope, stationery
from . import attendance as att
from .models import COMMENT_MAX, TOO_LONG, Activity, Attendance, DayNote, Entry, EntryComment, ItemRequest
from .overview import FILTERS, RollCall, open_tasks

FEED_PAGE = 4  # sidebar
UPDATES_PAGE = 10  # the Updates page
NEW_ITEMS = 3  # announced one by one as desktop notifications; more are announced as a count (app.js)


# ---------- helpers ----------

def logs_work_only(view):
    """My day and its actions exist only for people who log work, admins included."""
    @wraps(view)
    def inner(request, *a, **kw):
        if not request.user.logs_work:
            raise Http404
        return view(request, *a, **kw)
    return inner


def cal_month(cal, day):
    """The month a calendar shows: ?cal=YYYY-MM if it reads as one, else the picked day's month."""
    try:
        date.fromisoformat(f"{cal}-01")
        return cal
    except (TypeError, ValueError):
        return day.strftime("%Y-%m")


def parse_day(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        raise Http404


def is_htmx(request):
    return request.headers.get("HX-Request") and not request.headers.get("HX-History-Restore-Request")


def toast(resp, msg, undo=None):
    resp["HX-Trigger"] = json.dumps({"toast": {"msg": msg, "undo": undo}, "feedChanged": True})
    return resp


def log(actor, subject, kind, text, **ref):
    Activity.objects.create(actor=actor, subject=subject, kind=kind, text=text, **ref)


def note_unlocked(user, day, what):
    """Changes made on an unlocked day are always visible in Activity."""
    if scope.is_unlocked(user, day):
        log(user, user, Activity.CHANGE, f"{what} on unlocked {rules.short(day)}", day=day)


# ---------- My day ----------

class DayView:
    """Everything a day page shows: My day (the viewer's own day) or Team log (an admin reading `person`'s day)."""

    def __init__(self, viewer, day, *, person=None, cal=None, open_entry=None, form=None, editing=None):
        self.viewer, self.user, self.day, self.today = viewer, person or viewer, day, rules.today()
        self.team = person is not None  # Team log: read-only, with comments
        self.own = self.user == viewer
        self.base = f"/team-log/{self.user.pk}/" if self.team else "/my-day/"
        self.holidays = scope.holidays()
        self.extra = scope.extra_labels().get(day)
        self.past_lock = scope.past_lock(self.user, day)
        self.unlock = scope.open_unlock(self.user, day) if self.past_lock else None
        self.locked = self.past_lock and not self.unlock
        self.edit = not self.team and not self.locked
        self.form = form or {}
        self.editing = editing
        es = list(scope.entries(viewer).filter(user=self.user, day=day).select_related("task")
                  .prefetch_related("comments__author"))
        for e in es:
            cs = list(e.comments.all())
            for c in cs:
                c.new = self.own and not c.seen and c.author_id != viewer.id
            e.thread = cs
            e.fresh = any(c.new for c in cs)
            e.open = e.id == open_entry
        self.entries = es
        self.total = rules.clock_sum(es)
        self.multi = rules.multitask(es)
        self.items = self._items(es)
        self.span = (es[0].start, max(e.end for e in es)) if es else None
        self.cal_month = cal_month(cal, day)

    def _items(self, es):
        out, mx = [], -1
        for i, c in enumerate(rules.clusters(es)):
            if i and c[0].start - mx >= rules.BREAK_MIN:
                out.append({"kind": "gap", "mins": c[0].start - mx, "s": mx, "e": c[0].start})
            mx = max([mx] + [x.end for x in c])
            if len(c) == 1:
                out.append({"kind": "row", "e": c[0]})
            else:
                out.append({"kind": "par", "entries": c, "n": min(len(c), 3), "s": c[0].start,
                            "e": max(x.end for x in c)})
        return out

    @property
    def is_today(self):
        return self.day == self.today

    @property
    def soon(self):
        """Extra working days and holidays coming in the next 7 days, on the viewer's own today."""
        return scope.coming_days(self.today) if self.is_today and not self.team else []

    @property
    def dcls(self):
        return rules.day_cls(self.day)

    @property
    def until(self):
        """The last day an unlocked day stays open."""
        return rules.long(self.unlock.until) if self.unlock else None

    @property
    def title(self):
        return "Today" if self.is_today else rules.WD[self.day.weekday()]

    @property
    def weekday(self):
        return rules.WD[self.day.weekday()]

    @property
    def month_short(self):
        return rules.MO[self.day.month - 1]

    def _mins_by_day(self, start, end):
        rows = scope.entries(self.viewer).filter(user=self.user, day__gte=start, day__lte=end)
        by = {}
        for e in rows:
            by.setdefault(e.day, []).append(e)
        return {d: rules.clock_sum(v) for d, v in by.items()}

    @property
    def strip(self):
        ws = rules.week_start(self.day)
        days = [ws + timedelta(days=i) for i in range(7)]
        mins = self._mins_by_day(days[0], days[-1])
        out = []
        for d in days:
            m = mins.get(d, 0)
            off = rules.is_off(d, self.holidays)
            out.append({"d": d, "label": f"{rules.WS[d.weekday()]} {d.day:02d}", "dcls": rules.day_cls(d), "mins": m,
                        "fut": d > self.today, "we": off and not m, "sel": d == self.day, "td": d == self.today,
                        "tag": "Holiday" if d in self.holidays else "Weekend"})
        return out

    @property
    def prev_day(self):
        return rules.step(self.day, -1, self.holidays)

    @property
    def next_day(self):
        n = rules.step(self.day, 1, self.holidays)
        return n if n <= self.today else None

    @property
    def calendar(self):
        first, last = rules.month_bounds(self.cal_month)
        has = {d for d, m in self._mins_by_day(first, last).items() if m}
        return rules.month(self.cal_month, self.day, self.today, self.holidays, has)

    @property
    def where(self):
        by = {}
        for e in self.entries:
            by.setdefault(e.task, 0)
            by[e.task] += e.minutes
        rows = sorted(by.items(), key=lambda kv: -kv[1])
        return [{"task": t, "mins": v, "pct": min(100, v / self.total * 100) if self.total else 0} for t, v in rows]

    @cached_property
    def notes(self):
        return list(scope.day_notes(self.viewer).filter(user=self.user, day=self.day).select_related("author"))

    @cached_property
    def att(self):
        return scope.attendance(self.viewer).filter(user=self.user, day=self.day).first()

    @property
    def att_fields(self):
        a = self.att
        return [("i", "In", a.time_in if a else None), ("o", "Out", a.time_out if a else None)]

    @property
    def att_total(self):
        a = self.att
        return a.time_out - a.time_in if a and a.time_in is not None and a.time_out is not None else None

    @property
    def tasks(self):
        return scope.tasks(self.viewer).filter(assignee=self.user).exclude(status="done").order_by("-id")

    @property
    def people(self):
        """Team log picker: everyone who logs work."""
        ppl = list(scope.loggers())
        if self.user not in ppl:
            ppl.append(self.user)  # a deactivated person's history opened by its address
        for p in ppl:
            p.sel = p == self.user
        return ppl

    @property
    def form_start(self):
        if "s" in self.form:
            return self.form["s"]
        return rules.fmt_t(max(e.end for e in self.entries)) if self.entries else ""


def page(request, ctx, status=200):
    tpl = "partials/main.html" if is_htmx(request) else "my_day.html"
    return render(request, tpl, ctx, status=status)


def team_ctx(request, person, day, **kw):
    return {"v": DayView(request.user, day, person=person, **kw), "nav": "team", **side_ctx(request.user),
            "x": excel.log_choices("/export/work-log.xlsx", person, day)}


def day_page_for(request, person, team):
    """Which day page a comment change re-renders: Team log, or the viewer's own My day. Check before changing."""
    team = team or person != request.user
    if team:
        scope.require_admin(request.user)
    return team


def day_page(request, person, day, team, **kw):
    if team:
        return page(request, team_ctx(request, person, day, **kw))
    return page(request, day_ctx(request, day, **kw))


def side_ctx(user):
    """What the sidebar shows on every page: the open task count, and the feed for employees.
    Admins read Updates and Activity on the Overview; the sidebar shows only how many are unread."""
    ctx = {"open_tasks": scope.tasks(user).filter(assignee=user).exclude(status="done").count(),
           "stationery_waiting": stationery.waiting_count(user)}
    if user.is_admin:
        ctx["updates_unread"] = scope.updates(user).exclude(read_by=user).count()
        ctx["open_all"] = scope.tasks(user).exclude(status="done").count()
        ctx["leave_waiting"] = len(leave.waiting_on(user))
    else:
        ctx["feed"] = feed_ctx(user)
    return ctx


def day_ctx(request, day, **kw):
    return {"v": DayView(request.user, day, **kw), "nav": "my-day", **side_ctx(request.user)}


@logs_work_only
def soon(request, nav):
    """Pages outside this spike."""
    return render(request, "soon.html", {"nav": nav, **side_ctx(request.user)})


def home(request):
    if request.user.logs_work:
        return redirect("my_day", day=rules.today().isoformat())
    if request.user.is_admin:
        return redirect("overview")
    return redirect("stationery")  # the one page for someone who doesn't log work


def overview(request, day=None):
    """Admins only: the roll call for a day, the month calendar, and Updates and Activity."""
    scope.require_admin(request.user)
    d = parse_day(day) if day else rules.today()
    if d > rules.today():
        return redirect("overview")
    return overview_page(request, d, request.GET.get("f"), request.GET.get("open"), cal=request.GET.get("cal"))


def overview_page(request, d, f, open_pk, open_entry=None, cal=None):
    """The roll call; `open_pk` expands one person's row into their day's entries, read-only with comments,
    as on Team log (the same DayView, so the same scope)."""
    v = RollCall(request.user, d, f=f, cal=cal_month(cal, d))
    pday = None
    for r in v.rows:
        r.open = str(r.user.pk) == str(open_pk)
        if r.open:
            pday = DayView(request.user, d, person=r.user, open_entry=open_entry)
    ctx = {"v": v, "pday": pday, "nav": "overview", "open": open_tasks(request.user), "next": "/overview/",
           **side_ctx(request.user),
           "feed": feed_ctx(request.user, request.GET.get("tab", "up"), request.GET.get("p", 1), UPDATES_PAGE)}
    return render(request, "partials/overview.html" if is_htmx(request) else "overview.html", ctx)


def overview_tasks(request):
    """The Overview's Open tasks section alone, for its tabs."""
    return render(request, "partials/ovtasks.html", {"open": open_tasks(request.user, request.GET.get("t")),
                                                     "next": "/overview/"})


def _from_overview(request):
    """A comment change made inside an expanded Overview row: the Overview filter to return to, or None."""
    if (request.GET.get("in") or request.POST.get("in")) != "ov":
        return None
    f = request.GET.get("f") or request.POST.get("f")
    return f if f in FILTERS else "in"


@logs_work_only
def my_day(request, day=None):
    d = parse_day(day) if day else rules.today()
    if d > rules.today():
        return redirect("my_day", day=rules.today().isoformat())
    return page(request, day_ctx(request, d, cal=request.GET.get("cal")))


# ---------- Attendance ----------

def attendance(request):
    """A person's month, or for admins Everyone. The pick (person, month, filter) is kept in the session while
    moving around the app: the nav link and the day rows are boosted, and Back restores through htmx. A plain
    page load (a refresh, a typed address) starts again at Everyone, so the pick is never in the address."""
    scope.require_attendance(request.user)
    h = request.headers
    back = h.get("HX-Boosted") or h.get("HX-History-Restore-Request")
    partial = h.get("HX-Request") and not back
    saved = request.session.get("att", {}) if back or partial else {}
    if partial:
        pick = att.Pick(request.user, **{k: request.GET.get(k, saved.get(k)) for k in ("p", "m", "f")})
    else:
        pick = att.Pick(request.user, **saved, strict=False)
    request.session["att"] = pick.state()
    v = att.Page(pick)
    ctx = {"v": v, "nav": "attendance", **side_ctx(request.user)}
    if v.admin:
        ctx["x"] = excel.choices("/export/attendance.xlsx", scope.first_record_day(request.user),
                                 stationery.Period.of(v.first), p=pick.state()["p"], who=v.person)
    return render(request, "partials/att.html" if partial else "attendance.html", ctx)


def export_attendance(request):
    """Everyone's month or year, or one person's. For admins."""
    me = request.user
    scope.require_admin(me)
    who = att.Pick(me, request.GET.get("p")).person
    return excel.attendance_file(me, excel.asked(request.GET, scope.first_record_day(me)), who)


# ---------- entries ----------

def read_entry_form(post, day):
    s_raw, e_raw, text = post.get("s", "").strip(), post.get("e", "").strip(), post.get("d", "").strip()
    m = rules.RANGE.match(text)
    if m:
        s_raw, e_raw, text = m[1], m[2], m[3].strip()
    form = {"s": s_raw, "e": e_raw, "d": text, "k": post.get("k", "")}
    s = rules.parse_t(s_raw)
    e = rules.parse_t(e_raw, after=s) if e_raw else (rules.now_min() if day == rules.today() and not post.get("id") else None)
    if not text:
        return form, "Write what you did. A few words is enough.", "d"
    if s is None:
        return form, (f"Couldn't read the start time “{s_raw}”. Try 9:30 or 2:15 pm." if s_raw else "Add a start time."), "s"
    if e is None:
        return form, (f"Couldn't read the end time “{e_raw}”. Try 10:15 or 5 pm." if e_raw else "Add an end time."), "e"
    if e <= s:
        return form, "The end time needs to be after the start.", "e"
    form.update(start=s, end=e)
    return form, None, None


def pick_task(user, code, keep=None):
    """The task an entry is linked to: one assigned to its author, or the one it already has (an entry keeps its
    task after the task is done or moved to someone else, so logged time stays where it was)."""
    if keep and code == str(keep.pk):
        return keep
    return scope.tasks(user).filter(pk=code, assignee=user).first() if str(code).isdigit() else None


@logs_work_only
@require_POST
def entry_add(request, day):
    d = scope.own_open_day(request.user, parse_day(day))
    form, err, field = read_entry_form(request.POST, d)
    if err:
        return page(request, day_ctx(request, d, form={**form, "err": err, "field": field, "for": "new"}))
    e = Entry.objects.create(user=request.user, day=d, start=form["start"], end=form["end"], text=form["d"],
                             task=pick_task(request.user, form["k"]))
    note_unlocked(request.user, d, "added an entry")
    msg = f"Added {rules.fmt_d(e.minutes)}" + (f" to {e.task.code}" if e.task else "")
    return toast(page(request, day_ctx(request, d, form={"s": rules.fmt_t(e.end)})), msg)


@logs_work_only
def entry_edit(request, pk):
    e = scope.editable_entry(request.user, pk)
    v = DayView(request.user, e.day, editing=e.id)
    return render(request, "partials/entry_form.html", {"v": v, "e": e, "f": {}})


@logs_work_only
def entry_row(request, pk):
    e = get_object_or_404(scope.entries(request.user).select_related("task"), pk=pk, user=request.user)
    v = DayView(request.user, e.day)
    e = next(x for x in v.entries if x.id == e.id)
    return render(request, "partials/entry_row.html", {"v": v, "e": e, "only_row": True})


@logs_work_only
@require_POST
def entry_update(request, pk):
    e = scope.editable_entry(request.user, pk)
    form, err, field = read_entry_form({**request.POST.dict(), "id": pk}, e.day)
    if err:
        return page(request, day_ctx(request, e.day, editing=e.id, form={**form, "err": err, "field": field,
                                                                         "for": e.id}))
    e.start, e.end, e.text, e.task = form["start"], form["end"], form["d"], pick_task(request.user, form["k"], keep=e.task)
    e.save()
    note_unlocked(request.user, e.day, "changed an entry")
    return toast(page(request, day_ctx(request, e.day)), "Entry updated")


@logs_work_only
@require_POST
def entry_delete(request, pk):
    e = scope.editable_entry(request.user, pk)
    e.deleted_at = timezone.now()
    e.save(update_fields=["deleted_at"])
    note_unlocked(request.user, e.day, "deleted an entry")
    return toast(page(request, day_ctx(request, e.day)), "Entry deleted", undo=f"/entries/{e.id}/restore/")


@logs_work_only
@require_POST
def entry_restore(request, pk):
    e = get_object_or_404(Entry.all_objects, pk=pk, user=request.user, deleted_at__isnull=False)
    scope.own_open_day(request.user, e.day)
    e.deleted_at = None
    e.save(update_fields=["deleted_at"])
    note_unlocked(request.user, e.day, "restored an entry")
    return toast(page(request, day_ctx(request, e.day)), "Entry restored")


# ---------- comments ----------

@logs_work_only
@require_POST
def comment_add(request, pk):
    # this endpoint serves My day, so only the person's own entries; admins comment from Team log
    e = get_object_or_404(scope.entries(request.user), pk=pk, user=request.user)
    text = request.POST.get("t", "").strip()
    if len(text) > COMMENT_MAX:
        return toast(page(request, day_ctx(request, e.day, open_entry=e.id)), TOO_LONG)
    if text:
        EntryComment.objects.create(entry=e, author=request.user, text=text, seen=True)
        log(request.user, e.user, Activity.COMMENT, "commented on {whose} entry", entry=e, day=e.day)
    return toast(page(request, day_ctx(request, e.day, open_entry=e.id)), "Comment added")


@logs_work_only
@require_POST
def comments_seen(request, pk):
    e = get_object_or_404(scope.entries(request.user), pk=pk, user=request.user)
    e.comments.exclude(author=request.user).update(seen=True)
    return HttpResponse(status=204)


@logs_work_only
@require_POST
def daynote_add(request, day):
    d = parse_day(day)
    if d > rules.today():
        raise Http404
    text = request.POST.get("t", "").strip()
    if len(text) > COMMENT_MAX:
        return toast(page(request, day_ctx(request, d)), TOO_LONG)
    if text:
        DayNote.objects.create(user=request.user, day=d, author=request.user, text=text)
        log(request.user, request.user, Activity.COMMENT, "commented on {whose} day", day=d)
    return toast(page(request, day_ctx(request, d)), "Comment added")


# ---------- Team log (admins) ----------

def team_log(request, pk=None, day=None):
    scope.require_admin(request.user)
    if pk is None:
        ppl = list(scope.loggers())
        if not ppl:
            return render(request, "soon.html", {"nav": "team", "empty": "Nobody logs work yet.", **side_ctx(request.user)})
        pick = next((p for p in ppl if p != request.user), ppl[0])
        return redirect("team_log", pk=pick.pk, day=rules.today().isoformat())
    person = scope.team_person(request.user, pk)
    d = parse_day(day)
    if d > rules.today():
        return redirect("team_log", pk=person.pk, day=rules.today().isoformat())
    ctx = team_ctx(request, person, d, cal=request.GET.get("cal"))
    q = request.GET.get("q", "").strip()[:100]
    if q:
        ctx["search"] = team_search(request.user, person, q)
    return page(request, ctx)


def export_work_log(request):
    """A month of everyone's entries, or of one person's. For admins."""
    me = request.user
    scope.require_admin(me)
    p = request.GET.get("p", "all")
    if p != "all" and not p.isdecimal():
        raise Http404
    month = excel.asked({"month": request.GET.get("month", "")}, date.min)  # Team log opens any day gone by
    return excel.work_log_file(me, month, None if p == "all" else scope.team_person(me, p))


SEARCH_MAX = 200  # entries shown for one search, newest first


def team_search(viewer, person, q):
    """The person's entries, on any day, whose text contains `q` (any case), grouped by day."""
    found = list(scope.entries(viewer).filter(user=person, text__icontains=q).select_related("task")
                 .order_by("-day", "start")[:SEARCH_MAX + 1])
    shown, days = found[:SEARCH_MAX], {}
    for e in shown:
        days.setdefault(e.day, []).append(e)
    return {"q": q, "n": len(shown), "more": len(found) > SEARCH_MAX,
            "days": [{"d": d, "label": rules.WD[d.weekday()], "mon": rules.MO[d.month - 1],
                      "mins": sum(e.minutes for e in es), "entries": es} for d, es in days.items()]}


@require_POST
def team_comment(request, pk):
    e = scope.team_entry(request.user, pk)
    text = request.POST.get("t", "").strip()
    ov = _from_overview(request)
    back = (lambda: overview_page(request, e.day, ov, e.user.pk, open_entry=e.id)) if ov else (
        lambda: page(request, team_ctx(request, e.user, e.day, open_entry=e.id)))
    if len(text) > COMMENT_MAX:
        return toast(back(), TOO_LONG)
    if text:
        own = e.user == request.user
        EntryComment.objects.create(entry=e, author=request.user, text=text, seen=own)
        log(request.user, e.user, Activity.COMMENT, "commented on {whose} entry", entry=e, day=e.day)
    return toast(back(), "Comment added")


@require_POST
def team_daynote(request, pk, day):
    person, d = scope.team_person(request.user, pk), parse_day(day)
    if d > rules.today():
        raise Http404
    text = request.POST.get("t", "").strip()
    if len(text) > COMMENT_MAX:
        return toast(page(request, team_ctx(request, person, d)), TOO_LONG)
    if text:
        DayNote.objects.create(user=person, day=d, author=request.user, text=text)
        log(request.user, person, Activity.COMMENT, "commented on {whose} day", day=d)
    return toast(page(request, team_ctx(request, person, d)), "Comment added")


@require_POST
def team_unlock(request, pk, day):
    person, d = scope.team_person(request.user, pk), parse_day(day)
    scope.unlock(request.user, person, d)
    whose = "You" if person == request.user else person.name
    return toast(page(request, team_ctx(request, person, d)), f"{whose} can edit {rules.short(d)} again")


@require_POST
def team_relock(request, pk, day):
    person, d = scope.team_person(request.user, pk), parse_day(day)
    scope.relock(request.user, person, d)
    return toast(page(request, team_ctx(request, person, d)), "Day locked again")


# ---------- changing your own comment or day note (any time, never locked) ----------

def _in_team(request):
    return (request.GET.get("in") or request.POST.get("in")) in ("team", "ov")


def _bubble(request, c, **kw):
    """One comment bubble, keeping where it sits (My day, Team log, or an expanded Overview row)."""
    return render(request, "partials/comment.html", {"c": c, "team": _in_team(request), "ovf": _from_overview(request), **kw})


def comment_view(request, pk):
    """One comment bubble: Cancel from its edit form."""
    c = scope.own_comment(request.user, pk)
    return _bubble(request, c)


def comment_edit(request, pk):
    c = scope.own_comment(request.user, pk)
    if request.method == "POST":
        text = request.POST.get("t", "").strip()
        if not text or len(text) > COMMENT_MAX:
            return _bubble(request, c, editing=True, err=TOO_LONG if text else "Write something, or delete the comment.")
        if text != c.text:
            c.text, c.edited = text, timezone.now()
            c.save(update_fields=["text", "edited"])
        return toast(_bubble(request, c), "Comment saved")
    return _bubble(request, c, editing=True)


@require_POST
def comment_delete(request, pk):
    c = scope.own_comment(request.user, pk)
    e = c.entry
    team = day_page_for(request, e.user, _in_team(request))
    ov = _from_overview(request)
    c.delete()
    if ov:
        return toast(overview_page(request, e.day, ov, e.user.pk, open_entry=e.id), "Comment deleted")
    return toast(day_page(request, e.user, e.day, team, open_entry=e.id), "Comment deleted")


def daynote_view(request, pk):
    n = scope.own_day_note(request.user, pk)
    return render(request, "partials/daynote_msg.html", {"c": n, "team": _in_team(request)})


def daynote_edit(request, pk):
    n = scope.own_day_note(request.user, pk)
    if request.method == "POST":
        text = request.POST.get("t", "").strip()
        if not text or len(text) > COMMENT_MAX:
            return render(request, "partials/daynote_msg.html", {"c": n, "team": _in_team(request), "editing": True,
                                                                 "err": TOO_LONG if text else "Write something, or delete the day note."})
        team = day_page_for(request, n.user, _in_team(request))
        if text != n.text:
            n.text, n.edited = text, timezone.now()
            n.save(update_fields=["text", "edited"])
        # the day note shows twice (rail and above the entries), so refresh the whole day
        resp = toast(day_page(request, n.user, n.day, team), "Day note saved")
        resp["HX-Retarget"], resp["HX-Reswap"] = "#main", "innerHTML"
        return resp
    return render(request, "partials/daynote_msg.html", {"c": n, "team": _in_team(request), "editing": True})


@require_POST
def daynote_delete(request, pk):
    n = scope.own_day_note(request.user, pk)
    person, day = n.user, n.day
    team = day_page_for(request, person, _in_team(request))
    n.delete()
    return toast(day_page(request, person, day, team), "Day note deleted")


# ---------- office time ----------

@logs_work_only
@require_POST
def attendance_set(request, day):
    d = scope.own_open_day(request.user, parse_day(day))
    which = request.POST.get("w")
    if which not in ("i", "o"):
        raise Http404
    raw = request.POST.get("v", "").strip()
    a = Attendance.objects.filter(user=request.user, day=d).first() or Attendance(user=request.user, day=d)
    if which == "i":
        m = rules.parse_t(raw, arrival=True)
    else:
        m = rules.parse_t(raw, after=max(a.time_in or 0, rules.OFFICE_OPENS), leaving=True)
    if raw and m is None:
        return toast(page(request, day_ctx(request, d)), "Use a time like 9:05 or 6:30 pm")
    setattr(a, "time_in" if which == "i" else "time_out", m)
    if a.time_in is not None and a.time_out is not None and a.time_out <= a.time_in:
        return toast(page(request, day_ctx(request, d)), "Office out needs to be after office in")
    a.save()
    note_unlocked(request.user, d, "changed office time")
    return toast(page(request, day_ctx(request, d)), "Saved")


# ---------- feed ----------

def feed_target(user, a, tasks=None):
    """Where a feed item leads: the task it is about, if the viewer may still open it (`tasks`: the ids they
    may); else the day it is about, on My day for your own work, or on Team log."""
    if a.task_id:
        visible = tasks if tasks is not None else set(scope.tasks(user).filter(pk=a.task_id).values_list("pk", flat=True))
        return f"/tasks/{a.task_id}/" if a.task_id in visible else None
    if a.kind == Activity.LEAVE:  # a request, or your own allowance on the Leave page
        if a.leave_id:
            return f"/leave/{a.leave_id}/" if scope.may_open_leave(user, a.leave) else None
        return "/leave/" if (a.subject_id == user.id or a.nameless) and user.logs_work else None  # nameless: days swapped
    if a.kind == Activity.STATIONERY:
        return stationery_target(user, a)
    if a.kind == Activity.SAFETY:  # an incident recorded; once deleted, nowhere
        return f"/safety/incidents/{a.incident_id}/" if a.incident and scope.may_open_incident(user, a.incident) else None
    if not a.day:
        return None
    if a.subject_id == user.id and user.logs_work:
        return f"/my-day/{a.day.isoformat()}/"
    if user.is_admin and scope.on_team_log(a.subject):
        return f"/team-log/{a.subject_id}/{a.day.isoformat()}/"
    return None


def stationery_target(user, a):
    """An item that became low; a request where it is acted on now, else among what the person has; a role."""
    if a.item_id:
        return f"/stationery/stock/{a.item_id}/" if scope.may_read_stock(user) else None
    r = a.item_request
    if r is None:
        return "/stationery/" if a.subject_id == user.id else None
    if r.status == ItemRequest.WAITING and scope.stationery_approver() == user:
        return "/stationery/requests/"
    if r.status == ItemRequest.APPROVED and scope.storekeeper() == user:
        return "/stationery/hand-over/"
    if r.user_id == user.id:
        return "/stationery/mine/"
    year = rules.local(r.closed or r.created).year
    return f"/stationery/usage/{r.user_id}/?year={year}" if scope.may_read_stock(user) else None


def feed_ctx(user, tab="up", pg=1, per=FEED_PAGE):
    allq = scope.feed(user).select_related("actor", "subject", "task", "leave", "item_request", "incident")
    up = scope.updates(user).select_related("actor", "subject", "task", "leave", "item_request", "incident")
    unread = up.exclude(read_by=user)
    n_unread = unread.count()
    unread_ids = set(unread.values_list("id", flat=True))
    pages = Paginator(up if tab == "up" else allq, per)
    p = pages.get_page(pg)
    items = []
    tasks = set(scope.tasks(user).filter(pk__in=[a.task_id for a in p if a.task_id]).values_list("pk", flat=True))
    for a in p:
        html = escape(a.wording(user))
        if a.task:
            html = html.replace(a.task.code, f'<span class="tid" style="--tc:{a.task.colour}">{a.task.code}</span>', 1)
        items.append({"a": a, "you": a.actor_id == user.id, "text": mark_safe(html), "new": a.id in unread_ids,
                      "href": f"/feed/{a.id}/" if feed_target(user, a, tasks) else None})
    return {"tab": tab, "page": p, "items": items, "unread": n_unread, "full": per != FEED_PAGE}


def feed_per(request):
    return UPDATES_PAGE if request.GET.get("full") or request.POST.get("full") else FEED_PAGE


def feed(request):
    tab = request.GET.get("tab", "up")
    return render(request, "partials/feed.html",
                  {"feed": feed_ctx(request.user, tab, request.GET.get("p", 1), feed_per(request))})


def feed_new(request):
    """For desktop notifications: the unread Updates since `after`, worded as in the list, and the latest one's id
    to ask from next time. Without `after` (just switched on) only that id. Reads nothing as read."""
    me, up = request.user, scope.updates(request.user).order_by("-pk")
    latest, after = up.values_list("pk", flat=True).first() or 0, request.GET.get("after", "")
    out = {"uid": me.pk, "latest": latest, "count": 0, "items": []}
    if after.isascii() and after.isdigit() and len(after) < 19 and int(after) < latest:
        new = up.filter(pk__gt=int(after), pk__lte=latest).exclude(read_by=me)
        out["count"] = new.count()
        out["items"] = [{"id": a.pk, "text": a.line(me),
                         "url": f"/feed/{a.pk}/" if feed_target(me, a) else "/updates/"}
                        for a in reversed(new.select_related("actor", "subject", "task", "leave", "item_request",
                                                             "incident")[:NEW_ITEMS])]
    return JsonResponse(out)


def feed_open(request, pk):
    """Opening an update marks it read, then goes to the day it is about."""
    a = get_object_or_404(scope.feed(request.user).select_related("subject"), pk=pk)
    target = feed_target(request.user, a)
    if not target:
        raise Http404
    if a.actor_id != request.user.id:
        a.read_by.add(request.user)
    return redirect(target)


@require_POST
def feed_read(request):
    for a in scope.updates(request.user).exclude(read_by=request.user):
        a.read_by.add(request.user)
    return render(request, "partials/feed.html", {"feed": feed_ctx(request.user, per=feed_per(request))})


def updates(request):
    """Employees' Updates as its own page (the phone tab bar). Admins have them on the Overview."""
    if request.user.is_admin:
        return redirect("overview")
    ctx = {**side_ctx(request.user), "nav": "updates"}
    ctx["feed"] = feed_ctx(request.user, request.GET.get("tab", "up"), request.GET.get("p", 1), UPDATES_PAGE)
    return render(request, "updates.html", ctx)


# ---------- sign in ----------

class SignIn(LoginView):
    template_name = "login.html"
    redirect_authenticated_user = True

    def form_valid(self, form):
        resp = super().form_valid(form)
        if not self.request.POST.get("keep"):
            self.request.session.set_expiry(0)
        return resp



def set_password(request):
    """First sign-in with a temporary password: choose your own before anything else."""
    if not request.user.must_change_password:
        return redirect("home")
    form = SetPasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save(commit=False)
        user.must_change_password = False
        user.save()
        update_session_auth_hash(request, user)
        return redirect("home")
    return render(request, "set_password.html", {"form": form}, status=400 if form.errors else 200)
