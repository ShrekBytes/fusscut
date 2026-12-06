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
from django.http import Http404
from django.utils import timezone

from . import pictures, rules, scope
from .models import (ALLOWED_KINDS, COMMENT_MAX, LEAVE_KINDS, TOO_LONG, Activity, Allowance, LeaveDay, LeaveFile,
                     LeaveRequest)

HALF, ONE, ZERO = Decimal("0.5"), Decimal("1"), Decimal("0")
PARTS = dict(LeaveDay.PARTS)
KINDS = dict(LEAVE_KINDS)
OFF = "Leave requests open once a reviewer is chosen."
reviewer = scope.leave_reviewer


def weight(part):
    return ONE if part == LeaveDay.FULL else HALF


def cost(req):
    """How many working days a request takes."""
    return sum((weight(d.part) for d in req.days.all()), ZERO)


def fmt_days(n):
    """2.5 -> '2½', 0.5 -> '½', 3 -> '3'."""
    n = Decimal(n)
    whole = int(n)
    half = n - whole == HALF
    return (str(whole) if whole or not half else "") + ("½" if half else "")


def days_word(n, what="day"):
    """'1 annual day', '2½ annual days', '½ annual day'."""
    return f"{fmt_days(n)} {what}{'' if Decimal(n) <= 1 else 's'}"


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
    return {k: getattr(a, k) if a else ZERO for k in ALLOWED_KINDS}


def balances(person, year):
    """Each leave type's allowance, taken (approved) and waiting days in `year`. Other leave counts what was taken."""
    total = allowance(person, year)
    out = {k: Balance(k, total.get(k)) for k in KINDS}
    held = LeaveDay.objects.filter(request__user=person, request__status__in=LeaveRequest.HOLDS, day__year=year)
    for d in held.values("part", "request__kind", "request__status"):
        b = out[d["request__kind"]]
        if d["request__status"] == LeaveRequest.APPROVED:
            b.taken += weight(d["part"])
        else:
            b.waiting += weight(d["part"])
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

def _log(actor, req, text):
    Activity.objects.create(actor=actor, subject=req.user, kind=Activity.LEAVE, text=text[:300], leave=req)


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
    LeaveDay.objects.bulk_create(LeaveDay(request=req, day=d, part=p) for d, p in picked)
    LeaveFile.objects.bulk_create(LeaveFile(request=req, name=n, content_type=c, size=len(b), data=b)
                                  for n, c, b in kept)
    _log(actor, req, f"asked for {days_word(q.total)} of {kind_label(req.kind).lower()}, "
                     f"{span([d for d, _ in picked])}")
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
    _log(actor, req, f"cancelled {{whose}} {kind_label(req.kind).lower()}, {span(_days_of(req))}")


def with_whom(req):
    """Who a waiting request is with: the reviewer, or the approvers it went to who are still active admins (back
    with the reviewer if none is)."""
    if req.status == LeaveRequest.APPROVAL:
        now = [a for a in req.approvers.all() if a.is_active and a.is_admin]
        if now:
            return now
    if req.status in LeaveRequest.WAITING:
        rv = reviewer()
        return [rv] if rv else []
    return []
