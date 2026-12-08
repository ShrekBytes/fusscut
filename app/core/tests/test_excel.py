"""Excel files: who may have them, and that they say what their pages say. They are read back with the standard
library, so the tests need no second spreadsheet package."""
import re
import zipfile
from datetime import date, datetime, time
from html import unescape
from io import BytesIO
from unittest import mock
from xml.etree import ElementTree as ET

from django.test import TestCase
from django.utils import timezone

from core import attendance, excel, rules, stationery
from core.models import (Allowance, Attendance, DayNote, Entry, EntryComment, Holiday, ItemRequest, LeaveDay, LeaveRequest,
                         StockChange, Task, TaskComment, User, Workspace)
from core.models import LeaveFile as LeaveAttachment
from core.stationery import Period
from core.tests.office import set_up_office

NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
ATT, USE = "/export/attendance.xlsx", "/export/stationery.xlsx"
LEAVE, LOG, TASKS = "/export/leave.xlsx", "/export/work-log.xlsx", "/export/tasks.xlsx"


def D(n, m=3):
    return date(2026, m, n)


def read(resp):
    """{sheet: its rows, each {column letters: value}} and the raw parts."""
    z = zipfile.ZipFile(BytesIO(resp.content))
    parts = {n: z.read(n).decode() for n in z.namelist() if n.endswith(".xml")}
    strings = ["".join(t.text or "" for t in si.iter(f"{{{NS['m']}}}t"))
               for si in ET.fromstring(parts.get("xl/sharedStrings.xml", "<x/>"))]
    sheets = {}
    for i, s in enumerate(ET.fromstring(parts["xl/workbook.xml"]).find("m:sheets", NS), 1):
        rows = sheets[s.get("name")] = {}
        for c in ET.fromstring(parts[f"xl/worksheets/sheet{i}.xml"]).iter(f"{{{NS['m']}}}c"):
            v = c.find("m:v", NS)
            if v is not None:
                col, row = re.match(r"([A-Z]+)(\d+)", c.get("r")).groups()
                rows.setdefault(int(row), {})[col] = strings[int(v.text)] if c.get("t") == "s" else float(v.text)
    return sheets, parts


def row(sheet, name):
    return next(list(r.values()) for r in sheet.values() if r.get("A") == name)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office(office_name="Sample Office")
        mk = lambda n, name, **k: User.objects.create_user(email=f"{n}@x.example", password="pw123456", name=name, **k)
        cls.md = mk("md", "Kamal Uddin", role=User.ADMIN, logs_work=False)
        cls.keeper = mk("keeper", "Tanvir Ahmed")
        cls.emp = mk("emp", "Farhan Ali", designation="Sales")
        cls.gone = mk("gone", "নাদিয়া রহমান", is_active=False)
        Workspace.objects.filter(pk=1).update(storekeeper=cls.keeper, stationery_approver=cls.md)
        Holiday.objects.create(day=D(26), name="Independence Day")

    def setUp(self):
        for p in (mock.patch.object(rules, "today", return_value=D(31)), mock.patch.object(rules, "now_min", return_value=1080)):
            p.start()
            self.addCleanup(p.stop)
        self.client.force_login(self.md)

    def came(self, who, d, at=540, out=1080):
        Attendance.objects.create(user=who, day=d, time_in=at, time_out=out)

    def leave(self, who, d, part="full", kind="casual"):
        r = LeaveRequest.objects.create(user=who, kind=kind, reason="Private reason", status="approved", decided_by=self.md)
        LeaveDay.objects.create(request=r, day=d, part=part)

    def get(self, url, **q):
        r = self.client.get(url, q)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Content-Type"], excel.TYPE)
        return (r, *read(r))


