"""Leave requests: asking for leave, the balance it draws on, withdrawing and cancelling. Who may see which request
is decided in `scope`; each function here checks it first, so a view can't forget.

Only working days count: weekends and holidays can't be picked, and a half day counts as 0.5. The balance of a leave
type is its allowance for the calendar year of the day, less what is approved and what is waiting. Other leave has no
limit and never touches a balance. Requests are never edited."""
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import PurePath

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max, Min
from django.http import Http404
from django.utils import timezone

from . import pictures, rules, scope
from .models import (ALLOWED_KINDS, COMMENT_MAX, LEAVE_KINDS, TOO_LONG, Activity, Allowance, LeaveDay, LeaveFile,
                     LeaveRequest, Workspace, lit)

HALF, ONE, ZERO = Decimal("0.5"), Decimal("1"), Decimal("0")
PARTS = dict(LeaveDay.PARTS)
KINDS = dict(LEAVE_KINDS)
OFF = "Leave requests open once a reviewer is chosen."
reviewer = scope.leave_reviewer


def weight(part):
    return ONE if part == LeaveDay.FULL else HALF


def counted(day, part, hol):
    """What a day of leave takes: nothing once it is off (a holiday added on it later), as the calendar is now."""
    return ZERO if rules.is_off(day, hol) else weight(part)


def cost(req):
    """How many working days a request takes, as the calendar is now."""
    hol = scope.holidays()
    return sum((counted(d.day, d.part, hol) for d in req.days.all()), ZERO)


def fmt_days(n):
    """2.5 -> '2½', 0.5 -> '½', 3 -> '3'."""
    n = Decimal(n)
    whole = int(n)
    half = n - whole == HALF
    return (str(whole) if whole or not half else "") + ("½" if half else "")


def days_word(n, what="day"):
    """'1 annual day', '2½ annual days', '½ annual day', '0 annual days'."""
    return f"{fmt_days(n)} {what}{'' if 0 < Decimal(n) <= 1 else 's'}"


def span(days):
    """'14 Dec', '14–16 Dec', '30 Dec – 02 Jan'."""
    a, b = days[0], days[-1]
    if a == b:
        return rules.short(a)
    if (a.year, a.month) == (b.year, b.month):
        return f"{a.day:02d}–{rules.short(b)}"
    return f"{rules.short(a)} – {rules.short(b)}"


def kind_label(req_or_kind, other_what=""):
    """'Annual leave', 'Other leave: Wedding'."""
    k = getattr(req_or_kind, "kind", req_or_kind)
    what = getattr(req_or_kind, "other_what", other_what)
    return f"Other leave: {what}" if k == "other" and what else f"{KINDS[k]} leave"


def day_label(leave_day):
    """A day of leave as Attendance and the Overview name it: 'Casual leave', 'Annual leave, first half'."""
    what = kind_label(leave_day.request)
    return what if leave_day.part == LeaveDay.FULL else f"{what}, {PARTS[leave_day.part].lower()}"


# ---------- balance ----------

@dataclass
class Balance:
    kind: str
    total: Decimal | None  # None for other leave: no limit
    taken: Decimal = ZERO  # approved
    waiting: Decimal = ZERO

    @property
    def label(self):
        return KINDS[self.kind]

    @property
    def left(self):
        return None if self.total is None else self.total - self.taken - self.waiting


def allowance(person, year):
    a = Allowance.objects.filter(user=person, year=year).first()
    return {k: getattr(a, k) for k in ALLOWED_KINDS} if a else Workspace.get().default_allowance


def balances(person, year):
    """Each leave type's allowance, taken (approved) and waiting days in `year`. Other leave counts what was taken."""
    total = allowance(person, year)
    out = {k: Balance(k, total.get(k)) for k in KINDS}
    held = LeaveDay.objects.filter(request__user=person, request__status__in=LeaveRequest.HOLDS, day__year=year)
    hol = scope.holidays()
    for d in held.values("day", "part", "request__kind", "request__status"):
        b = out[d["request__kind"]]
        if d["request__status"] == LeaveRequest.APPROVED:
            b.taken += counted(d["day"], d["part"], hol)
        else:
            b.waiting += counted(d["day"], d["part"], hol)
    return out


# ---------- checking a request ----------

