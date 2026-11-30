import json
from calendar import monthrange
from datetime import date, timedelta
from functools import cached_property, wraps

from django.contrib.auth.views import LoginView
from django.core.paginator import Paginator
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.html import escape
from django.utils.safestring import mark_safe
from django.views.decorators.http import require_POST

from . import rules, scope
from .models import Activity, Attendance, DayNote, Entry, EntryComment, Workspace

FEED_PAGE = 4


# ---------- helpers ----------

def logs_work_only(view):
    """My day and its actions exist only for people who log work, admins included."""
    @wraps(view)
    def inner(request, *a, **kw):
        if not request.user.logs_work:
            raise Http404
        return view(request, *a, **kw)
    return inner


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


def step(d, n, holidays):
    """Previous/next day, skipping weekends and holidays."""
    while True:
        d += timedelta(days=n)
        if not rules.is_off(d, holidays):
            return d


def log(actor, subject, text, **ref):
    Activity.objects.create(actor=actor, subject=subject, text=text, **ref)


def note_unlocked(user, day, what):
    """Changes made on an unlocked day are always visible in Activity."""
    if scope.is_unlocked(user, day):
        log(user, user, f"{what} on unlocked {rules.short(day)}", day=day)


# ---------- My day ----------

class DayView:
    """Everything the My day page shows for one person and one day."""

    def __init__(self, user, day, *, cal=None, open_entry=None, form=None, editing=None):
        self.user, self.day, self.today = user, day, rules.today()
        self.holidays = scope.holidays()
        self.locked = scope.is_locked(user, day)
        self.edit = not self.locked
        self.form = form or {}
        self.editing = editing
        es = list(scope.entries(user).filter(user=user, day=day).select_related("task").prefetch_related("comments__author"))
        for e in es:
            cs = list(e.comments.all())
            e.thread = cs
            e.fresh = any(not c.seen and c.author_id != user.id for c in cs)
            e.open = e.id == open_entry
        self.entries = es
        self.total = rules.clock_sum(es)
        self.multi = rules.multitask(es)
        self.items = self._items(es)
        self.span = (es[0].start, max(e.end for e in es)) if es else None
        self.cal_month = cal or day.strftime("%Y-%m")

    def _items(self, es):
        out, mx = [], -1
        for i, c in enumerate(rules.clusters(es)):
            if i and c[0].start - mx >= 20:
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
    def wd(self):
        return rules.js_wd(self.day)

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
        rows = scope.entries(self.user).filter(user=self.user, day__gte=start, day__lte=end)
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
            out.append({"d": d, "label": f"{rules.WS[d.weekday()]} {d.day}", "wd": rules.js_wd(d), "mins": m,
                        "fut": d > self.today, "we": off and not m, "sel": d == self.day, "td": d == self.today,
                        "tag": "Holiday" if d in self.holidays else "Weekend"})
        return out

    @property
    def prev_day(self):
        return step(self.day, -1, self.holidays)

    @property
    def next_day(self):
        n = step(self.day, 1, self.holidays)
        return n if n <= self.today else None

    @property
    def calendar(self):
        y, m = map(int, self.cal_month.split("-"))
        first = date(y, m, 1)
        last = date(y, m, monthrange(y, m)[1])
        mins = self._mins_by_day(first, last)
        cells = [None] * rules.js_wd(first)
        for n in range(1, last.day + 1):
            d = date(y, m, n)
            cells.append({"d": d, "n": n, "we": rules.is_off(d, self.holidays), "sel": d == self.day,
                          "td": d == self.today, "fut": d > self.today, "has": bool(mins.get(d)),
                          "label": rules.long(d)})
        prev = (first - timedelta(days=1)).strftime("%Y-%m")
        nxt = (last + timedelta(days=1)).strftime("%Y-%m")
        return {"title": f"{rules.ML[m - 1]} {y}", "cells": cells, "prev": prev,
                "next": nxt if nxt <= self.today.strftime("%Y-%m") else None}

    @property
    def where(self):
        by = {}
        for e in self.entries:
            by.setdefault(e.task, 0)
            by[e.task] += e.minutes
        rows = sorted(by.items(), key=lambda kv: -kv[1])
        return [{"task": t, "mins": v, "pct": v / self.total * 100 if self.total else 0} for t, v in rows]

    @cached_property
    def notes(self):
        return list(scope.day_notes(self.user).filter(user=self.user, day=self.day).select_related("author"))

    @cached_property
    def att(self):
        return scope.attendance(self.user).filter(user=self.user, day=self.day).first()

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
        return scope.tasks(self.user).filter(assignee=self.user).exclude(status="done").order_by("-id")

    @property
    def form_start(self):
        if "s" in self.form:
            return self.form["s"]
        return rules.fmt_t(max(e.end for e in self.entries)) if self.entries else ""


def page(request, ctx, status=200):
    tpl = "partials/main.html" if is_htmx(request) else "my_day.html"
    return render(request, tpl, ctx, status=status)


def day_ctx(request, day, **kw):
    v = DayView(request.user, day, **kw)
    return {"v": v, "feed": feed_ctx(request.user), "nav": "my-day",
            "open_tasks": scope.tasks(request.user).filter(assignee=request.user).exclude(status="done").count()}


