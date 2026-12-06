"""Leave pages: the Leave page, Apply for leave, a request's own page and its files. Who may see what is decided in
core/scope.py; every rule and change is in core/leave.py."""
from calendar import monthrange
from datetime import date, timedelta

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST

from . import leave, pictures, rules, scope
from .models import ALLOWED_KINDS, LeaveDay, LeaveRequest
from .views import is_htmx, side_ctx


# ---------- months ----------

def month_of(v, fallback, since=None):
    """'YYYY-MM' from January of this year (or of `since`) to December of the next, else `fallback`'s month."""
    now = rules.today()
    try:
        first = date.fromisoformat(f"{v}-01")
    except (TypeError, ValueError):
        first = fallback.replace(day=1)
    return min(max(first, date(since or now.year, 1, 1)), date(now.year + 1, 12, 1))


def month_cells(first):
    """The month's days in weeks from the office's first day of the week; None pads the first week."""
    last = first.replace(day=monthrange(first.year, first.month)[1])
    pad = (first.weekday() - rules.office().first) % 7
    return [None] * pad + [first + timedelta(days=i) for i in range((last - first).days + 1)]


def month_nav(first, since=None):
    now = rules.today()
    prev = (first - timedelta(days=1)).replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return {"title": f"{rules.ML[first.month - 1]} {first.year}", "ym": first.strftime("%Y-%m"),
            "prev": prev.strftime("%Y-%m") if prev.year >= (since or now.year) else None,
            "next": nxt.strftime("%Y-%m") if nxt.year <= now.year + 1 else None,
            "heads": [rules.WS[(rules.office().first + i) % 7] for i in range(7)]}


def leave_mark(d):
    """How one day of leave is written in a calendar day: 'Annual', 'Sick · first half'."""
    r = d.request
    word = r.other_what if r.kind == "other" and r.other_what else leave.KINDS[r.kind]
    return {"text": word, "half": "" if d.part == LeaveDay.FULL else leave.PARTS[d.part].lower(),
            "approved": r.status == LeaveRequest.APPROVED, "pk": r.pk}


# ---------- a request, as the lists and its page show it ----------

def status_of(req, viewer):
    """('Waiting for review', 'with Kamal Uddin'), ('Approved', 'by you') and so on."""
    who = lambda p: "you" if p == viewer else p.name
    if req.status in LeaveRequest.WAITING:
        names = [who(p) for p in leave.with_whom(req)]
        with_ = ("with " + (names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1])
                 if names else "no reviewer yet")
        return req.get_status_display(), with_
    if req.status == LeaveRequest.WITHDRAWN:
        return "Withdrawn", ""
    return req.get_status_display(), f"by {who(req.decided_by)}" if req.decided_by else ""


def describe(req, viewer):
    days = list(req.days.all())
    req.day_list = days
    req.n = sum((leave.weight(d.part) for d in days), leave.ZERO)
    req.span = leave.span([d.day for d in days]) if days else ""
    req.label = leave.kind_label(req)
    req.state, req.who = status_of(req, viewer)
    return req


# ---------- the Leave page ----------

class LeavePage:
    """A person's leave for the year: their own, or for an admin anyone's, read only (`person`)."""

    def __init__(self, viewer, m=None, person=None):
        self.viewer = viewer
        self.person = person or viewer
        self.theirs = self.person != viewer  # an admin reading someone's year
        self.base = f"/leave/team/{self.person.pk}/" if self.theirs else "/leave/"
        self.today = rules.today()
        self.year = self.today.year
        self.open = leave.reviewer() is not None
        b = leave.balances(self.person, self.year)
        self.tiles = [b[k] for k in ALLOWED_KINDS]
        self.other = b["other"]
        self.month = month_of(m, self.today)
        start = date(self.year, 1, 1)
        reqs = (scope.own_leave(self.person).filter(days__day__range=(start, date(start.year, 12, 31))).distinct()
                .select_related("decided_by").prefetch_related("days", "approvers"))
        self.requests = sorted((describe(r, viewer) for r in reqs), key=lambda r: r.day_list[0].day, reverse=True)
        self.holidays = [{"d": d, "name": n, "past": d < self.today}
                         for d, n in sorted(scope.holiday_names().items()) if d.year == self.year]

    @property
    def calendar(self):
        cells = month_cells(self.month)
        days = [c for c in cells if c]
        held = leave.held_days(self.person, days[0], days[-1])
        names, hol = scope.holiday_names(), scope.holidays()
        out = []
        for d in cells:
            if d is None:
                out.append(None)
                continue
            out.append({"d": d, "n": f"{d.day:02d}", "off": rules.is_off(d, hol), "holiday": names.get(d),
                        "today": d == self.today, "label": rules.long(d),
                        "leave": [leave_mark(x) for x in held.get(d, [])]})
        return {**month_nav(self.month), "cells": out}