@dataclass
class Quote:
    """What a request would cost and leave, and the first reason it can't be sent (None if it can)."""
    days: list
    kind: str
    total: Decimal = ZERO
    after: list = field(default_factory=list)  # (year, left after this, allowance) for each year it touches
    error: str | None = None

    @property
    def ok(self):
        return bool(self.days) and self.error is None


def parse_days(picked):
    """{'2026-12-14': 'full', ...} as sorted (date, part). Refuses what can't be picked: only working days."""
    out, hol = [], scope.holidays()
    for iso, part in picked.items():
        try:
            d = date.fromisoformat(iso)
        except (TypeError, ValueError):
            raise ValidationError("Pick the days on the calendar.")
        if part not in PARTS:
            raise ValidationError("Pick full day, first half or second half for each day.")
        if rules.is_off(d, hol):
            raise ValidationError(f"{rules.long(d)} isn't a working day.")
        out.append((d, part))
    return sorted(out)


def _clash(a, b):
    """Two parts of one day overlap unless they are its two different halves."""
    return LeaveDay.FULL in (a, b) or a == b


def quote(person, kind, days):
    """Check `days` (as parse_days returns them) as `kind` leave for `person`, without saving anything."""
    q = Quote(days=days, kind=kind if kind in KINDS else "annual")
    q.total = sum((weight(p) for _, p in days), ZERO)
    if kind not in KINDS:
        q.error = "Pick a leave type."
        return q
    if not days:
        q.error = "Pick at least one day on the calendar."
        return q
    mine = {}
    for d, p in LeaveDay.objects.filter(request__user=person, request__status__in=LeaveRequest.HOLDS,
                                        day__in=[d for d, _ in days]).values_list("day", "part"):
        mine.setdefault(d, []).append(p)
    for d, p in days:
        if any(_clash(p, x) for x in mine.get(d, [])):
            q.error = f"You already have leave on {rules.long(d)}."
            return q
    if kind not in ALLOWED_KINDS:
        return q
    this_year = rules.today().year
    for year in sorted({d.year for d, _ in days}):
        want = sum((weight(p) for d, p in days if d.year == year), ZERO)
        b = balances(person, year)[kind]
        q.after.append((year, b.left - want, b.total))
        if want > b.left and q.error is None:
            where = "" if year == this_year else f" in {year}"
            what = KINDS[kind].lower()
            q.error = (f"You have no {what} days left{where}. Ask for it as other leave." if b.left <= 0 else
                       f"You have {days_word(b.left, what + ' day')} left{where}. Ask for the rest as other leave.")
    return q


def held_days(person, first, last):
    """The person's own waiting and approved leave in [first, last], by day."""
    out = {}
    for d in (LeaveDay.objects.filter(request__user=person, request__status__in=LeaveRequest.HOLDS,
                                      day__range=(first, last)).select_related("request")):
        out.setdefault(d.day, []).append(d)
    return out


def around(d):
    """'Farhan Islam is on leave the day before.' for everyone with waiting or approved leave on `d` itself (a
    holiday now worked) or on the working day just before or after it; "" if nobody. Their leave is never stretched
    over a new extra working day on its own."""
    hol = scope.holidays() - {d}
    when = {d: "that day", rules.step(d, -1, hol): "the day before", rules.step(d, 1, hol): "the day after"}
    near = {}
    for ld in (LeaveDay.objects.filter(day__in=when, request__status__in=LeaveRequest.HOLDS, request__user__is_active=True)
               .select_related("request__user").order_by("day")):
        near.setdefault(ld.request.user.name, []).append(when[ld.day])
    said = lambda w: "the days before and after" if w == ["the day before", "the day after"] else " and ".join(w)
    return " ".join(f"{n} is on leave {said(w)}." for n, w in sorted(near.items()))


def approvers_for(person):
    """Who the reviewer may send their own request to: every other active admin."""
    return scope.admins().exclude(pk=person.pk)


# ---------- files ----------

MAX_FILES = 5
FILE_TYPES = "PDF, JPG, PNG or WebP"


def _file_name(f):
    return (PurePath(str(f.name or "file")).name.strip() or "file")[:100]


def _is_pdf(data):
    """A real PDF starts with its header and ends with an end-of-file marker."""
    return data[:1024].lstrip().startswith(b"%PDF-") and b"%%EOF" in data[-1024:]


