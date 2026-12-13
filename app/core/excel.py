"""Excel files of what a page shows: Attendance (a month or a year, of everyone or of one person), stationery usage (a
month or a year), a year of leave, a month of the work log, and the tasks on the Tasks page. The numbers come from the
pages' own calculations, so a file and its page always agree.

One look for all: the Classic skin's default green for titles, headers and graphs; a colour in a cell only ever says
late, absent, leave or a day off. Dates, times and numbers are real ones, so they sort and add up. Typed text is always
written as text, never as a formula or a link."""
from datetime import datetime, timedelta
from io import BytesIO

import xlsxwriter
from django.http import HttpResponse
from django.utils.text import slugify
from xlsxwriter.utility import xl_rowcol_to_cell as ref

from . import attendance, incidents, leave, rules, scope, stationery
from .models import ALLOWED_KINDS, Workspace
from .stationery import Period

INK, MUTED, LINE, FAINT = "#24242A", "#666672", "#D9D9DF", "#EAEAEE"
GREEN, WASH, BEFORE = "#0B7743", "#E1F4E6", "#B5BAB7"
LATE, ABSENT = "#D08A00", "#B8323A"  # in graphs
TONES = {"good": (WASH, GREEN), "late": ("#FFF0C9", "#7A4B00"), "absent": ("#FBDADB", "#A8242B"),
         "leave": ("#E6E0F3", "#5F4A8B"), "off": ("#F1F1F4", MUTED)}
LEAVE = {"casual": "CL", "annual": "AL", "sick": "SL", "other": "OL"}
TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ONE_PAGE = 40  # rows that still read well with a graph on one printed page


# ---------- which month or year ----------

def asked(GET, first):
    """The month or year asked for, between the one `first` is in and now; otherwise this month or year."""
    monthly = GET.get("by", "year" if "year" in GET and "month" not in GET else "month") != "year"
    now = Period.of(rules.today(), monthly)
    try:
        p = Period.of(datetime.strptime(GET["month"], "%Y-%m")) if monthly else Period(int(GET["year"]))
    except (KeyError, ValueError):
        return now
    return p if Period.of(first, monthly) <= p <= now else now


def choices(action, first, shown, p=None, who=None):
    """What the Export dialog offers: every month and year since `first`, newest first, starting from the one shown.
    Without script the button exports that one."""
    def since(monthly, pick):
        q, start, out = Period.of(rules.today(), monthly), Period.of(first, monthly), []
        while q >= start:
            out.append((f"{q.year}-{q.month:02d}" if monthly else q.year, str(q), q == pick))
            q = q.step(-1)
        return out
    months = since(True, shown)
    if not shown.month:  # a year is shown: its newest month
        i = next((i for i, (k, _, _) in enumerate(months) if k.startswith(f"{shown.year}-")), 0)
        months[i] = (*months[i][:2], True)
    return {"action": action, "url": action + shown.query + (f"&p={p}" if p else ""), "p": p, "who": who,
            "monthly": bool(shown.month), "months": months, "years": since(False, Period(shown.year))}


def log_choices(action, person, day):
    """The dialog on Team log: the month of the day shown, of that person or of everyone."""
    month = Period.of(day)
    return {"action": action, "url": f"{action}{month.query}&p={person.pk}", "month": f"{day:%Y-%m}", "when": month,
            "people": [(person.pk, person.name), ("all", "Everyone")]}


def year_choices(action, years, shown):
    """The dialog with only years to pick from."""
    return {"action": action, "url": f"{action}?year={shown}", "years": [(y, y, y == shown) for y in years]}


def named(period):
    """The period in a title, and in a file's name. One not over yet says up to when."""
    today = rules.today()
    so_far = f", up to {rules.short(today)}" if period == Period.of(today, bool(period.month)) else ""
    return f"{period}{so_far}", f"{period.year}-{period.month:02d}" if period.month else str(period.year)


def _whose(person):
    """The end of the name of one person's file."""
    return f"-{slugify(person.name) or person.pk}" if person else ""


# ---------- the workbook ----------

def tone(name):
    return dict(zip(("bg_color", "font_color"), TONES[name])) if name else {}


