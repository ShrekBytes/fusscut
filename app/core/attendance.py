"""Attendance: one person's month, day by day, and the admins' Everyone view of a month.

Both are built from the same `Day`s, judged by `rules.day_status` exactly as the Overview judges a day, so a
person's tiles, their Everyone row and the Overview always agree. Rows come only through `scope`.

What the page shows is a `Pick` (person, month, filter). The view keeps the last pick in the session so it
survives moving between pages; a fresh page load starts again at Everyone.
"""
from datetime import date, timedelta
from urllib.parse import urlencode

from django.http import Http404

from . import leave, rules, scope
from .models import Workspace

FILTERS = {"in": "In office", "late": "Late", "leave": "On leave", "absent": "Absent", "all": "All days"}
EMPTY = {"in": "Not in the office yet this month.", "late": "No late days this month.",
         "leave": "No leave this month.", "absent": "No absent days this month.", "all": "No days yet this month."}
EVERYONE = "all"


class Day:
    """One person's day: its office time, time logged, approved leave and status. Only a day with something in it
    opens."""

    def __init__(self, d, att, mins, cal, approved=None):
        self.d, self.mins = d, mins
        self.time_in = att.time_in if att else None
        self.time_out = att.time_out if att else None
        self.worked = self.time_in is not None or self.time_out is not None or mins > 0
        self.status, self.late = rules.day_status(d, self.worked, self.time_in, cal.ws.office_start, cal.ws.grace,
                                                  cal.holidays, leave=approved.part if approved else None,
                                                  absent_at=cal.ws.absent_at)
        # leave the day is judged by: none on a weekend or holiday
        self.leave = approved if approved and self.status not in ("weekend", "holiday") else None
        self.leave_label = leave.day_label(approved) if self.leave else None
        both = self.time_in is not None and self.time_out is not None and self.time_out > self.time_in
        self.office = self.time_out - self.time_in if both else None
        self.holiday = cal.names.get(d)
        self.made_up = cal.made_up.get(d) if self.holiday else None  # 'made up on Sat 09 Jan'
        self.extra = cal.extra.get(d)  # 'Extra working day · ...' on a day off the office works
        self.is_today = d == cal.today
        self.href = None  # set by the month: My day or Team log

    @property
    def kind(self):
        """Row style: a day with something in it, else what the empty day is."""
        return "in" if self.worked else self.status

    @property
    def tag(self):
        return {"holiday": "Holiday", "weekend": "Weekend", "absent": "Absent", "leave": "On leave",
                "notin": "Not in yet"}.get(self.status)

    @property
    def dcls(self):
        return rules.day_cls(self.d)

    @property
    def weekday(self):
        return "Today" if self.is_today else rules.WD[self.d.weekday()]

    @property
    def mon(self):
        return rules.MO[self.d.month - 1]


class Calendar:
    """What judging a day needs, loaded once per page."""

    def __init__(self):
        self.ws = Workspace.get()
        self.holidays = scope.holidays()
        self.names = scope.holiday_names()
        self.extra = scope.extra_labels()
        self.made_up = scope.made_up()
        self.today = rules.today()