def require_leave(request):
    scope.require_leave(request.user)


def index(request):
    """Your own leave: balances, a month of it, your requests this year and the year's holidays."""
    require_leave(request)
    return year_page(request, LeavePage(request.user, request.GET.get("m")))


def person(request, pk):
    """An admin reading someone's leave for the year, read only."""
    who = scope.leave_person(request.user, pk)
    return year_page(request, LeavePage(request.user, request.GET.get("m"), person=who))


def year_page(request, v):
    if is_htmx(request) and request.GET.get("m"):
        return render(request, "partials/leave_cal.html", {"v": v})
    return render(request, "leave.html", {"v": v, "nav": "leave", **side_ctx(request.user)})


# ---------- the admins' Leave page ----------

def team_mark(d):
    """One person's day of leave in everyone's month."""
    r = d.request
    part = leave.PARTS[d.part].lower()
    return {"name": r.user.name, "short": r.user.name.split()[0], "half": d.part != LeaveDay.FULL, "part": part,
            "approved": r.status == LeaveRequest.APPROVED, "pk": r.pk}


class TeamPage:
    """Requests waiting on the admin, a month of everyone's leave, and everyone's balances for the year."""
    MARKS = 3  # names written in a day; the rest as "+2"

    def __init__(self, viewer, m=None):
        self.viewer = viewer
        self.today = rules.today()
        self.year = self.today.year
        first = (scope.leave_requests(viewer).filter(status__in=LeaveRequest.HOLDS)
                 .order_by("days__day").values_list("days__day", flat=True).first())
        self.since = min(first.year, self.year) if first else self.year
        self.month = month_of(m, self.today, self.since)
        self.open = leave.reviewer() is not None
        self.has_own_leave = viewer.logs_work  # their own Leave page, beside everyone's

    @property
    def waiting(self):
        return [describe(r, self.viewer) for r in leave.waiting_on(self.viewer)]

    @property
    def calendar(self):
        cells = month_cells(self.month)
        days = [c for c in cells if c]
        held = {}
        reqs = {}
        for d in leave.everyones_days(self.viewer, days[0], days[-1]):
            held.setdefault(d.day, []).append(team_mark(d))
            reqs.setdefault(d.request_id, (d.request, []))[1].append(d.day)
        names, hol = scope.holiday_names(), scope.holidays()
        out = []
        for d in cells:
            if d is None:
                out.append(None)
                continue
            marks = held.get(d, [])
            out.append({"d": d, "n": f"{d.day:02d}", "off": rules.is_off(d, hol), "holiday": names.get(d),
                        "today": d == self.today, "label": rules.long(d), "leave": marks[:self.MARKS],
                        "more": marks[self.MARKS:]})
        month = sorted(({"pk": r.pk, "name": r.user.name, "span": leave.span(ds), "first": ds[0],
                         "approved": r.status == LeaveRequest.APPROVED} for r, ds in reqs.values()),
                       key=lambda x: (x["first"], x["name"]))
        return {**month_nav(self.month, self.since), "cells": out, "list": month, "base": "/leave/team/"}

    @property
    def balances(self):
        rows = []
        for p in scope.leave_people(self.viewer, self.year):
            b = leave.balances(p, self.year)
            rows.append({"person": p, "kinds": [b[k] for k in ALLOWED_KINDS], "other": b["other"]})
        return rows


def team(request):
    """The admins' Leave page."""
    v = TeamPage(request.user, request.GET.get("m"))
    if is_htmx(request) and request.GET.get("m"):
        return render(request, "partials/leave_team_cal.html", {"v": v})
    return render(request, "leave_team.html", {"v": v, "nav": "leave", **side_ctx(request.user)})