class Book:
    """A workbook in the one look, and the ways to write to it."""

    def __init__(self):
        self.out = BytesIO()
        self.book = xlsxwriter.Workbook(self.out, {"in_memory": True})
        self.formats = {}
        ws = Workspace.get()
        self.office = ws.office_name
        self.numbers = {"n": "0", "days": "General", "share": "0%", "date": "dd mmm yyyy", "dur": "[h]:mm",
                        "time": "h:mm am/pm" if ws.h12 else "hh:mm"}

    def text(self, **k):
        k = {"font_name": "Calibri", "font_size": 11, "font_color": INK, "valign": "vcenter", **k}
        key = tuple(sorted(k.items()))
        if key not in self.formats:
            self.formats[key] = self.book.add_format(k)
        return self.formats[key]

    def cell(self, **k):
        return self.text(**{"border": 1, "border_color": LINE, **k})

    def head(self, **k):
        return self.cell(**{"bold": True, "bg_color": GREEN, "font_color": "#FFFFFF", "text_wrap": True, **k})

    def total(self, **k):
        return self.cell(**{"bold": True, "bg_color": WASH, "top": 2, "top_color": GREEN, **k})

    def sheet(self, name, title, sub=None, *, top=4, side=0, landscape=True):
        """A4, as wide as the page. The rows above `top` and the columns before `side` stay in view."""
        s = self.book.add_worksheet(name)
        s.hide_gridlines(2)
        s.set_paper(9)
        if landscape:
            s.set_landscape()
        s.fit_to_pages(1, 0)
        s.set_margins(.4, .4, .5, .6)
        s.set_footer("&L&8&A&R&8Page &P of &N")
        s.set_row(0, 24)
        s.write_string(0, 0, title, self.text(bold=True, font_size=16, font_color=GREEN))
        s.write_string(1, 0, sub or self.office, self.text(font_color=MUTED))
        s.freeze_panes(top, side)
        s.repeat_rows(top - 1)
        return s

    def put(self, s, r, c, v, kind="text", fmt=None, **k):
        """One value as its kind; nothing at all leaves an empty cell. "long" is text that may take several lines."""
        if kind == "long":
            kind, k = "text", {"text_wrap": True, **k}
        if kind != "text":
            k = {"num_format": self.numbers[kind], "align": "center", **k}
        f = (fmt or self.cell)(**k)
        if v is None or v == "":
            s.write_blank(r, c, None, f)
        elif kind == "text":
            s.write_string(r, c, str(v), f)
        elif kind == "date":
            s.write_datetime(r, c, datetime(v.year, v.month, v.day), f)
        else:
            s.write_number(r, c, v / 1440 if kind in ("time", "dur") else v, f)

    def heads(self, s, r, columns, first=0):
        """(heading, width, kind) of each column; text is headed at its left."""
        for c, (label, width, kind) in enumerate(columns, first):
            s.set_column(c, c, width)
            s.write_string(r, c, label, self.head(align="left" if kind in ("text", "long") else "center"))

    def list(self, name, title, columns, rows, sub=None, **k):
        """A plain sheet of rows with filter arrows."""
        s = self.sheet(name, title, sub, **k)
        self.heads(s, 3, columns)
        r = 3
        for r, row in enumerate(rows, 4):
            for c, (value, (_, _, kind)) in enumerate(zip(row, columns)):
                self.put(s, r, c, value, kind)
        s.autofilter(3, 0, max(r, 4), len(columns) - 1)

    def sum(self, s, r, c, first, v, kind="n", fmt=None, **k):
        """The sum of the rows from `first` to the one above. `v` is its value, for readers that don't calculate."""
        f = (fmt or self.total)(**{"num_format": self.numbers[kind], "align": "center", **k})
        v = v / 1440 if kind == "dur" else v
        if r > first:
            s.write_formula(r, c, f"=SUM({ref(first, c)}:{ref(r - 1, c)})", f, v)
        else:
            s.write_number(r, c, v, f)

    def graph(self, kind, title, **size):
        g = self.book.add_chart(kind)
        g.set_title({"name": title, "name_font": {"size": 12, "bold": True, "color": INK}, "layout": {"x": .01, "y": .02}})
        g.set_legend({"position": "top"})
        g.set_chartarea({"border": {"color": LINE}})
        g.set_size(size)
        return g

    def response(self, name):
        self.book.close()
        resp = HttpResponse(self.out.getvalue(), content_type=TYPE)
        resp["Content-Disposition"] = f'attachment; filename="{name}.xlsx"'
        return resp


# ---------- attendance ----------

DAY = [("Date", 13, "date"), ("Day", 12, "text"), ("Status", 30, "text"), ("In", 11, "time"), ("Out", 11, "time"),
       ("In office", 10, "dur"), ("Late by", 10, "dur"), ("Logged", 10, "dur")]