def read_files(files):
    """Each upload as (name, content type, bytes): PDFs checked to be PDFs, pictures re-encoded with no camera or
    location data. Anything else is refused with a sentence saying why."""
    files = [f for f in files if f]
    if len(files) > MAX_FILES:
        raise ValidationError(f"Send at most {MAX_FILES} files with a request.")
    out = []
    for f in files:
        name = _file_name(f)
        if f.size > pictures.MAX_BYTES:
            raise ValidationError(f"{name} is over 5 MB. Send a smaller copy.")
        data = f.read()
        f.seek(0)
        if _is_pdf(data):
            out.append((name, "application/pdf", data))
            continue
        if data[:5].lstrip().startswith(b"%PDF"):
            raise ValidationError(f"{name} isn't a complete PDF. Save it again and send that copy.")
        data, ctype, ext = pictures.reencode(f, f"{name} isn't a {FILE_TYPES} file.")
        out.append((str(PurePath(name).with_suffix(ext)), ctype, data))
    return out


# ---------- changes ----------

def _log(actor, req, text, notify=()):
    """Every step is in Activity; it is an Update only for `notify` (never the actor)."""
    a = Activity.objects.create(actor=actor, subject=req.user, kind=Activity.LEAVE, text=text[:300], leave=req)
    a.notify.set([p for p in notify if p.pk != actor.pk])


def _text(v, empty, limit=COMMENT_MAX):
    v = (v or "").strip()
    if not v:
        raise ValidationError(empty)
    if len(v) > limit:
        raise ValidationError(TOO_LONG if limit == COMMENT_MAX else f"Keep it under {limit} characters.")
    return v


@transaction.atomic
def apply(actor, *, kind, days, reason, other_what="", files=(), approvers=()):
    """Send a leave request. It waits for the reviewer, or, when the reviewer asks, for the approvers they pick.
    `days` is {'2026-12-14': 'full' | 'first' | 'second'}."""
    scope.require_leave(actor)
    rv = reviewer()
    if rv is None:
        raise ValidationError(OFF)
    if kind not in KINDS:
        raise ValidationError("Pick a leave type.")
    other_what = _text(other_what, "Say what the other leave is for.", 120) if kind == "other" else ""
    reason = _text(reason, "Give a reason.")
    picked = parse_days(days)
    q = quote(actor, kind, picked)
    if q.error:
        raise ValidationError(q.error)
    chosen = []
    if rv == actor:  # nobody decides on their own request
        ids = {str(a) for a in approvers}
        chosen = [a for a in approvers_for(actor) if str(a.pk) in ids]
        if not chosen:
            raise ValidationError("Pick who approves it.")
    kept = read_files(files)
    req = LeaveRequest.objects.create(user=actor, kind=kind, other_what=other_what, reason=reason,
                                      status=LeaveRequest.APPROVAL if chosen else LeaveRequest.REVIEW)
    req.approvers.set(chosen)
    if chosen:
        actor.last_approvers.set(chosen)
    LeaveDay.objects.bulk_create(LeaveDay(request=req, day=d, part=p) for d, p in picked)
    LeaveFile.objects.bulk_create(LeaveFile(request=req, name=n, content_type=c, size=len(b), data=b)
                                  for n, c, b in kept)
    _log(actor, req, f"asked for {days_word(q.total)} of {kind_label(req.kind).lower()}, "
                     f"{span([d for d, _ in picked])}", notify=chosen or [rv])
    return req


def first_day(req):
    return req.days.order_by("day").values_list("day", flat=True).first()


def _days_of(req):
    return list(req.days.order_by("day").values_list("day", flat=True))


@transaction.atomic
def withdraw(actor, req):
    """The person takes back a request still waiting, at any time. Its days are free again."""
    if req.user_id != actor.pk:
        raise Http404
    if LeaveRequest.objects.filter(pk=req.pk, status__in=LeaveRequest.WAITING).update(
            status=LeaveRequest.WITHDRAWN, decided_by=actor, decided=timezone.now()) == 0:
        raise ValidationError("This request isn't waiting any more.")
    req.refresh_from_db()
    _log(actor, req, f"withdrew {{whose}} leave request for {span(_days_of(req))}")


def may_cancel(actor, req):
    """Approved leave: the person until its first day; after that an admin (never on their own leave)."""
    if req.status != LeaveRequest.APPROVED:
        return False
    if req.user_id == actor.pk:
        return first_day(req) > rules.today()
    return actor.is_admin