class Who(Base):
    def test_employees_get_neither_and_the_storekeeper_only_stationery(self):
        for who, codes in ((self.emp, (404, 404)), (self.keeper, (404, 200)), (self.md, (200, 200))):
            self.client.force_login(who)
            with self.subTest(who.name):
                got = [self.client.get(u, q).status_code for u, q in ((ATT, {}), (USE, {}))]
                self.assertEqual(tuple(got), codes)
        self.client.force_login(self.emp)
        for q in ({"p": self.emp.pk}, {"p": self.keeper.pk}, {"p": "all", "by": "year", "year": 2026}):
            self.assertEqual(self.client.get(ATT, q).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(ATT).status_code, 302)

    def test_the_button_is_only_for_them(self):
        self.assertContains(self.client.get("/attendance/"), 'id="export"')
        self.client.force_login(self.emp)
        self.assertNotContains(self.client.get("/attendance/"), "/export/")
        self.client.force_login(self.keeper)
        self.assertNotContains(self.client.get("/attendance/"), "/export/")
        self.assertContains(self.client.get("/stationery/usage/"), USE)

    def test_leave_work_log_and_tasks_are_only_for_admins(self):
        pages = {LEAVE: "/leave/team/", LOG: f"/team-log/{self.emp.pk}/2026-03-31/", TASKS: "/tasks/"}
        for url, page in pages.items():
            self.client.force_login(self.md)
            self.assertEqual(self.client.get(url, {"p": "all"}).status_code, 200)
            self.assertContains(self.client.get(page), url)
            for who in (self.emp, self.keeper):
                self.client.force_login(who)
                with self.subTest(url=url, who=who.name):
                    for q in ({}, {"p": "all"}, {"p": who.pk, "month": "2026-03"}, {"f": who.pk, "s": "all"}, {"year": "2026"}):
                        self.assertEqual(self.client.get(url, q).status_code, 404)
                    for own in ("/my-day/", "/my-tasks/", "/leave/"):
                        self.assertNotContains(self.client.get(own, follow=True), "/export/")
            self.client.logout()
            self.assertEqual(self.client.get(url).status_code, 302)


class AttendanceFile(Base):
    def setUp(self):
        super().setUp()
        self.came(self.emp, D(1))
        self.came(self.emp, D(2), at=600)            # late
        self.leave(self.emp, D(3))
        self.leave(self.emp, D(4), "first", "sick")  # and came in after it
        self.came(self.emp, D(4), at=840)
        self.leave(self.emp, D(5), "full", "annual")  # came in all the same
        self.came(self.emp, D(5))
        self.came(self.emp, D(6))                    # a Friday
        self.came(self.emp, D(26))                   # the holiday
        self.came(self.gone, D(1))
        self.came(self.gone, D(8))

    def test_the_register_says_each_day_and_stops_when_someone_left(self):
        _, sheets, _ = self.get(ATT, month="2026-03")
        self.assertEqual(list(sheets), ["Summary", "Register", "Daily detail"])
        reg = sheets["Register"]
        mine = next(r for r in reg.values() if r.get("A") == "Farhan Ali")
        self.assertEqual([mine[c] for c in "BCDEFGHI"], ["P", "L", "CL", "½SL", "AL+", "W+", "W", "A"])
        self.assertEqual(mine["AA"], "H+")
        left = next(r for r in reg.values() if r.get("A") == self.gone.name)
        self.assertEqual((left["I"], left.get("J")), ("P", None))

    def test_counts_are_the_pages(self):
        _, sheets, _ = self.get(ATT, month="2026-03")
        page = attendance.Page(attendance.Pick(self.md, "all", "2026-03"))
        self.assertEqual(len(page.everyone), 3)
        for r in page.everyone:
            want = [r.count("in"), r.of, r.count("late"), r.count("leave"), r.count("absent")]
            with self.subTest(r.person.name):
                got = next(x for x in sheets["Summary"].values() if x.get("A") == r.person.name)
                self.assertEqual([got[c] for c in "CDEFG"], want)
                self.assertEqual(row(sheets["Register"], r.person.name)[-5:], [want[0], *want[2:], want[1]])
        total = next(x for x in sheets["Summary"].values() if x.get("A") == "Total")
        self.assertEqual(total["G"], sum(r.count("absent") for r in page.everyone))

    def test_one_person_has_every_day_and_no_one_else(self):
        r, sheets, parts = self.get(ATT, month="2026-03", p=self.emp.pk)
        self.assertIn("attendance-2026-03-farhan-ali.xlsx", r["Content-Disposition"])
        self.assertEqual(len([x for x in sheets["Attendance"].values() if x.get("B") in rules.WD]), 31)
        self.assertNotIn("Tanvir", str(parts))
        r, *_ = self.get(ATT, month="2026-03", p=self.gone.pk)  # a name with no latin letters
        self.assertIn(f"attendance-2026-03-{self.gone.pk}.xlsx", r["Content-Disposition"])

    def test_a_month_not_over_says_so_and_leaves_the_rest_empty(self):
        with mock.patch.object(rules, "today", return_value=D(4)):
            _, sheets, _ = self.get(ATT, month="2026-03")
        self.assertEqual(sheets["Register"][1]["A"], "Attendance, March 2026, up to 04 Mar")
        self.assertNotIn("F", next(r for r in sheets["Register"].values() if r.get("A") == "Farhan Ali"))

    def test_a_year_starts_where_each_person_did(self):
        self.came(self.emp, D(12, 1))
        Attendance.objects.create(user=self.keeper, day=D(2), time_in=540)
        r, sheets, _ = self.get(ATT, by="year", year="2026", month="2026-03")
        self.assertIn("attendance-2026.xlsx", r["Content-Disposition"])
        self.assertEqual(list(sheets), ["Summary", "By month"])
        months = [attendance.Page(attendance.Pick(self.md, "all", f"2026-{m:02d}")).everyone for m in (1, 2, 3)]
        of = lambda who, recs: next(r for r in recs if r.person == who)
        got = next(x for x in sheets["Summary"].values() if x.get("A") == "Farhan Ali")
        self.assertEqual(got["G"], sum(of(self.emp, m).count("absent") for m in months))
        new = next(x for x in sheets["Summary"].values() if x.get("A") == "Tanvir Ahmed")
        self.assertEqual(new["G"], of(self.keeper, months[2]).count("absent"))  # not January and February
        _, sheets, _ = self.get(ATT, by="year", year="2026", p=self.keeper.pk)
        self.assertEqual([x["A"] for k, x in sheets["Attendance"].items() if k > 4], ["March", "Total"])

    def test_reasons_are_never_in_it_and_typed_text_stays_text(self):
        User.objects.filter(pk=self.emp.pk).update(name='=HYPERLINK("http://x.example")', designation="http://x.example")
        for q in ({"month": "2026-03"}, {"by": "year", "year": "2026"}, {"month": "2026-03", "p": self.emp.pk}):
            _, sheets, parts = self.get(ATT, **q)
            self.assertNotIn("Private reason", str(parts))
            self.assertIn('=HYPERLINK("http://x.example")', str(sheets))
            for name, xml in parts.items():
                if "worksheets/" in name:
                    self.assertNotIn("HYPERLINK", xml)
                    self.assertNotIn("<hyperlink", xml)