SUMMARY = [("Person", 24, "text"), ("Designation", 24, "text"), ("Days in office", 11, "n"), ("Expected days", 11, "n"),
           ("Late", 11, "n"), ("On leave", 11, "n"), ("Absent", 11, "n"), ("Usual arrival", 11, "time"),
           ("Usual leaving", 11, "time"), ("Hours in office", 11, "dur"), ("Hours logged", 11, "dur")]
KEY = [("P", "In office", None), ("L", "In office, late", "late"), ("A", "Absent", "absent"),
       ("CL", "Casual leave", "leave"), ("AL", "Annual leave", "leave"), ("SL", "Sick leave", "leave"),
       ("OL", "Other leave", "leave"), ("½CL", "Half a day of leave", "leave"), ("W", "Weekend", "off"),
       ("H", "Holiday", "off"), ("W+", "Came in on a day off", "off")]


def letter(d):
    """A day in the register: its letters and tone. A + is someone who came in when nobody expected them."""
    came = "+" if d.worked else ""
    if d.status in ("weekend", "holiday"):
        return d.status[0].upper() + came, "off"
    if d.leave:
        kind = LEAVE[d.leave.request.kind]
        return kind + came if d.leave.is_full else "½" + kind, "leave"
    if d.status == "in":
        return ("L", "late") if d.late else ("P", None)
    return ("A", "absent") if d.status == "absent" else ("", None)


def day_values(d):
    said = d.holiday if d.status == "holiday" else d.leave_label or d.tag
    said = said or d.tag or ("Late" if d.late else "In office")
    return (d.d, rules.WD[d.d.weekday()], f"{said} · {d.extra}" if d.extra else said, d.time_in, d.time_out,
            d.office, d.late or None, d.mins or None)


def attendance_file(viewer, period, person=None):
    """A month or a year of everyone, or of one person. For admins."""
    scope.require_admin(viewer)
    b, (when, stamp) = Book(), named(period)
    name = f"attendance-{stamp}{_whose(person)}"
    if period.month:
        v = attendance.Page(attendance.Pick(viewer, person.pk if person else attendance.EVERYONE, stamp))
        if person:
            _person(b, v.record, when)
        else:
            _summary(b, v.everyone, when)
            _register(b, v, when)
            _daily(b, v.everyone, when)
    else:
        people = attendance.year(viewer, period.year, person)
        if person:
            _person_year(b, person, dict(people).get(person, {}), when)
        else:
            _summary(b, [attendance.Record.over(p, months.values()) for p, months in people], when)
            _months(b, people, when)
    return b.response(name)


def _summary(b, records, when):
    s = b.sheet("Summary", f"Attendance summary, {when}", top=7, side=1)
    first, end = 7, 7 + len(records)
    s.set_row(6, 32)
    b.heads(s, 6, SUMMARY)
    rows = [(r.person.name, r.person.designation, r.count("in"), r.of, r.count("late"), r.count("leave"),
             r.count("absent"), r.usual_in, r.usual_out, r.office, r.logged) for r in records]
    for i, row in enumerate(rows, first):
        for c, (value, (_, _, kind)) in enumerate(zip(row, SUMMARY)):
            b.put(s, i, c, value, kind, bold=c == 0)
    totals = {c: sum(row[c] for row in rows) for c in (2, 3, 4, 5, 6, 9, 10)}
    b.put(s, end, 0, "Total", fmt=b.total)
    for c in range(1, len(SUMMARY)):
        if c in totals:
            b.sum(s, end, c, first, totals[c], SUMMARY[c][2])
        else:
            b.put(s, end, c, None, fmt=b.total)

    share = totals[2] / totals[3] if totals[3] else 0
    figures = [(0, 0, "Days in office", f"=IF({ref(end, 3)}=0,0,{ref(end, 2)}/{ref(end, 3)})", share, "share", "good"),
               (1, 1, "Late days", f"={ref(end, 4)}", totals[4], "n", "late"),
               (2, 3, "Days on leave", f"={ref(end, 5)}", totals[5], "n", "leave"),
               (4, 5, "Days absent", f"={ref(end, 6)}", totals[6], "n", "absent")]
    s.set_row(3, 18)
    s.set_row(4, 28)
    for c, to, label, formula, value, kind, t in figures:
        small = b.text(indent=1, **tone(t))
        big = b.text(indent=1, bold=True, font_size=18, align="left", num_format=b.numbers[kind], **tone(t))
        if to > c:
            s.merge_range(3, c, 3, to, "", small)
            s.merge_range(4, c, 4, to, "", big)
        s.write_string(3, c, label, small)
        s.write_formula(4, c, formula, big, value)

    if totals[4] or totals[6]:
        g = b.graph({"type": "bar", "subtype": "stacked"}, "Late and absent days, by person",
                    width=860, height=110 + 24 * len(records))
        for c, colour in ((4, LATE), (6, ABSENT)):
            g.add_series({"name": ["Summary", 6, c], "categories": ["Summary", first, 0, end - 1, 0],
                          "values": ["Summary", first, c, end - 1, c], "fill": {"color": colour},
                          "border": {"color": "#FFFFFF", "width": 1.5}, "gap": 60})
        g.set_y_axis({"reverse": True, "num_font": {"color": INK, "size": 10}, "line": {"color": LINE},
                      "major_tick_mark": "none"})
        most = max(row[4] + row[6] for row in rows)
        g.set_x_axis({"major_gridlines": {"visible": True, "line": {"color": FAINT}}, "num_font": {"color": MUTED},
                      "line": {"none": True}, "min": 0, **({"major_unit": 1} if most <= 12 else {}), "num_format": "0",
                      "label_position": "high"})
        s.insert_chart(end + 2, 0, g)
    s.set_portrait()
    if len(records) <= ONE_PAGE:
        s.fit_to_pages(1, 1)