@logs_work_only
def soon(request, nav):
    """Pages outside this spike."""
    return render(request, "soon.html", {"nav": nav, "feed": feed_ctx(request.user),
                                         "open_tasks": scope.tasks(request.user).filter(assignee=request.user).exclude(status="done").count()})


def home(request):
    if request.user.logs_work:
        return redirect("my_day", day=rules.today().isoformat())
    if request.user.is_admin:
        return redirect("overview")
    return render(request, "soon.html", {"nav": None})


def overview(request):
    """Admins only. The real Overview is #7."""
    if not request.user.is_admin:
        raise Http404
    return render(request, "admin_placeholder.html", {"nav": "overview"})


@logs_work_only
def my_day(request, day=None):
    d = parse_day(day) if day else rules.today()
    if d > rules.today():
        return redirect("my_day", day=rules.today().isoformat())
    return page(request, day_ctx(request, d, cal=request.GET.get("cal")))


# ---------- entries ----------

def read_entry_form(post, day):
    s_raw, e_raw, text = post.get("s", "").strip(), post.get("e", "").strip(), post.get("d", "").strip()
    m = rules.RANGE.match(text)
    if m:
        s_raw, e_raw, text = m[1], m[2], m[3].strip()
    form = {"s": s_raw, "e": e_raw, "d": text, "k": post.get("k", "")}
    s = rules.parse_t(s_raw)
    e = rules.parse_t(e_raw) if e_raw else (rules.now_min() if day == rules.today() and not post.get("id") else None)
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


def pick_task(user, code):
    return scope.tasks(user).filter(pk=code, assignee=user).first() if code else None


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
    return toast(page(request, day_ctx(request, d, form={"focus": "e", "s": rules.fmt_t(e.end)})), msg)


@logs_work_only
def entry_edit(request, pk):
    e = scope.editable_entry(request.user, pk)
    v = DayView(request.user, e.day, editing=e.id)
    return render(request, "partials/entry_form.html", {"v": v, "e": e, "f": {}})


@logs_work_only
def entry_row(request, pk):
    e = get_object_or_404(scope.entries(request.user).select_related("task"), pk=pk)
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
    e.start, e.end, e.text, e.task = form["start"], form["end"], form["d"], pick_task(request.user, form["k"])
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
    if text:
        EntryComment.objects.create(entry=e, author=request.user, text=text, seen=True)
        log(request.user, e.user, "commented on their entry", entry=e, day=e.day)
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
    if text:
        DayNote.objects.create(user=request.user, day=d, author=request.user, text=text)
        log(request.user, request.user, "commented on their day", day=d)
    return toast(page(request, day_ctx(request, d)), "Comment added")


# ---------- office time ----------

@logs_work_only
@require_POST
def attendance_set(request, day):
    d = scope.own_open_day(request.user, parse_day(day))
    which = request.POST.get("w")
    if which not in ("i", "o"):
        raise Http404
    raw = request.POST.get("v", "").strip()
    m = rules.now_min() if request.POST.get("now") else (rules.parse_t(raw) if raw else None)
    if raw and m is None:
        return toast(page(request, day_ctx(request, d)), "Use a time like 9:05 or 6:30 pm")
    a, _ = Attendance.objects.get_or_create(user=request.user, day=d)
    setattr(a, "time_in" if which == "i" else "time_out", m)
    a.save()
    note_unlocked(request.user, d, "changed office time")
    msg = "Saved" if not request.POST.get("now") else ("Office in saved" if which == "i" else "Office out saved")
    return toast(page(request, day_ctx(request, d)), msg)


# ---------- feed ----------

def feed_ctx(user, tab="up", pg=1):
    allq = scope.feed(user).select_related("actor", "task")
    up = allq.exclude(actor=user)
    unread = up.exclude(read_by=user)
    n_unread = unread.count()
    unread_ids = set(unread.values_list("id", flat=True))
    pages = Paginator(up if tab == "up" else allq, FEED_PAGE)
    p = pages.get_page(pg)
    items = []
    for a in p:
        text = a.text
        if not user.is_admin:
            text = text.replace(f"{user.first}'s", "your").replace(f" to {user.first}", " to you")
            if a.actor_id == user.id:
                text = text.replace("on their ", "on your ")
        html = escape(text)
        if a.task:
            html = html.replace(a.task.code, f'<span class="tid" style="--tc:{a.task.colour}">{a.task.code}</span>', 1)
        items.append({"a": a, "you": a.actor_id == user.id, "text": mark_safe(html), "new": a.id in unread_ids,
                      "href": f"/my-day/{a.day.isoformat()}/" if a.day else None})
    return {"tab": tab, "page": p, "items": items, "unread": n_unread}


def feed(request):
    tab = request.GET.get("tab", "up")
    return render(request, "partials/feed.html", {"feed": feed_ctx(request.user, tab, request.GET.get("p", 1))})


@require_POST
def feed_read(request):
    for a in scope.feed(request.user).exclude(actor=request.user).exclude(read_by=request.user):
        a.read_by.add(request.user)
    return render(request, "partials/feed.html", {"feed": feed_ctx(request.user)})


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
    from django.contrib.auth import update_session_auth_hash
    from django.contrib.auth.forms import SetPasswordForm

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