class UsageFile(Base):
    def setUp(self):
        super().setUp()
        mk = lambda name, unit="": stationery.save_item(self.keeper, None, {"name": name, "stock": 50, "requestable": "1", "unit": unit})
        self.pen, self.paper = mk("Pen"), mk("A4 paper", "ream")
        at = lambda d: timezone.make_aware(datetime.combine(d, time(12)), rules.office().tz)
        for who, item, n, d in ((self.emp, self.pen, 3, D(2)), (self.emp, self.paper, 1, D(9)), (self.keeper, self.pen, 4, D(10, 2))):
            r = stationery.ask(who, item.pk, n, "=1+1")
            stationery.approve(self.md, r)
            stationery.hand_over(self.keeper, r)
            ItemRequest.objects.filter(pk=r.pk).update(closed=at(d))
        stationery.change_stock(self.keeper, self.pen, "use", 2, "Reception")
        StockChange.objects.filter(kind="use").update(created=at(D(3)))

    def totals(self, sheets):
        head = sheets["Usage"][4]
        total = next(r for r in sheets["Usage"].values() if r.get("A") == "Total")
        return {head[c]: total[c] for c in head if c != "A"}

    def test_a_month_is_the_pages_table_beside_the_month_before(self):
        r, sheets, parts = self.get(USE, month="2026-03")
        self.assertIn("stationery-usage-2026-03.xlsx", r["Content-Disposition"])
        self.assertEqual(list(sheets), ["Usage", "Details"])
        self.assertEqual(self.totals(sheets), {"Pen": 5, "A4 paper (ream)": 1})
        self.assertEqual(row(sheets["Usage"], "February 2026"), ["February 2026", 4, 0])
        self.assertIn("xl/charts/chart1.xml", parts)
        self.assertEqual([list(x.values())[1:] for k, x in sheets["Details"].items() if k > 4],
                         [["Farhan Ali", "Pen", 3, "Tanvir Ahmed", "=1+1"], ["Office use", "Pen", 2, "Tanvir Ahmed", "Reception"],
                          ["Farhan Ali", "A4 paper", 1, "Tanvir Ahmed", "=1+1"]])
        self.assertNotIn("<f>1+1", str(parts))

    def test_a_year_also_goes_by_month(self):
        _, sheets, _ = self.get(USE, by="year", year="2026", month="2026-03")
        self.assertEqual(list(sheets), ["Usage", "By month", "Details"])
        want = {i.name: n for i, n in stationery.usage(self.md, Period(2026))["total"]}
        self.assertEqual(want, {"Pen": 9, "A4 paper": 1})
        self.assertEqual(row(sheets["By month"], "Pen"), ["Pen", 4, 5, 9])
        self.assertEqual(self.totals(sheets), {"Pen": 9, "A4 paper (ream)": 1})