def _register(b, v, when):
    s = b.sheet("Register", f"Attendance, {when}", top=5, side=1)
    s.repeat_rows(3, 4)
    days = [v.first + timedelta(days=i) for i in range(v.last.day)]
    holidays, n = scope.holidays(), len(days)
    off = {d for d in days if rules.is_off(d, holidays)}
    s.set_column(0, 0, 24)
    s.set_column(1, n, 4.6)
    s.set_column(n + 1, n + 5, 8.5)
    s.merge_range(3, 0, 4, 0, "Person", b.head())
    for c, d in enumerate(days, 1):
        f = b.head(align="center", **({"bg_color": "#E2E2E8", "font_color": MUTED} if d in off else {}))
        s.write_number(3, c, d.day, f)
        s.write_string(4, c, rules.WD[d.weekday()][:2], f)
    for c, label in enumerate(("In office", "Late", "On leave", "Absent", "Expected days"), n + 1):
        s.merge_range(3, c, 4, c, label, b.head(align="center"))

    count = {"in": dict.fromkeys(days, 0), "absent": dict.fromkeys(days, 0)}
    judged = set()
    for r, rec in enumerate(v.everyone, 5):
        s.set_row(r, 20)
        b.put(s, r, 0, rec.person.name, bold=True)
        by = {d.d: d for d in rec.days}
        for c, d in enumerate(days, 1):
            said, t = letter(by[d]) if d in by else ("", None)
            b.put(s, r, c, said, align="center", font_size=10, bold=t not in (None, "off"), **tone(t))
            if d in by:
                judged.add(d)
                if by[d].status in count:
                    count[by[d].status][d] += 1
        for c, value in enumerate((*(rec.count(k) for k in ("in", "late", "leave", "absent")), rec.of), n + 1):
            b.put(s, r, c, value, "n")

    r = 5 + len(v.everyone)
    for i, (label, k) in enumerate((("In office", "in"), ("Absent", "absent"))):
        fmt = b.cell if i else b.total
        b.put(s, r + i, 0, label, fmt=fmt, bold=True, bg_color=WASH)
        for c, d in enumerate(days, 1):
            value = count[k][d] if d in judged - off else None
            b.put(s, r + i, c, value, "n", fmt=fmt, font_size=10, bg_color=WASH, bold=not i or bool(value),
                  font_color=TONES["absent"][1] if i and value else INK)
    s.write_string(r + 3, 0, "What the letters mean", b.text(bold=True))
    for i, (said, means, t) in enumerate(KEY):
        row, c = r + 4 + i // 4, 1 + i % 4 * 7
        b.put(s, row, c, said, align="center", font_size=10, bold=True, **tone(t))
        s.write_string(row, c + 1, means, b.text(indent=1))


def _day_row(b, s, r, d, first=0, whole=False):
    """`whole` greys the full row of a day off."""
    t = letter(d)[1]
    for c, (value, (_, _, kind)) in enumerate(zip(day_values(d), DAY)):
        b.put(s, r, first + c, value, kind, **(tone(t) if c == 2 or (whole and t == "off") else {}))