# ---------- Apply for leave ----------

def read_typed(post):
    """What the Apply form holds: the picked days and their parts, and the rest as typed."""
    days = {}
    for iso in post.getlist("day"):
        if iso and iso != post.get("drop"):
            days[iso] = post.get(f"part-{iso}", LeaveDay.FULL)
    return {"kind": post.get("kind", ""), "other_what": post.get("other_what", ""), "reason": post.get("reason", ""),
            "approvers": post.getlist("approvers"), "days": days}


class ApplyForm:
    def __init__(self, viewer, typed=None, m=None, err=None):
        self.viewer, self.err = viewer, err
        self.today = rules.today()
        self.t = typed or {"kind": "", "other_what": "", "reason": "", "approvers": [], "days": {}}
        try:
            self.days = leave.parse_days(self.t["days"])
            self.bad = None
        except ValidationError as e:
            self.days, self.bad = [], e.messages[0]
        first = self.days[0][0] if self.days and not m else self.today
        self.month = month_of(m, first)
        b = leave.balances(viewer, self.today.year)
        self.kinds = [{"k": k, "label": label, "b": b[k]} for k, label in leave.KINDS.items()]
        self.reviewer = leave.reviewer()
        self.picks_approvers = self.reviewer == viewer
        self.approvers = list(leave.approvers_for(viewer)) if self.picks_approvers else []
        self.q = leave.quote(viewer, self.t["kind"], self.days)
        if self.bad:
            self.q.error = self.bad

    @property
    def picked(self):
        return [{"d": d, "iso": d.isoformat(), "part": p, "label": rules.long(d),
                 "here": (d.year, d.month) == (self.month.year, self.month.month)} for d, p in self.days]

    @property
    def calendar(self):
        cells = month_cells(self.month)
        days = [c for c in cells if c]
        held = leave.held_days(self.viewer, days[0], days[-1])
        picked = dict(self.days)
        names, hol = scope.holiday_names(), scope.holidays()
        out = []
        for d in cells:
            if d is None:
                out.append(None)
                continue
            mine = [leave_mark(x) for x in held.get(d, [])]
            full = any(not m["half"] for m in mine) or len(mine) > 1
            off = rules.is_off(d, hol)
            out.append({"d": d, "iso": d.isoformat(), "n": f"{d.day:02d}", "off": off, "holiday": names.get(d),
                        "today": d == self.today, "label": rules.long(d), "leave": mine,
                        "pickable": not off and not full, "picked": d in picked})
        return {**month_nav(self.month), "cells": out}

    @property
    def summary(self):
        """The live total: '3½ working days · 1½ of 5 annual left after this'."""
        q = self.q
        if not q.days:
            return None
        parts = [leave.days_word(q.total, "working day")]
        what = leave.KINDS.get(q.kind, "").lower()
        for year, left, total in q.after:
            when = "" if year == self.today.year else f" in {year}"
            parts.append(f"{leave.fmt_days(max(left, 0))} of {leave.fmt_days(total)} {what} left after this{when}")
        return " · ".join(parts)


def apply_ctx(request, form):
    return {"f": form, "parts": LeaveDay.PARTS, "nav": "leave", **side_ctx(request.user)}


def apply(request):
    """GET: an empty form. POST: either the live preview (picking days, moving months, a kind) or sending it."""
    require_leave(request)
    me = request.user
    if leave.reviewer() is None:
        if request.method != "POST":
            return redirect("/leave/")
        v = LeavePage(me)
        return render(request, "leave.html", {"v": v, "nav": "leave", "err": leave.OFF, **side_ctx(me)}, status=400)
    if request.method != "POST":
        return render(request, "leave_apply.html", apply_ctx(request, ApplyForm(me, m=request.GET.get("m"))))
    p = request.POST
    typed = read_typed(p)
    if p.get("preview") or p.get("go") or p.get("drop"):
        f = ApplyForm(me, typed, m=p.get("go") or p.get("m"))
        if is_htmx(request) and p.get("preview"):  # a day or kind: the picked days and total; a month: the calendar too
            return render(request, "partials/leave_preview.html",
                          {**apply_ctx(request, f), "whole": bool(p.get("go") or p.get("drop"))})
        return render(request, "leave_apply.html", apply_ctx(request, f))
    try:
        if pictures.too_big(request, files=leave.MAX_FILES):
            raise ValidationError("Those files are over 25 MB together. Send at most 5 files of up to 5 MB each.")
        req = leave.apply(me, kind=typed["kind"], days=typed["days"], reason=typed["reason"],
                          other_what=typed["other_what"], files=request.FILES.getlist("files"),
                          approvers=typed["approvers"])
    except ValidationError as e:
        f = ApplyForm(me, typed, m=p.get("m"), err=e.messages[0])
        return render(request, "leave_apply.html", apply_ctx(request, f), status=400)
    with_ = leave.with_whom(req)
    messages.success(request, f"Leave request sent to {with_[0].name}" + (f" and {len(with_) - 1} more" if len(with_) > 1 else ""))
    return redirect("/leave/")