class LeaveFile(Base):
    def setUp(self):
        super().setUp()
        Allowance.objects.create(user=self.emp, year=2026, casual=10, annual=14, sick=7)
        self.ask(self.emp, "casual", "approved", (D(3), "full"), (D(4), "first"))
        self.ask(self.emp, "casual", "approval", (D(12), "full"))
        self.ask(self.emp, "sick", "rejected", (D(16), "full"), reject_reason="Private refusal")
        self.ask(self.emp, "annual", "cancelled", (D(17), "full"))
        self.ask(self.gone, "other", "approved", (date(2025, 12, 31), "full"), (D(1, 1), "full"), other_what="=1+1")

    def ask(self, who, kind, status, *days, **k):
        r = LeaveRequest.objects.create(user=who, kind=kind, reason="Private reason", status=status, decided_by=self.md, **k)
        LeaveDay.objects.bulk_create(LeaveDay(request=r, day=d, part=p) for d, p in days)
        LeaveAttachment.objects.create(request=r, name="private-scan.pdf", content_type="application/pdf", size=1, data=b"x")

    def test_balances_are_the_leave_pages(self):
        r, sheets, _ = self.get(LEAVE, year="2026")
        self.assertIn("leave-2026.xlsx", r["Content-Disposition"])
        self.assertEqual(list(sheets), ["Balances", "Leave taken"])
        mine = next(x for x in sheets["Balances"].values() if x.get("A") == "Farhan Ali")
        self.assertEqual([mine[c] for c in "CDEF"], [10, 1.5, 1, 7.5])  # casual: allowance, taken, waiting, left
        page = self.client.get("/leave/team/").context["v"].balances
        self.assertEqual({p["person"].name for p in page}, {"Farhan Ali", "Tanvir Ahmed", self.gone.name})
        for p in page:
            want = [n for b in p["kinds"] for n in (b.total, b.taken, b.waiting, b.left)] + [p["other"].taken, p["other"].waiting]
            with self.subTest(p["person"].name):
                got = next(x for x in sheets["Balances"].values() if x.get("A") == p["person"].name)
                self.assertEqual([got[c] for c in "CDEFGHIJKLMNOP"], [float(n) for n in want])

    def test_leave_taken_is_each_approved_request_with_its_days_that_year(self):
        taken = lambda sheets: [[x[c] for c in "ABEF"] for k, x in sheets["Leave taken"].items() if k > 4]
        self.assertEqual(taken(self.get(LEAVE, year="2026")[1]),
                         [[self.gone.name, "Other leave: =1+1", 1, "Kamal Uddin"], ["Farhan Ali", "Casual leave", 1.5, "Kamal Uddin"]])
        self.assertEqual(taken(self.get(LEAVE, year="2025")[1]), [[self.gone.name, "Other leave: =1+1", 1, "Kamal Uddin"]])

    def test_the_years_there_is_leave_in_next_year_too(self):
        options = lambda: re.findall(r'<option value="(\d+)"( selected)?', self.client.get("/leave/team/").content.decode())
        self.assertEqual(options(), [("2026", " selected"), ("2025", "")])
        self.ask(self.emp, "annual", "approved", (D(4, 1).replace(year=2027), "full"))
        self.assertEqual(options(), [("2027", ""), ("2026", " selected"), ("2025", "")])
        for year in ("2019", "2030", "x", "", "²"):
            self.assertIn("leave-2026.xlsx", self.get(LEAVE, year=year)[0]["Content-Disposition"])

    def test_nothing_private_is_in_it_and_typed_text_stays_text(self):
        User.objects.filter(pk=self.emp.pk).update(name='=HYPERLINK("http://x.example")', designation="http://x.example")
        User.objects.filter(pk=self.md.pk).update(name="=1+1")  # who approved it
        for year in (2025, 2026):
            _, _, parts = self.get(LEAVE, year=year)
            self.assertNotIn("rivate", str(parts))
            for name in ("xl/worksheets/sheet1.xml", "xl/worksheets/sheet2.xml"):
                self.assertNotIn("<f>", parts[name])
                self.assertNotIn("<hyperlink", parts[name])