def _daily(b, records, when):
    s = b.sheet("Daily detail", f"Daily attendance, {when}")
    b.heads(s, 3, [("Person", 24, "text"), *DAY])
    r = 4
    for rec in records:
        for d in rec.days:
            if d.worked or d.status not in ("weekend", "holiday"):
                b.put(s, r, 0, rec.person.name)
                _day_row(b, s, r, d, first=1)
                r += 1
    s.autofilter(3, 0, max(r - 1, 4), len(DAY))


def _person(b, rec, when):
    p = rec.person
    s = b.sheet("Attendance", p.name, " · ".join(x for x in (p.designation, f"Attendance, {when}", b.office) if x),
                top=7, landscape=False)
    s.fit_to_pages(1, 1)
    s.set_row(3, 32)
    s.set_row(4, 24)
    s.write_string(4, 0, "Month total", b.text(bold=True))
    for c, (label, value, t) in enumerate((("In office", rec.count("in"), None), ("Expected days", rec.of, None),
                                           ("Late", rec.count("late"), "late"), ("On leave", rec.count("leave"), "leave"),
                                           ("Absent", rec.count("absent"), "absent")), 3):
        s.write_string(3, c, label, b.head(align="center"))
        b.put(s, 4, c, value, "n", bold=True, font_size=14, **tone(t if value else None))
    b.heads(s, 6, DAY)
    for r, d in enumerate(rec.days, 7):
        _day_row(b, s, r, d, whole=True)
    r = 7 + len(rec.days)
    b.put(s, r, 0, "Total", fmt=b.total)
    for c in range(1, len(DAY)):
        if c in (5, 7):
            b.sum(s, r, c, 7, rec.office if c == 5 else rec.logged, "dur")
        else:
            b.put(s, r, c, None, fmt=b.total)
    for label, c, to in (("Signature", 0, 2), ("Approved by", 4, 7)):
        s.write_string(r + 3, c, label, b.text(font_color=MUTED))
        for line in range(c + 1, to + 1):
            s.write_blank(r + 3, line, None, b.text(bottom=1, bottom_color=MUTED))


def _months(b, people, when):
    """A year of everyone: late, leave and absent days of each person in each month, one table under the other."""
    s = b.sheet("By month", f"Attendance by month, {when}", top=3, side=1)
    s.set_column(0, 0, 26)
    s.set_column(1, 13, 7.5)
    r = 3
    for k, label, t in (("late", "Late days", "late"), ("leave", "Days on leave", "leave"), ("absent", "Days absent", "absent")):
        b.put(s, r, 0, label, fmt=b.head)
        for c, m in enumerate((*rules.MO, "Total"), 1):
            b.put(s, r, c, m, fmt=b.head, align="center")
        for r, (p, months) in enumerate(people, r + 1):
            b.put(s, r, 0, p.name, bold=True)
            ns = [months[m].count(k) if m in months else None for m in range(1, 13)]
            for c, n in enumerate(ns, 1):
                b.put(s, r, c, n, "n", **tone(t if n else None))
            s.write_formula(r, 13, f"=SUM({ref(r, 1)}:{ref(r, 12)})", b.cell(bold=True, bg_color=WASH, align="center"),
                            sum(n or 0 for n in ns))
        r += 2


MONTH = [("Month", 16, "text"), ("In office", 11, "n"), ("Expected days", 11, "n"), ("Late", 11, "n"),
         ("On leave", 11, "n"), ("Absent", 11, "n"), ("Hours in office", 11, "dur"), ("Hours logged", 11, "dur")]


def _person_year(b, p, months, when):
    s = b.sheet("Attendance", p.name, " · ".join(x for x in (p.designation, f"Attendance, {when}", b.office) if x),
                landscape=False)
    s.set_row(3, 32)
    b.heads(s, 3, MONTH)
    rows = [(rules.ML[m - 1], r.count("in"), r.of, r.count("late"), r.count("leave"), r.count("absent"), r.office, r.logged)
            for m, r in months.items()]
    for r, row in enumerate(rows, 4):
        for c, (value, (_, _, kind)) in enumerate(zip(row, MONTH)):
            b.put(s, r, c, value, kind, **(tone({3: "late", 4: "leave", 5: "absent"}.get(c) if value else None)))
    end = 4 + len(rows)
    b.put(s, end, 0, "Total", fmt=b.total)
    for c in range(1, len(MONTH)):
        b.sum(s, end, c, 4, sum(row[c] for row in rows), MONTH[c][2])