# ---------- a request's own page ----------

def detail(request, pk):
    """A request: its days, and for the person, the reviewer and its approvers its reason and files. Whoever it
    waits on decides here, seeing the person's balance and their other leave that week."""
    me = request.user
    req = describe(scope.leave_request(me, pk), me)
    own = req.user_id == me.pk
    read = scope.may_read_leave(me, req)
    ctx = {"r": req, "own": own, "read": read, "files": list(req.files.defer("data")) if read else [],
           "may_withdraw": own and req.status in LeaveRequest.WAITING, "may_cancel": leave.may_cancel(me, req),
           "may_forward": leave.may_forward(me, req), "may_reject": leave.may_reject(me, req),
           "may_approve": leave.may_approve(me, req),
           "back": ("/leave/", "Leave") if own and me.logs_work else ("/leave/team/", "Leave") if me.is_admin
           else ("/", "Home"), "nav": "leave", **side_ctx(me)}
    if ctx["may_forward"]:
        ctx["forward_to"] = list(leave.forward_to(me, req))
    if not own:
        first = req.day_list[0].day if req.day_list else rules.today()
        b = leave.balances(req.user, first.year)
        ctx["balance"] = {"year": first.year, "kinds": [b[k] for k in ALLOWED_KINDS], "other": b["other"]}
        ctx["week"] = [describe(r, me) for r in leave.leave_that_week(req)] if req.day_list else []
    return render(request, "leave_request.html", ctx)


def _change(request, pk, fn, done, after=None):
    """Run a change on a request; a refusal comes back to the request page with its sentence."""
    me = request.user
    req = scope.leave_request(me, pk)
    try:
        said = fn(me, req)
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return redirect(f"/leave/{req.pk}/")
    messages.success(request, said or done)
    if after:
        return redirect(after)
    return redirect("/leave/" if req.user_id == me.pk and me.logs_work else f"/leave/{req.pk}/")


@require_POST
def forward(request, pk):
    def go(me, req):
        leave.forward(me, req, request.POST.getlist("approvers"))
        return f"Sent to {leave.names(leave.with_whom(req))}"
    return _change(request, pk, go, "", after="/leave/team/")


@require_POST
def reject(request, pk):
    def go(me, req):
        leave.reject(me, req, request.POST.get("reason", ""))
        return f"Rejected. {req.user.name} is told."
    return _change(request, pk, go, "", after="/leave/team/")


@require_POST
def approve(request, pk):
    def go(me, req):
        leave.approve(me, req)
        return f"Approved. {req.user.name} is told."
    return _change(request, pk, go, "", after="/leave/team/")


@require_POST
def withdraw(request, pk):
    return _change(request, pk, leave.withdraw, "Request withdrawn")


@require_POST
def cancel(request, pk):
    return _change(request, pk, leave.cancel, "Leave cancelled. The days are back in the balance.")


def file(request, pk):
    """A file sent with a request, through this checked page only, never cached."""
    f = scope.leave_file(request.user, pk)
    resp = HttpResponse(bytes(f.data), content_type=f.content_type)
    resp["Content-Disposition"] = content_disposition_header(False, f.name)
    resp["Cache-Control"] = "no-store, private"
    resp["X-Content-Type-Options"] = "nosniff"
    if f.content_type.startswith("image/"):  # a PDF opens in the browser's own viewer, which a policy can block
        resp["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'"
    return resp
