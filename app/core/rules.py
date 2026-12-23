"""Calendar, time and lock rules. Pure functions so they are easy to test.

The office's own calendar (time zone, weekend days, first day of the week) comes from `office()`: set per
request by core.middleware.OfficeSettings, else read from the Workspace."""
import re
from calendar import monthrange
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from django.utils import timezone


@dataclass(frozen=True)
class Office:
    """How this office keeps time. Weekdays are Python's: Monday=0 ... Sunday=6."""
    tz: ZoneInfo
    weekend: frozenset
    first: int  # the day weeks start on
    extra: frozenset = frozenset()  # extra working days: dates the office works though they would be off


OFFICE = ContextVar("office", default=None)


def office() -> Office:
    o = OFFICE.get()
    if o is None:
        from .models import Workspace
        o = Workspace.get().office()
    return o


WD = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
WS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MO = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
ML = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
      "November", "December"]
LOCKS = {1: "1 working day", 2: "2 working days", 3: "3 working days", 7: "1 week", 31: "1 month", 9999: "Never lock"}


def today():
    return timezone.localdate(timezone=office().tz)


def now_min():
    t = timezone.localtime(timezone=office().tz)
    return t.hour * 60 + t.minute


def local(dt):
    """A stored moment as the office's local time."""
    return timezone.localtime(dt, timezone=office().tz)


def js_wd(d: date) -> int:
    """Sunday=0 like the prototype, used for the weekday colour classes d0..d6."""
    return (d.weekday() + 1) % 7


def day_cls(d: date) -> str:
    """A date tile's colour classes: its weekday's hue, and `dr` (the resting hue) on a weekend."""
    return f"d{js_wd(d)}" + (" dr" if is_weekend(d) else "")


def week_start(d: date) -> date:
    return d - timedelta(days=(d.weekday() - office().first) % 7)


def week_letters():
    """The month calendar's column heads, from the office's first day of the week."""
    return ["MTWTFSS"[(office().first + i) % 7] for i in range(7)]


def is_weekend(d: date) -> bool:
    """One of the office's weekend days, unless it is an extra working day."""
    o = office()
    return d.weekday() in o.weekend and d not in o.extra



def short(d: date) -> str:
    return f"{d.day:02d} {MO[d.month - 1]}"  # days always two digits: 01 Dec


def brief(d: date) -> str:
    return f"{WS[d.weekday()]} {d.day} {MO[d.month - 1]}"  # Sat 19 Dec


def long(d: date) -> str:
    return f"{WD[d.weekday()]}, {d.day:02d} {ML[d.month - 1]}"


# ---------- time of day ----------

H12 = ContextVar("h12", default=True)  # Workspace time format, set per request by core.middleware.TimeFormat


def fmt_t(m: int, h12=None) -> str:
    h, mm = divmod(m, 60)
    if not (H12.get() if h12 is None else h12):
        return f"{h:02d}:{mm:02d}"
    return f"{(h + 11) % 12 + 1}:{mm:02d} {'am' if h < 12 else 'pm'}"


def fmt_d(m: int) -> str:
    h, r = divmod(round(m), 60)
    return (f"{h}h {r}m" if r else f"{h}h") if h else f"{r}m"


_T = re.compile(r"^(\d{1,2})[:.]?(\d{2})?(am|pm|a|p)?$")
RANGE = re.compile(r"^(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a|p)?)\s*(?:-|–|to)\s*(\d{1,2}(?:[:.]\d{2})?\s*(?:am|pm|a|p)?)\s+(.+)$", re.I)


# A time typed without am or pm is guessed from the office day, which runs about 8 am to 8 pm.
MORNING, ARRIVING = 8, 7  # bare hours from here to 11 read as morning; an arrival at "7" is a morning one
LATE, EVENING = 22 * 60, 18 * 60  # an end is guessed at 10 pm or later only after a start in the evening
OFFICE_OPENS = 8 * 60  # nobody leaves before this, so a bare office out is read after it


def whole(v):
    """A whole number from a form or an address, or None. Not '²', which int() refuses, nor one too long to be a pk."""
    v = str(v or "").strip()
    return int(v) if v.isascii() and v.isdigit() and len(v) <= 18 else None


def parse_t(s: str, after=None, arrival=False, leaving=False):
    """'9:30', '930', '2:15 pm', '5p', '14:00' -> minutes after midnight, or None.

    am/pm, an hour of 13 or more and a leading zero ('06:00', as the 24-hour format writes it) mean exactly that.
    A bare 1-12 is guessed: 8-11 are morning, 12-7 afternoon (`arrival`, for office in: 7 is morning too).
    `leaving`, for office out on the 12-hour clock: 1-9 are always pm.
    An end time passes its start as `after` and takes the first of the two readings that comes after it, so
    "8" ends at 8 am after 7 am and at 8 pm after 9 am."""
    s = re.sub(r"\s+", "", str(s or "").lower())
    m = _T.match(s)
    if not s or not m:
        return None
    h, mm = int(m[1]), int(m[2] or 0)
    if mm > 59:
        return None
    if m[3]:
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if m[3][0] == "p" else 0)
    elif 1 <= h <= 12 and not m[1].startswith("0"):
        am = h % 12 * 60 + mm
        pm = am + 12 * 60
        usual = am if (ARRIVING if arrival else MORNING) <= h <= 11 else pm
        if leaving and h <= 9 and H12.get():
            return pm
        if after is None:
            return usual
        return next((c for c in (am, pm) if c > after and (c < LATE or after >= EVENING)), usual)
    return None if h > 23 else h * 60 + mm