@transaction.atomic
def cancel(actor, req):
    """Cancelling approved leave returns its days."""
    if req.user_id != actor.pk and not actor.is_admin:
        raise Http404
    if req.status != LeaveRequest.APPROVED:
        raise ValidationError("Only approved leave is cancelled. A waiting request is withdrawn.")
    if not may_cancel(actor, req):
        raise ValidationError("Your leave has started. Ask an admin to cancel it.")
    LeaveRequest.objects.filter(pk=req.pk).update(status=LeaveRequest.CANCELLED, decided_by=actor,
                                                  decided=timezone.now())
    req.refresh_from_db()
    _log(actor, req, f"cancelled {{whose}} {kind_label(req.kind).lower()}, {span(_days_of(req))}", notify=[req.user])


# ---------- review and approval ----------

def approvers_now(req):
    """The approvers a request went to who are still active admins, never the person who asked nor whoever is the
    reviewer now (the reviewer never approves)."""
    rv = reviewer()
    return [a for a in req.approvers.all() if a.is_active and a.is_admin and a.pk != req.user_id and a != rv]


def reviewing(req):
    """Is the request with the reviewer? Waiting for review, or forwarded to approvers of whom none is still an
    active admin: then it is back with the reviewer."""
    return req.status == LeaveRequest.REVIEW or (req.status == LeaveRequest.APPROVAL and not approvers_now(req))


def with_whom(req):
    """Who a waiting request is with: the reviewer (whoever it is now), or the approvers it went to."""
    if req.status not in LeaveRequest.WAITING:
        return []
    if reviewing(req):
        rv = reviewer()
        return [rv] if rv else []
    return approvers_now(req)


def may_forward(actor, req):
    """The reviewer sends a request with them to approvers, their own too (then picking approvers is all they do)."""
    return reviewing(req) and reviewer() == actor


def may_reject(actor, req):
    """Whoever it is with, never on their own request."""
    return req.user_id != actor.pk and req.status in LeaveRequest.WAITING and actor in with_whom(req)


def may_approve(actor, req):
    """Only an approver it was forwarded to. The reviewer never approves."""
    return req.status == LeaveRequest.APPROVAL and actor in approvers_now(req)


def forward_to(actor, req):
    """Who the reviewer may forward a request to: active admins other than themselves and the person who asked."""
    return scope.admins().exclude(pk__in=[actor.pk, req.user_id])


def names(people):
    """'Rina Akter', 'Rina Akter and Walid Hasan', 'A, B and C'."""
    ns = [p.name for p in people]
    return ", ".join(ns[:-1]) + " and " + ns[-1] if len(ns) > 1 else ns[0]


def _current(pk):
    return LeaveRequest.objects.select_related("user", "decided_by").get(pk=pk)


def settled(req, actor):
    """Why a request can't be decided any more, in a sentence."""
    by = "you" if req.decided_by_id == actor.pk else req.decided_by.name if req.decided_by else "someone"
    if req.status == LeaveRequest.WITHDRAWN:
        return f"{'You' if req.user_id == actor.pk else req.user.name} withdrew this request."
    if req.status == LeaveRequest.CANCELLED:
        return f"This leave was already cancelled by {by}."
    return f"This request was already {req.get_status_display().lower()} by {by}."


def _fresh(actor, req, may):
    """The request as it is now, if `actor` may still `may` it. A request that has been settled meanwhile says so;
    one the actor never could decide on is not found."""
    if not actor.is_authenticated or not actor.is_admin:
        raise Http404
    now = _current(req.pk)
    if now.status not in LeaveRequest.WAITING:
        raise ValidationError(settled(now, actor))
    if not may(actor, now):
        raise Http404
    return now


def _move(actor, now, status, **fields):
    """Change a waiting request only if nobody changed it since `now` was read: the first decision wins."""
    if LeaveRequest.objects.filter(pk=now.pk, status=now.status).update(status=status, **fields) == 0:
        raise ValidationError(settled(_current(now.pk), actor))


@transaction.atomic
def forward(actor, req, approvers):
    """The reviewer sends a request to one or more active admins, never the person who asked or themselves."""
    now = _fresh(actor, req, may_forward)
    ids = {str(a) for a in approvers}
    chosen = [a for a in forward_to(actor, now) if str(a.pk) in ids]
    if not chosen:
        raise ValidationError("Pick who approves it.")
    _move(actor, now, LeaveRequest.APPROVAL)
    now.approvers.set(chosen)
    actor.last_approvers.set(chosen)
    _log(actor, now, f"sent {{whose}} leave request for {span(_days_of(now))} to {lit(names(chosen))}", notify=chosen)
    req.refresh_from_db()