def usual(values):
    """The usual time: the middle one of the month's typed times."""
    v = sorted(values)
    return v[len(v) // 2] if v else None


class Record:
    """One person's month: the days from the 1st to today (or to the end of the month, or to the last day a
    deactivated person worked), and the counts the tiles and the Everyone row show."""

    def __init__(self, person, first, last, att, mins, cal, end=None, approved=None):
        self.person = person
        stop = min(last, cal.today, end or last)
        approved = approved or {}
        days = [first + timedelta(days=i) for i in range((stop - first).days + 1)]
        self._count([Day(d, att.get(d), mins.get(d, 0), cal, approved.get(d)) for d in days])

    @classmethod
    def over(cls, person, records):
        """Several of their months as one."""
        r = cls.__new__(cls)
        r.person = person
        r._count([d for rec in records for d in rec.days])
        return r

    def _count(self, days):
        self.days = days
        working = [d for d in self.days if d.status == "in" and not d.leave]  # half days would skew "usual"
        # days office time was expected: working days, less full days of leave
        self.of = sum(1 for d in self.days if d.status not in ("weekend", "holiday")
                      and not (d.leave and d.leave.is_full))
        self.groups = {"in": [d for d in self.days if d.status == "in"], "late": [d for d in self.days if d.late],
                       "leave": [d for d in self.days if d.leave],
                       "absent": [d for d in self.days if d.status == "absent"], "all": self.days}
        self.usual_in = usual([d.time_in for d in working if d.time_in is not None])
        self.usual_out = usual([d.time_out for d in working if d.time_out is not None])
        self.office = sum(d.office or 0 for d in self.days)
        self.logged = sum(d.mins for d in self.days)

    def count(self, k):
        return len(self.groups[k])


def load(viewer, people, first, last, cal):
    """Every person's Record for the month, from two queries."""
    att, ents = {}, {}
    for a in scope.attendance(viewer).filter(user__in=people, day__range=(first, last)):
        att.setdefault(a.user_id, {})[a.day] = a
    for e in scope.entries(viewer).filter(user__in=people, day__range=(first, last)):
        ents.setdefault(e.user_id, {}).setdefault(e.day, []).append(e)
    approved = scope.approved_leave(viewer, people, first, last)
    return [Record(p, first, last, att.get(p.pk, {}),
                   {d: rules.clock_sum(es) for d, es in ents.get(p.pk, {}).items()}, cal,
                   end=scope.last_worked_day(viewer, p), approved=approved.get(p.pk)) for p in people]


def year(viewer, year, person=None):
    """[(person, {month: their Record})] of a year, for admins: everyone, or one person. It has the months there are
    records of, and nobody's start before the first month they did something: they may not have worked here yet."""
    today, begun, cal = rules.today(), scope.first_worked_days(viewer), Calendar()
    start = scope.first_record_day(viewer).replace(day=1)
    out = {}
    for m in range(1, 13):
        first, last = rules.month_bounds(f"{year}-{m:02d}")
        if start <= first <= today:
            people = [person] if person else scope.attendance_people(viewer, first, last)
            for r in load(viewer, [p for p in people if begun.get(p.pk, today) <= last], first, last, cal):
                out.setdefault(r.person, {})[m] = r
    return sorted(out.items(), key=lambda t: t[0].name)


class Pick:
    """Whose month, which month and which filter. `person` is None for Everyone (admins only)."""

    def __init__(self, viewer, p=None, m=None, f=None, strict=True):
        """`strict`: a value the viewer may not ask for is Not Found. Otherwise (a remembered pick that no longer
        holds, say a person who stopped logging work) it falls back to the default."""
        scope.require_attendance(viewer)
        self.viewer = viewer
        self.person = self._person(viewer, p, strict)
        self.ym = self._month(m)
        self.f = f if f in FILTERS else "all"

    @staticmethod
    def _person(viewer, p, strict):
        if p in (None, ""):
            return None if viewer.is_admin else viewer
        if p == EVERYONE:
            if viewer.is_admin:
                return None
        else:
            try:
                return scope.attendance_person(viewer, int(p))
            except (ValueError, Http404):
                pass
        if strict:
            raise Http404
        return None if viewer.is_admin else viewer

    @staticmethod
    def _month(m):
        now = rules.today().strftime("%Y-%m")
        try:
            date.fromisoformat(f"{m}-01")
        except (TypeError, ValueError):
            return now
        return min(m, now)

    def state(self):
        """What the session remembers."""
        return {"p": self.person.pk if self.person else EVERYONE, "m": self.ym, "f": self.f}

    def url(self, **change):
        q = {**self.state(), **change}
        return "/attendance/?" + urlencode(q)


class Page:
    """Everything the Attendance page shows for a pick."""

    def __init__(self, pick):
        self.pick, self.viewer, self.f = pick, pick.viewer, pick.f
        self.admin = self.viewer.is_admin
        self.first, self.last = rules.month_bounds(pick.ym)
        cal = Calendar()
        self.people = list(scope.attendance_people(self.viewer, self.first, self.last)) if self.admin else []
        if pick.person is None:
            self.person, self.record = None, None
            self.everyone = load(self.viewer, self.people, self.first, self.last, cal)
            for r in self.everyone:
                r.url = pick.url(p=r.person.pk)
        else:
            self.person = pick.person
            if self.admin and self.person not in self.people:
                self.people.append(self.person)  # a deactivated person's month after they left: empty
            self.record = load(self.viewer, [self.person], self.first, self.last, cal)[0]
            for d in self.record.days:
                if d.worked:
                    d.href = (f"/team-log/{self.person.pk}/{d.d.isoformat()}/" if self.admin
                              else f"/my-day/{d.d.isoformat()}/")

    @property
    def title(self):
        return f"{rules.ML[self.first.month - 1]} {self.first.year}"

    @property
    def prev_url(self):
        earliest = scope.first_record_day(self.viewer).replace(day=1)
        prev = self.first - timedelta(days=1)
        return self.pick.url(m=prev.strftime("%Y-%m")) if prev >= earliest else None

    @property
    def next_url(self):
        nxt = self.last + timedelta(days=1)
        return self.pick.url(m=nxt.strftime("%Y-%m")) if nxt <= rules.today() else None

    @property
    def picker(self):
        out = [{"person": None, "url": self.pick.url(p=EVERYONE), "sel": self.person is None}]
        return out + [{"person": p, "url": self.pick.url(p=p.pk), "sel": p == self.person} for p in self.people]

    # ---------- one person's month ----------

    @property
    def tiles(self):
        r = self.record
        return [{"key": k, "label": FILTERS[k], "n": r.count(k), "of": r.of if k == "in" else None,
                 "usual": r.usual_in if k == "in" else None, "url": self.pick.url(f=k), "sel": k == self.f,
                 "tone": {"late": "w", "absent": "r"}.get(k, "") if r.count(k) else "",
                 "chips": self.chips(k)} for k in FILTERS]

    def chips(self, k):
        """Late, On leave and Absent tiles name their days, newest first: up to four, then "+n"."""
        if k not in ("late", "leave", "absent"):
            return None
        days = [d.d for d in reversed(self.record.groups[k])]
        return {"days": days[:4], "more": max(len(days) - 4, 0)}

    @property
    def rows(self):
        """The filtered days, newest first."""
        return list(reversed(self.record.groups[self.f]))

    @property
    def heading(self):
        return {"in": "Days in office", "late": "Late days", "leave": "Days on leave", "absent": "Absent days",
                "all": "All days"}[self.f]

    @property
    def empty(self):
        return EMPTY[self.f]
