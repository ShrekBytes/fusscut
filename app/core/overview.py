"""The admins' Overview: who is in on a day, with each person's arrival, timeline and time logged.

Rows come only through `scope`, so the Overview can never show more than an admin may see.
"""
from . import incidents, leave, rules, scope
from .models import Workspace

FILTERS = {"in": "In", "late": "Late", "notin": "Not in yet", "absent": "Absent", "all": "Everyone"}
STACK = 6  # avatars on a card before "+n"


class Row:
    """One person's day on the roll call."""

    def __init__(self, user, day, att, entries, ws, holidays, approved=None):
        self.user, self.att, self.entries = user, att, entries
        has_time = bool(att and (att.time_in is not None or att.time_out is not None))
        self.worked = has_time or bool(entries)
        self.status, self.late = rules.day_status(day, self.worked, att.time_in if att else None,
                                                  ws.office_start, ws.grace, holidays,
                                                  leave=approved.part if approved else None, absent_at=ws.absent_at)
        self.leave_label = leave.day_label(approved) if approved and self.status in ("in", "leave") else None
        # a full day of leave: nobody expects them in
        self.full_leave = bool(approved) and approved.is_full and self.status == "leave"
        self.mins = rules.clock_sum(entries)
        self.multi = rules.multitask(entries)
        self.time_in = att.time_in if att else None
        self.time_out = att.time_out if att else None
        self.bars = []


class RollCall:
    def _safety(self):
        """'2 open incidents, 1 follow-up overdue', or None when nothing is open."""
        n, late = incidents.summary(self.viewer)
        if not n:
            return None
        return f"{n} open incident{'s' if n != 1 else ''}, {late} follow-up{'s' if late != 1 else ''} overdue"

    def __init__(self, viewer, day, f=None, cal=None):
        scope.require_admin(viewer)
        self.viewer, self.day, self.today = viewer, day, rules.today()
        self.base = "/overview/"
        self.holidays = scope.holidays()
        self.off = (scope.holiday_name(day) or "Holiday") if day in self.holidays else (
            "Weekend" if rules.is_weekend(day) else None)
        self.extra = scope.extra_labels().get(day)
        self.soon = scope.coming_days(self.today) if day == self.today else []
        self.safety = self._safety() if day == self.today else None
        self.f = f if f in self.filters else "in"
        self.cal_month = cal
        ws = Workspace.get()
        people = list(scope.roll_call_people(day))
        by_user = {}
        for e in scope.entries(viewer).filter(day=day, user__in=people).select_related("task"):
            by_user.setdefault(e.user_id, []).append(e)
        att = {a.user_id: a for a in scope.attendance(viewer).filter(day=day, user__in=people)}
        approved = scope.approved_leave(viewer, people, day, day)
        self.everyone = [Row(p, day, att.get(p.pk), by_user.get(p.pk, []), ws, self.holidays,
                             approved.get(p.pk, {}).get(day)) for p in people]
        self._lay_out_timelines()

    # ---------- the five cards ----------

    @property
    def groups(self):
        e = self.everyone
        return {"in": [r for r in e if r.status == "in"], "late": [r for r in e if r.late],
                "notin": [r for r in e if r.status == "notin"], "absent": [r for r in e if r.status == "absent"],
                "all": e}

    @property
    def filters(self):
        """The cards: Not in yet only today, as past days never are."""
        return FILTERS if self.is_today else {k: v for k, v in FILTERS.items() if k != "notin"}

    @property
    def expected(self):
        """Who office time is expected from: everyone but those on a full day of leave."""
        return sum(1 for r in self.everyone if not r.full_leave)

    @property
    def cards(self):
        g = self.groups
        return [{"key": k, "label": self.filters[k], "n": len(g[k]), "of": self.expected if k == "in" else None,
                 "stack": g[k][:STACK], "more": max(0, len(g[k]) - STACK), "sel": k == self.f,
                 "tone": {"late": "w", "absent": "r"}.get(k, "") if g[k] else ""} for k in self.filters]

    @property
    def rows(self):
        return self.everyone if self.off else self.groups[self.f]

    @property
    def heading(self):
        if self.off:
            return "Everyone"
        return self.filters[self.f] + (" today" if self.is_today else "")

    @property
    def empty(self):
        return {"in": "Nobody is in", "late": "Nobody was late", "notin": "Nobody is still to come in",
                "absent": "Nobody is absent",
                "all": "Nobody logs work yet"}[self.f] + (" today." if self.is_today and self.f != "all" else ".")

    # ---------- the shared time axis ----------

    def _lay_out_timelines(self):
        """Every row shares one axis, from an hour before the first time of the day to an hour after the last."""
        marks = []
        for r in self.everyone:
            marks += [m for m in (r.time_in, r.time_out) if m is not None]
            marks += [m for e in r.entries for m in (e.start, e.end)]
        if self.is_today:
            marks.append(rules.now_min())
        s0 = (min(marks) - 15) // 60 * 60 if marks else 9 * 60
        s1 = -(-(max(marks) + 15) // 60) * 60 if marks else 18 * 60
        s0, s1 = max(0, s0), min(24 * 60, max(s1, s0 + 8 * 60))
        span = s1 - s0
        x = lambda m: max(0.0, min(100.0, (m - s0) / span * 100))
        every = 3 if span > 10 * 60 else 2
        self.ticks = [{"x": round(x(h * 60), 2), "label": rules.fmt_hour(h)}
                      for h in range(24) if s0 < h * 60 < s1 and h % every == 0]
        for r in self.everyone:
            for c in rules.clusters(r.entries):
                for i, e in enumerate(c):
                    r.bars.append({"e": e, "x": round(x(e.start), 2), "w": round(x(e.end) - x(e.start), 2),
                                   "lane": (i % 2 + 1) if len(c) > 1 else 0})

    # ---------- the day picker ----------

    @property
    def is_today(self):
        return self.day == self.today

    @property
    def dcls(self):
        return rules.day_cls(self.day)

    @property
    def title(self):
        return "Today" if self.is_today else rules.WD[self.day.weekday()]

    @property
    def subtitle(self):
        day = rules.WD[self.day.weekday()] if self.is_today else ""  # the tile has the date
        return " · ".join(x for x in (day, self.extra) if x)

    @property
    def month_short(self):
        return rules.MO[self.day.month - 1]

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
        has = scope.days_with_entries(self.viewer, first, last)
        return rules.month(self.cal_month, self.day, self.today, self.holidays, has)


OPEN_TASKS = 6  # rows in the Overview's Open tasks before "All tasks"
TASK_TABS = {"open": "Open tasks", "overdue": "Overdue", "blocked": "Blocked"}


def open_tasks(viewer, tab="open"):
    """The Overview's Open tasks, the soonest due first, as three tabs: all open, overdue, blocked; each with its count."""
    scope.require_admin(viewer)
    tab = tab if tab in TASK_TABS else "open"
    ts = list(scope.tasks(viewer).exclude(status="done").select_related("assignee", "created_by").order_by("due", "-pk"))
    today = rules.today()
    lists = {"open": ts, "overdue": [t for t in ts if t.due < today], "blocked": [t for t in ts if t.status == "blocked"]}
    tabs = [{"k": k, "label": label, "n": len(lists[k]), "sel": k == tab, "warn": k != "open" and bool(lists[k])}
            for k, label in TASK_TABS.items()]
    return {"tab": tab, "tabs": tabs, "tasks": lists[tab][:OPEN_TASKS], "n": len(ts),
            "all": "/tasks/?s=blocked" if tab == "blocked" else "/tasks/"}