class WorkLogFile(Base):
    def setUp(self):
        super().setUp()
        self.task = Task.objects.create(title="@Catalogue", assignee=self.emp, created_by=self.md, due=D(30))
        log = lambda who, d, start, text, **k: Entry.objects.create(user=who, day=d, start=start, end=start + 90, text=text, **k)
        e = log(self.emp, D(2), 600, "=1+1", task=self.task)
        log(self.emp, D(2), 540, "http://x.example")
        log(self.gone, D(1), 540, "ক্যাটালগ")
        log(self.emp, D(27, 2), 540, "February's")
        log(self.emp, D(3), 540, "Taken back", deleted_at=timezone.now())
        EntryComment.objects.create(entry=e, author=self.md, text="Private comment")
        DayNote.objects.create(user=self.emp, day=D(2), author=self.md, text="Private day note")

    def work(self, **q):
        r, sheets, parts = self.get(LOG, **q)
        self.assertEqual(list(sheets), ["Work log"])
        self.assertNotIn("rivate", str(parts))
        return r, [x for k, x in sheets["Work log"].items() if k > 4], parts

    def test_everyones_month(self):
        r, rows, parts = self.work(month="2026-03", p="all")
        self.assertIn("work-log-2026-03.xlsx", r["Content-Disposition"])
        self.assertEqual([(x["C"], x["G"]) for x in rows],
                         [(self.gone.name, "ক্যাটালগ"), ("Farhan Ali", "http://x.example"), ("Farhan Ali", "=1+1")])
        last = rows[-1]
        self.assertEqual((last["B"], last["H"], last["I"]), ("Monday", self.task.code, "@Catalogue"))
        self.assertEqual([round(last[c] * 1440) for c in "DEF"], [600, 690, 90])
        self.assertIn("<autoFilter", parts["xl/worksheets/sheet1.xml"])
        self.assertNotIn("<f>", parts["xl/worksheets/sheet1.xml"])
        self.assertNotIn("<hyperlink", parts["xl/worksheets/sheet1.xml"])

    def test_one_persons_month(self):
        r, rows, parts = self.work(month="2026-02", p=self.emp.pk)
        self.assertIn("work-log-2026-02-farhan-ali.xlsx", r["Content-Disposition"])
        self.assertEqual([x["G"] for x in rows], ["February's"])
        self.assertEqual([x["G"] for x in self.work(month="2026-03", p=self.gone.pk)[1]], ["ক্যাটালগ"])
        for p in ("999", "x", "²", self.md.pk):  # nobody, and someone with no log
            self.assertEqual(self.client.get(LOG, {"p": p}).status_code, 404)

    def test_the_dialog_offers_the_month_of_the_day_shown(self):
        html = self.client.get(f"/team-log/{self.emp.pk}/2026-02-27/").content.decode()
        self.assertIn('<input type="hidden" name="month" value="2026-02">', html)
        self.assertIn(f'<input type="radio" name="p" value="{self.emp.pk}" checked>', html)
        self.assertIn('<input type="radio" name="p" value="all">', html)
        # a month before the first entry is that month, empty, never another one
        self.assertEqual(self.work(month="2025-06", p="all")[1], [])
        self.assertIn("2025-06", self.work(month="2025-06", p="all")[0]["Content-Disposition"])


