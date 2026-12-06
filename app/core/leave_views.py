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

def month_of(v, fallback):
    """'YYYY-MM' from January of this year to December of the next, else `fallback`'s month."""
    now = rules.today()
    try:
        first = date.fromisoformat(f"{v}-01")
    except (TypeError, ValueError):
        first = fallback.replace(day=1)
    return min(max(first, date(now.year, 1, 1)), date(now.year + 1, 12, 1))


def month_cells(first):
    """The month's days in weeks from the office's first day of the week; None pads the first week."""
    last = first.replace(day=monthrange(first.year, first.month)[1])
    pad = (first.weekday() - rules.office().first) % 7
    return [None] * pad + [first + timedelta(days=i) for i in range((last - first).days + 1)]


def month_nav(first):
    now = rules.today()
    prev = (first - timedelta(days=1)).replace(day=1)
    nxt = (first + timedelta(days=32)).replace(day=1)
    return {"title": f"{rules.ML[first.month - 1]} {first.year}", "ym": first.strftime("%Y-%m"),
            "prev": prev.strftime("%Y-%m") if prev.year >= now.year else None,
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
    def __init__(self, viewer, m=None):
        self.viewer = viewer
        self.today = rules.today()
        self.year = self.today.year
        self.open = leave.reviewer() is not None
        b = leave.balances(viewer, self.year)
        self.tiles = [b[k] for k in ALLOWED_KINDS]
        self.other = b["other"]
        self.month = month_of(m, self.today)
        start = date(self.year, 1, 1)
        reqs = (scope.own_leave(viewer).filter(days__day__range=(start, date(start.year, 12, 31))).distinct()
                .select_related("decided_by").prefetch_related("days", "approvers"))
        self.requests = sorted((describe(r, viewer) for r in reqs), key=lambda r: r.day_list[0].day, reverse=True)
        self.holidays = [{"d": d, "name": n, "past": d < self.today}
                         for d, n in sorted(scope.holiday_names().items()) if d.year == self.year]

    @property
    def calendar(self):
        cells = month_cells(self.month)
        days = [c for c in cells if c]
        held = leave.held_days(self.viewer, days[0], days[-1])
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
    v = LeavePage(request.user, request.GET.get("m"))
    if is_htmx(request) and request.GET.get("m"):
        return render(request, "partials/leave_cal.html", {"v": v})
    return render(request, "leave.html", {"v": v, "nav": "leave", **side_ctx(request.user)})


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
    me = request.user
    req = describe(scope.leave_request(me, pk), me)
    own = req.user_id == me.pk
    ctx = {"r": req, "own": own, "files": list(req.files.defer("data")),
           "may_withdraw": own and req.status in LeaveRequest.WAITING, "may_cancel": leave.may_cancel(me, req),
           "back": ("/leave/", "Leave") if own and me.logs_work else ("/overview/", "Overview") if me.is_admin
           else ("/", "Home"), "nav": "leave" if own else None, **side_ctx(me)}
    return render(request, "leave_request.html", ctx)


def _change(request, pk, fn, done):
    me = request.user
    req = scope.leave_request(me, pk)
    try:
        fn(me, req)
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return redirect(f"/leave/{req.pk}/")
    messages.success(request, done)
    return redirect("/leave/" if req.user_id == me.pk and me.logs_work else f"/leave/{req.pk}/")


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