# ---------- stationery ----------

DETAILS = [("Date", 13, "date"), ("Person", 24, "text"), ("Item", 22, "text"), ("Quantity", 10, "n"),
           ("Recorded by", 22, "text"), ("Note", 30, "text")]


def usage_file(viewer, period):
    """What was used in a month or a year. For those who read stock."""
    scope.require_stock(viewer)
    b, (when, stamp) = Book(), named(period)
    u = stationery.usage(viewer, period)
    _usage(b, u, period, when)
    if not period.month:
        _by_month(b, stationery.by_month(viewer, period.year), [i for i, n in u["total"] if n], when)
    b.list("Details", f"Stationery details, {when}", DETAILS, stationery.details(viewer, period), landscape=False)
    return b.response(f"stationery-usage-{stamp}")


def _item(i):
    return f"{i.name} ({i.unit})" if i.unit and i.unit.lower() not in i.name.lower() else i.name


def _usage(b, u, period, when):
    s = b.sheet("Usage", f"Stationery usage, {when}", side=1)
    s.set_row(3, 34)
    b.heads(s, 3, [("Person", 26, "text"), *((_item(i), 12, "n") for i in u["items"])])
    if not u["items"]:
        s.write_string(4, 0, f"Nothing used in {period}.", b.text(font_color=MUTED))
        return
    rows = [(p.name, ns) for p, ns in u["people"]] + ([("Office use", u["office"])] if u["office"] else [])
    for r, (name, ns) in enumerate(rows, 4):
        b.put(s, r, 0, name, bold=True)
        for c, n in enumerate(ns, 1):
            b.put(s, r, c, n or None, "n")
    end = 4 + len(rows)
    b.put(s, end, 0, "Total", fmt=b.total)
    for c, (_, n) in enumerate(u["total"], 1):
        b.sum(s, end, c, 4, n)
    if not any(u["before"]):
        return
    b.put(s, end + 1, 0, str(period.step(-1)), font_color=MUTED)
    for c, n in enumerate(u["before"], 1):
        b.put(s, end + 1, c, n, "n", font_color=MUTED)
    last = len(u["items"])
    g = b.graph({"type": "column"}, f"Compared with {period.step(-1)}", width=max(560, 190 + 89 * last), height=300)
    for r, colour, name, ink in ((end + 1, BEFORE, str(period.step(-1)), MUTED), (end, GREEN, when, INK)):
        g.add_series({"name": name, "categories": ["Usage", 3, 1, 3, last], "values": ["Usage", r, 1, r, last],
                      "fill": {"color": colour}, "gap": 70, "overlap": -5,
                      "data_labels": {"value": True, "font": {"color": ink, "size": 9}}})
    g.set_y_axis({"visible": False, "major_gridlines": {"visible": False}, "min": 0})
    g.set_x_axis({"num_font": {"color": INK, "size": 10}, "line": {"color": LINE}, "major_tick_mark": "none"})
    s.insert_chart(end + 3, 0, g)
    s.print_area(0, 0, end + 19, max(last, 5) + 1)
    if len(rows) <= ONE_PAGE:
        s.fit_to_pages(1, 1)


def _by_month(b, months, items, when):
    s = b.sheet("By month", f"Stationery usage by month, {when}", side=1)
    b.heads(s, 3, [("Item", 26, "text"), *((m, 7.5, "n") for m in rules.MO), ("Total", 9, "n"), ("Over the year", 24, "n")])
    for r, i in enumerate(items, 4):
        s.set_row(r, 22)
        b.put(s, r, 0, _item(i), bold=True)
        ns = [m[i.pk] for m in months]
        for c, n in enumerate(ns, 1):
            b.put(s, r, c, n or None, "n")
        s.write_formula(r, 13, f"=SUM({ref(r, 1)}:{ref(r, 12)})", b.cell(bold=True, bg_color=WASH, align="center"), sum(ns))
        b.put(s, r, 14, None)
        s.add_sparkline(r, 14, {"range": f"'By month'!{ref(r, 1)}:{ref(r, 12)}", "type": "column", "series_color": GREEN,
                                "min": 0})


# ---------- leave ----------