@transaction.atomic
def reject(actor, req, reason=""):
    """The reviewer or an approver says no, with an optional reason. That ends it. The reason is read by those who
    read the request's own (`scope.may_read_leave`), so it is never copied into Activity, which every admin reads."""
    now = _fresh(actor, req, may_reject)
    reason = (reason or "").strip()
    if len(reason) > COMMENT_MAX:
        raise ValidationError(TOO_LONG)
    others = [a for a in approvers_now(now) if a != actor] if not reviewing(now) else []
    _move(actor, now, LeaveRequest.REJECTED, decided_by=actor, decided=timezone.now(), reject_reason=reason)
    _log(actor, now, f"rejected {{whose}} leave request for {span(_days_of(now))}", notify=[now.user, *others])
    req.refresh_from_db()


@transaction.atomic
def approve(actor, req):
    """The first approver to approve settles it; the other approvers and the person are told."""
    now = _fresh(actor, req, may_approve)
    others = [a for a in approvers_now(now) if a != actor]
    _move(actor, now, LeaveRequest.APPROVED, decided_by=actor, decided=timezone.now())
    _log(actor, now, f"approved {{whose}} {kind_label(now.kind).lower()}, {span(_days_of(now))}",
         notify=[now.user, *others])
    req.refresh_from_db()


# ---------- what the admins see ----------

def waiting_on(viewer):
    """The requests waiting on `viewer`: for the reviewer every one with them, for an approver those forwarded to
    them. People who have been deactivated are no longer waited on. Oldest first."""
    reqs = (scope.leave_requests(viewer).filter(status__in=LeaveRequest.WAITING, user__is_active=True)
            .select_related("user", "decided_by").prefetch_related("approvers", "days").order_by("created"))
    return [r for r in reqs if viewer in with_whom(r)]


def with_approvers(viewer):
    """For the reviewer only: the requests they follow while others decide, oldest first. Nobody else gets any."""
    if viewer != reviewer():
        return []
    reqs = (scope.leave_requests(viewer).filter(status=LeaveRequest.APPROVAL, user__is_active=True)
            .select_related("user", "decided_by").prefetch_related("approvers", "days").order_by("created"))
    return [r for r in reqs if not reviewing(r)]


def everyones_days(viewer, first, last):
    """Everyone's waiting and approved days of leave in [first, last], by day then name. Someone who has left is
    on leave only up to today."""
    days = (LeaveDay.objects.filter(request__in=scope.leave_requests(viewer), day__range=(first, last),
                                    request__status__in=LeaveRequest.HOLDS)
            .select_related("request__user").order_by("day", "request__user__name"))
    return [d for d in days if d.request.user.is_active or d.day <= rules.today()]


def years(viewer):
    """The years the admins' Leave page has something to say about, newest first: from the first with leave held to
    this one, or to a later one someone already has leave in."""
    held = scope.leave_requests(viewer).filter(status__in=LeaveRequest.HOLDS).aggregate(a=Min("days__day"), z=Max("days__day"))
    ys = [rules.today().year, *(d.year for d in held.values() if d)]
    return list(range(max(ys), min(ys) - 1, -1))


def granted(viewer, year):
    """Each approved request with days in `year`, by date, as (request, those days)."""
    days = (LeaveDay.objects.filter(request__in=scope.leave_requests(viewer), request__status=LeaveRequest.APPROVED, day__year=year)
            .select_related("request__user", "request__decided_by").order_by("day", "request__user__name", "request"))
    out = {}
    for d in days:
        out.setdefault(d.request_id, (d.request, []))[1].append(d)
    return list(out.values())


def also_on_leave(viewer, req, first, last):
    """Who else has granted leave in [first, last], by day, as (person, part). Waiting requests don't count."""
    out = {}
    for d in everyones_days(viewer, first, last):
        if d.request.status == LeaveRequest.APPROVED and d.request.user_id != req.user_id:
            out.setdefault(d.day, []).append((d.request.user, "" if d.part == LeaveDay.FULL else PARTS[d.part].lower()))
    return out