class TasksFile(Base):
    def setUp(self):
        super().setUp()
        mk = lambda title, who, status="todo", **k: Task.objects.create(title=title, assignee=who, created_by=self.md, due=D(30),
                                                                        status=status, brief="The brief", **k)
        self.a = mk("=1+1 & pens", self.emp, "doing", progress=40)
        self.b = mk("http://x.example", self.emp, "done", done_on=D(20))
        self.c = mk("Pens again", self.keeper)
        self.d = mk("Old pens", self.gone)
        Entry.objects.create(user=self.emp, day=D(2), start=540, end=630, text="x", task=self.a)
        TaskComment.objects.create(task=self.a, author=self.md, text="Private comment")

    def test_it_holds_exactly_the_filtered_tasks_and_says_the_filters(self):
        for q, want, said in (
                ({}, [self.a, self.d, self.c], "Assigned to: Everyone · Status: Open"),
                ({"s": "all"}, [self.a, self.d, self.c, self.b], "Assigned to: Everyone · Status: All"),
                ({"s": "done"}, [self.b], "Assigned to: Everyone · Status: Done"),
                ({"f": self.emp.pk, "s": "all"}, [self.a, self.b], "Assigned to: Farhan Ali · Status: All"),
                ({"f": self.emp.pk, "s": "open", "q": "1 & PENS"}, [self.a], "Assigned to: Farhan Ali · Status: Open · Search: “1 & PENS”"),
                ({"s": "all", "q": self.b.code}, [self.b], f"Assigned to: Everyone · Status: All · Search: “{self.b.code}”"),
                ({"q": "nothing like it"}, [], "Assigned to: Everyone · Status: Open · Search: “nothing like it”")):
            with self.subTest(q):
                html = self.client.get("/tasks/", q).content.decode()
                url = unescape(re.search(r'href="(/export/tasks\.xlsx[^"]*)"', html)[1])  # the page's own button
                _, sheets, parts = self.get(url)
                rows = [x for k, x in sheets["Tasks"].items() if k > 4]
                self.assertCountEqual([x["A"] for x in rows], [t.code for t in want])
                self.assertEqual([x["A"] for x in rows], [t.code for t in self.client.get("/tasks/", q).context["v"].tasks])
                self.assertTrue(sheets["Tasks"][2]["A"].startswith(said + " · Sample Office"), sheets["Tasks"][2])
                self.assertNotIn("rivate", str(parts))
                self.assertNotIn("<f>", parts["xl/worksheets/sheet1.xml"])
                self.assertNotIn("<hyperlink", parts["xl/worksheets/sheet1.xml"])

    def test_a_row_is_the_pages(self):
        x = self.get(TASKS)[1]["Tasks"][5]
        self.assertEqual([x[c] for c in "ABCDE"], [self.a.code, "=1+1 & pens", "Farhan Ali", "In progress", .4])
        self.assertEqual(round(x["F"] * 1440), 90)


class Choosing(Base):
    def test_every_month_and_year_since_the_first_newest_first(self):
        x = excel.choices(USE, date(2025, 11, 5), Period(2026, 1))
        self.assertEqual([k for k, _, _ in x["months"]], ["2026-03", "2026-02", "2026-01", "2025-12", "2025-11"])
        self.assertEqual([k for k, _, sel in x["months"] if sel], ["2026-01"])
        self.assertEqual([(k, sel) for k, _, sel in x["years"]], [(2026, True), (2025, False)])
        x = excel.choices(USE, date(2025, 11, 5), Period(2025))
        self.assertEqual(([k for k, _, sel in x["months"] if sel], x["monthly"]), (["2025-12"], False))

    def test_anything_else_is_the_one_now(self):
        first = date(2025, 11, 5)
        for q, want in (({"month": "2025-12"}, Period(2025, 12)), ({"by": "year", "year": "2025", "month": "2026-01"}, Period(2025)),
                        ({"year": "2025"}, Period(2025)), ({}, Period(2026, 3)), ({"month": "2025-10"}, Period(2026, 3)),
                        ({"month": "2027-01"}, Period(2026, 3)), ({"month": "x"}, Period(2026, 3)), ({"by": "year", "year": "x"}, Period(2026))):
            with self.subTest(q):
                self.assertEqual(excel.asked(q, first), want)

    def test_the_dialog_starts_on_what_the_page_shows(self):
        self.came(self.emp, D(2, 2))
        html = self.client.get("/attendance/", {"m": "2026-02", "p": self.emp.pk}, HTTP_HX_REQUEST="true").content.decode()
        self.assertIn('<option value="2026-02" selected>February 2026</option>', html)
        self.assertIn(f'<input type="hidden" name="p" value="{self.emp.pk}">', html)

    def test_nothing_recorded_still_gives_a_file(self):
        User.objects.filter(logs_work=True).update(logs_work=False)
        for url in (ATT, USE, LEAVE, TASKS):
            for q in ({}, {"by": "year", "year": "2026"}):
                with self.subTest(url=url, q=q):
                    self.get(url, **q)