# what Balances says of each leave type (fields of leave.Balance); other leave has no allowance
BALANCE = {k: ("total", "taken", "waiting", "left") if k in ALLOWED_KINDS else ("taken", "waiting") for k in leave.KINDS}
TAKEN = [("Person", 24, "text"), ("Leave type", 32, "text"), ("From", 13, "date"), ("To", 13, "date"), ("Days", 8, "days"),
         ("Approved by", 24, "text")]


FIRST_AID = [("Item", 28, "text"), ("In stock", 10, "n"), ("Low at", 10, "n"), ("What is due", 13, "text"),
             ("Date", 13, "date"), ("Low", 8, "text"), ("Due", 8, "text"), ("Last done", 13, "date"), ("Done by", 24, "text")]


def first_aid_file(viewer):
    """Safety's First-aid box: each first-aid item, its stock and date, whether it is low or due, and what was last
    done to it. For those who read stock."""
    scope.require_stock(viewer)
    b = Book()
    _first_aid(b)
    return b.response(f"first-aid-box-{rules.today().isoformat()}")


def _first_aid(b):
    rows = []
    for i in scope.first_aid_items().prefetch_related("done__by"):
        last = next(iter(i.done.all()), None)
        rows.append((_item(i), i.stock, i.low_at, i.get_due_kind_display() if i.due else "", i.due,
                     "Yes" if i.low else "", "Yes" if stationery.is_due(i) else "",
                     rules.local(last.created).date() if last else None, last.by.name if last else ""))
    b.list("First-aid box", "First-aid box", FIRST_AID, rows, _as_of(b), landscape=False)


# ---------- incidents ----------

INCIDENTS = [("Number", 10, "text"), ("Happened", 13, "date"), ("Time", 9, "time"), ("Kind", 20, "text"),
             ("Where", 18, "text"), ("People involved", 28, "long"), ("What happened", 48, "long"),
             ("First aid given", 36, "long"), ("Items used", 28, "long"), ("Went to hospital", 10, "text"),
             ("Told an authority", 12, "text"), ("Reported by", 22, "text"), ("Reported on", 13, "date"),
             ("Follow-up", 10, "text"), ("Why", 30, "long"), ("What will be done", 30, "long"), ("Who does it", 22, "text"),
             ("By", 13, "date"), ("Done", 13, "date"), ("Status", 9, "text"), ("Closed by", 22, "text"),
             ("Closed on", 13, "date")]


def incidents_file(viewer, year):
    """A year of incidents with every field, the incidents of each month by kind, and the first-aid box. For the first
    aider and admins."""
    scope.require_incidents(viewer)
    b = Book()
    rows = []
    for i in scope.incidents(viewer).filter(happened__year=year).order_by("happened", "pk").select_related(
            "reported_by", "owner", "closed_by").prefetch_related("people", "items"):
        at = rules.local(i.happened)
        used = "\n".join(f"{stationery.amount(l.quantity, l.unit)} {l.name}" for l in i.items.all() if not l.removed)
        rows.append((i.code, at.date(), at.hour * 60 + at.minute, i.get_kind_display(), i.place,
                     "\n".join([p.name for p in i.people.all()] + [f"{v} (visitor)" for v in i.visitor_names]),
                     i.what, i.first_aid, used, {True: "Yes", False: "No"}.get(i.hospital, ""), i.get_told_display(),
                     i.reported_by.name, rules.local(i.created).date(), "Yes" if i.follow_up else "No", i.why, i.action,
                     i.owner.name if i.owner else "", i.due, i.done, i.get_status_display(),
                     i.closed_by.name if i.closed_by else "", rules.local(i.closed).date() if i.closed else None))
    b.list("Incidents", f"Incidents, {year}", INCIDENTS, rows, _as_of(b))
    counts = incidents.by_month(viewer, year)
    s = b.sheet("By month", f"Incidents by month, {year}", side=1)
    b.heads(s, 3, [("Kind", 24, "text"), *((m, 7.5, "n") for m in rules.MO), ("Total", 9, "n")])
    r = 4
    for r, (kind, label) in enumerate(incidents.KINDS.items(), 4):
        b.put(s, r, 0, label, bold=True)
        for c, n in enumerate(counts[kind], 1):
            b.put(s, r, c, n or None, "n")
        s.write_formula(r, 13, f"=SUM({ref(r, 1)}:{ref(r, 12)})", b.cell(bold=True, bg_color=WASH, align="center"),
                        sum(counts[kind]))
    b.put(s, r + 1, 0, "Total", fmt=b.total)
    for c in range(1, 14):
        b.sum(s, r + 1, c, 4, sum(counts[k][c - 1] for k in counts) if c < 13 else sum(map(sum, counts.values())))
    _first_aid(b)
    return b.response(f"incidents-{year}")