# ---------- totals ----------

BREAK_MIN = 5  # minutes between entries before a break shows; shorter is rounding

def clock_sum(entries) -> int:
    """Clock time: overlapping entries (multitasking) count once."""
    total, cs, ce = 0, -1, -1
    for e in sorted(entries, key=lambda e: e.start):
        if e.start > ce:
            if ce > cs:
                total += ce - cs
            cs, ce = e.start, e.end
        else:
            ce = max(ce, e.end)
    if ce > cs:
        total += ce - cs
    return total


def logged(entries) -> int:
    """Time logged on a task: clock time per person and day, so one person's overlapping entries count once."""
    by = {}
    for e in entries:
        by.setdefault((e.user_id, e.day), []).append(e)
    return sum(clock_sum(v) for v in by.values())


def multitask(entries) -> int:
    return sum(e.minutes for e in entries) - clock_sum(entries)


def clusters(entries):
    """Group entries that run at the same time (parallel work)."""
    out, mx = [], -1
    for e in sorted(entries, key=lambda e: e.start):
        if out and e.start < mx:
            out[-1].append(e)
        else:
            out.append([e])
        mx = max(mx, e.end)
    return out


# ---------- lock ----------

def is_off(d: date, holidays: set) -> bool:
    return is_weekend(d) or d in holidays


def step(d: date, n: int, holidays: set) -> date:
    """Previous/next working day, skipping weekends and holidays."""
    while True:
        d += timedelta(days=n)
        if not is_off(d, holidays):
            return d


def past_lock(day: date, lock_days: int, worked_days: set, holidays: set, now: date) -> bool:
    """Entries and office times lock together. 1-3 count only later working days the person worked
    (today counts once something is entered); 1 week and 1 month are calendar days."""
    if lock_days > 3:
        return (now - day).days > lock_days
    n, d = 0, day + timedelta(days=1)
    while d <= now and n <= lock_days:
        if not is_off(d, holidays) and d in worked_days:
            n += 1
        d += timedelta(days=1)
    return n > lock_days


# ---------- attendance ----------

def late_minutes(time_in, office_start: int, grace: int):
    """Minutes late, counted from office start, once past the grace period. None if on time or no time typed."""
    if time_in is None or time_in <= office_start + grace:
        return None
    return time_in - office_start


def day_status(d: date, in_office: bool, time_in, office_start: int, grace: int, holidays: set, *, leave=None,
               absent_at=None, now=None):
    """('weekend'|'holiday'|'leave'|'in'|'notin'|'absent', minutes late or None).

    Nobody is expected on a weekend, a holiday or a full day of approved leave (`leave` is the approved part:
    'full', 'first' or 'second'), even if they came in. On a half day the other half is in office if they came;
    a first-half day has no late check. Today, before `absent_at`, someone with nothing yet is 'notin'.
    `now` is (day, minute), the office's clock unless given."""
    if d in holidays:
        return "holiday", None
    if is_weekend(d):
        return "weekend", None
    if leave == "full":
        return "leave", None
    if in_office:
        return "in", None if leave == "first" else late_minutes(time_in, office_start, grace)
    if leave:
        return "leave", None
    if absent_at is not None:
        day, minute = now or (today(), now_min())
        if d == day and minute < absent_at:
            return "notin", None
    return "absent", None


# ---------- month calendar ----------

def month(ym: str, picked: date, now: date, holidays: set, has: set) -> dict:
    """The month calendar beside every day page: `ym` is 'YYYY-MM', `has` the days that get an entries dot."""
    y, m = map(int, ym.split("-"))
    first = date(y, m, 1)
    last = date(y, m, monthrange(y, m)[1])
    cells = [None] * ((first.weekday() - office().first) % 7)
    for n in range(1, last.day + 1):
        d = date(y, m, n)
        cells.append({"d": d, "n": f"{n:02d}", "we": is_off(d, holidays), "sel": d == picked, "td": d == now,
                      "fut": d > now, "has": d in has, "label": long(d)})
    nxt = (last + timedelta(days=1)).strftime("%Y-%m")
    return {"title": f"{ML[m - 1]} {y}", "cells": cells, "heads": week_letters(),
            "prev": (first - timedelta(days=1)).strftime("%Y-%m"), "next": nxt if nxt <= now.strftime("%Y-%m") else None}


def month_bounds(ym: str):
    y, m = map(int, ym.split("-"))
    return date(y, m, 1), date(y, m, monthrange(y, m)[1])


def fmt_hour(h: int) -> str:
    """Timeline tick: '10 am' or '10:00'."""
    return f"{(h + 11) % 12 + 1} {'am' if h < 12 else 'pm'}" if H12.get() else f"{h:02d}:00"