def leave_file(viewer, year):
    """A year of everyone's leave. For admins, who may not all read why someone is away: no reasons and no files."""
    scope.require_admin(viewer)
    b = Book()
    _balances(b, viewer, year)
    _taken(b, viewer, year)
    return b.response(f"leave-{year}")


def _as_of(b):
    """Under the title of a file that says how things stand, not what happened in a month or a year."""
    return f"{b.office} · As of {rules.short(rules.today())} {rules.today().year}"


def _balances(b, viewer, year):
    s = b.sheet("Balances", f"Leave balances, {year}", _as_of(b), top=5, side=1)
    s.repeat_rows(3, 4)
    for c, (label, width) in enumerate((("Person", 24), ("Designation", 24))):
        s.set_column(c, c, width)
        s.merge_range(3, c, 4, c, label, b.head())
    c = 2
    for kind, parts in BALANCE.items():
        s.merge_range(3, c, 3, c + len(parts) - 1, leave.KINDS[kind], b.head(align="center"))
        for part in parts:
            s.set_column(c, c, 10)
            s.write_string(4, c, "Allowance" if part == "total" else part.capitalize(), b.head(align="center"))
            c += 1
    for r, p in enumerate(scope.leave_people(viewer, year), 5):
        b.put(s, r, 0, p.name, bold=True)
        b.put(s, r, 1, p.designation)
        held = leave.balances(p, year)
        for c, (kind, part) in enumerate(((k, part) for k, parts in BALANCE.items() for part in parts), 2):
            b.put(s, r, c, getattr(held[kind], part), "days")


def _taken(b, viewer, year):
    """A request over New Year is in both years, each with its own days, so the days add up to Balances."""
    hol = scope.holidays()
    rows = [(r.user.name, leave.kind_label(r), days[0].day, days[-1].day,
             sum((leave.counted(d.day, d.part, hol) for d in days), leave.ZERO),
             r.decided_by.name if r.decided_by else None) for r, days in leave.granted(viewer, year)]
    b.list("Leave taken", f"Leave taken, {year}", TAKEN, rows, _as_of(b), landscape=False)


# ---------- work log ----------

LOG = [("Date", 13, "date"), ("Day", 12, "text"), ("Person", 24, "text"), ("From", 11, "time"), ("To", 11, "time"),
       ("Logged", 10, "dur"), ("Work", 60, "long"), ("Task", 9, "text"), ("Task title", 36, "long")]


def work_log_file(viewer, month, person=None):
    """A month of entries, everyone's or one person's, without what was said about them. For admins. There is no
    total: entries may overlap, so they add up to more than the time worked."""
    scope.require_admin(viewer)
    b, (when, stamp) = Book(), named(month)
    es = scope.entries(viewer).filter(**month.within("day")).select_related("user", "task")
    if person:
        es = es.filter(user=person)
    rows = [(e.day, rules.WD[e.day.weekday()], e.user.name, e.start, e.end, e.minutes, e.text,
             e.task.code if e.task else None, e.task.title if e.task else None)
            for e in es.order_by("day", "user__name", "user", "start", "end")]
    b.list("Work log", f"Work log, {when}", LOG, rows, f"{person.name if person else 'Everyone'} · {b.office}")
    return b.response(f"work-log-{stamp}{_whose(person)}")


# ---------- tasks ----------

TASKS = [("Task", 9, "text"), ("Title", 56, "long"), ("Assigned to", 24, "text"), ("Status", 13, "text"),
         ("Progress", 11, "share"), ("Logged", 10, "dur"), ("Due", 13, "date"), ("Done on", 13, "date"),
         ("Self-added", 12, "text")]


def tasks_file(viewer, tasks, filters):
    """The Tasks page's tasks in its order, and which filters ([(name, value)]) were on. For admins."""
    scope.require_admin(viewer)
    b = Book()
    rows = [(t.code, t.title, t.assignee.name, t.get_status_display(), t.progress / 100, t.mins or None, t.due, t.done_on,
             "Yes" if t.self_added else None) for t in tasks]
    on = " · ".join(f"{name}: {value}" for name, value in filters)
    b.list("Tasks", "Tasks", TASKS, rows, f"{on} · {_as_of(b)}")
    return b.response(f"tasks-{rules.today().isoformat()}")
