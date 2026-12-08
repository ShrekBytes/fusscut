"""Approved leave on Attendance and the Overview ("On leave"), and today's "Not in yet" before the absent time.

Both rules live in `rules.day_status`, so the Overview and Attendance agree. The fixture month is March 2026 in
the test office (Friday and Saturday weekend); Thursday 26 March is a holiday.
"""
import re
from datetime import date, timedelta
from unittest import mock

from django.test import TestCase

from core import leave, rules, scope
from core.models import Attendance, Entry, Holiday, LeaveDay, LeaveRequest, User, Workspace
from core.tests.office import set_up_office

NINE, GRACE = 9 * 60, 15
ELEVEN = 11 * 60
PW = "pw123456"
HX = {"HTTP_HX_REQUEST": "true"}


def D(n):
    return date(2026, 3, n)


class Rule(TestCase):
    """rules.day_status: what a day is, given its office time, entries, approved leave and the moment it's judged."""

    @classmethod
    def setUpTestData(cls):
        set_up_office()

    def status(self, d, in_office=False, time_in=None, leave=None, now=(D(31), 18 * 60)):
        return rules.day_status(d, in_office, time_in, NINE, GRACE, {D(26)}, leave=leave, absent_at=ELEVEN, now=now)

    def test_a_full_day_of_leave_is_on_leave_never_absent_or_late(self):
        self.assertEqual(self.status(D(2), leave="full"), ("leave", None))
        self.assertEqual(self.status(D(2), True, 11 * 60, leave="full"), ("leave", None))  # came in anyway

    def test_weekends_and_holidays_stay_what_they_are(self):
        self.assertEqual(self.status(D(6), leave="full"), ("weekend", None))
        self.assertEqual(self.status(D(26), leave="full"), ("holiday", None))

    def test_a_half_day_is_on_leave_and_the_other_half_is_in_office(self):
        self.assertEqual(self.status(D(2), leave="first"), ("leave", None))
        self.assertEqual(self.status(D(2), True, 14 * 60, leave="first"), ("in", None))  # no late check
        self.assertEqual(self.status(D(2), True, 9 * 60 + 40, leave="second"), ("in", 40))  # morning is checked

    def test_today_is_not_in_yet_until_the_absent_time_then_absent(self):
        self.assertEqual(self.status(D(2), now=(D(2), ELEVEN - 1)), ("notin", None))
        self.assertEqual(self.status(D(2), now=(D(2), ELEVEN)), ("absent", None))
        self.assertEqual(self.status(D(2), True, 10 * 60, now=(D(2), 10 * 60)), ("in", 60))

    def test_past_days_are_never_not_in_yet(self):
        self.assertEqual(self.status(D(2), now=(D(3), 8 * 60)), ("absent", None))

    def test_leave_today_is_on_leave_not_not_in_yet(self):
        self.assertEqual(self.status(D(2), leave="full", now=(D(2), 8 * 60)), ("leave", None))


class AbsentTime(TestCase):
    """The super admin sets the absent time in Workspace, with the time picker; default 11:00 am."""

    @classmethod
    def setUpTestData(cls):
        from core.models import User
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN)

    def test_defaults_to_eleven_and_shows_in_the_time_picker(self):
        self.client.force_login(self.boss)
        html = self.client.get("/workspace/office/").content.decode()
        self.assertIn('id="w-absent" data-tp="start" name="absent_at" value="11:00 am"', html)

    def test_the_super_admin_changes_it_in_either_time_format(self):
        from core.models import Workspace
        self.client.force_login(self.boss)
        self.client.post("/workspace/settings/", {"absent_at": "10:30 am"})
        self.assertEqual(Workspace.get().absent_at, 630)
        self.client.post("/workspace/settings/", {"absent_at": "12:15", "h12": "0"})
        self.assertEqual(Workspace.get().absent_at, 735)
        self.assertContains(self.client.get("/workspace/office/"), 'name="absent_at" value="12:15"')
        self.assertEqual(self.client.post("/workspace/settings/", {"absent_at": "later"}).status_code, 400)

    def test_nobody_else_can_change_it(self):
        from core.models import Workspace
        self.client.force_login(self.md)
        self.assertEqual(self.client.post("/workspace/settings/", {"absent_at": "9:00 am"}).status_code, 404)
        self.assertEqual(Workspace.get().absent_at, ELEVEN)


def request(person, kind, status, *days, part="full"):
    r = LeaveRequest.objects.create(user=person, kind=kind, reason="Family", status=status)
    LeaveDay.objects.bulk_create(LeaveDay(request=r, day=d, part=part) for d in days)
    return r


def text(html):
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))


def tiles(html):
    """Tiles or cards as read: {'In office': 3, 'On leave': 5, ...}."""
    return {k: int(n) for k, n in re.findall(r'<span class="rc-tn">([\w ]+)</span><b>(\d+)', html)}


def day_rows(html):
    """Each listed day of the month and what its row says, without tags: {12: 'Today Not in yet – –', ...}."""
    return {int(n): text(rest).strip() for n, rest in
            re.findall(r'<(?:a|div) class="al-row [\w -]+"[^>]*>.*?<b>(\d+)</b><span>\w+</span>(.*?)</(?:a|div)>', html,
                                                 re.S)}


class Pages(TestCase):
    """March 2026, today Thursday 12 March. Farhan:
    Sun 1 in on time; Mon 2 casual leave; Tue 3 casual leave but logged an hour anyway; Wed 4 annual leave for the
    first half, in at 2 pm; Thu 5 sick leave for the second half, in at 9:40; Sun 8 first half off, never came;
    Mon 9 waiting, Tue 10 rejected, Wed 11 cancelled, so absent; Thu 12 (today) nothing yet."""

    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.farhan = User.objects.create_user(email="f@x.example", password=PW, name="Farhan Ali")
        cls.nadia = User.objects.create_user(email="n@x.example", password=PW, name="Nadia Rahman")
        Holiday.objects.create(day=D(26), name="Independence Day")
        A = LeaveRequest.APPROVED
        Attendance.objects.create(user=cls.farhan, day=D(1), time_in=545, time_out=1080)
        cls.casual = request(cls.farhan, "casual", A, D(2), D(3))
        Entry.objects.create(user=cls.farhan, day=D(3), start=600, end=660, text="Answered one email")
        request(cls.farhan, "annual", A, D(4), part="first")
        Attendance.objects.create(user=cls.farhan, day=D(4), time_in=14 * 60, time_out=18 * 60)
        request(cls.farhan, "sick", A, D(5), part="second")
        Attendance.objects.create(user=cls.farhan, day=D(5), time_in=9 * 60 + 40, time_out=13 * 60)
        request(cls.farhan, "annual", A, D(8), part="first")
        request(cls.farhan, "casual", LeaveRequest.REVIEW, D(9))
        request(cls.farhan, "casual", LeaveRequest.REJECTED, D(10))
        request(cls.farhan, "casual", LeaveRequest.CANCELLED, D(11))
        request(cls.nadia, "sick", A, D(12))

    def setUp(self):
        self.at(10 * 60)
        self.client.force_login(self.md)

    def at(self, minute, day=12):
        for name, value in (("today", D(day)), ("now_min", minute)):
            p = mock.patch(f"core.rules.{name}", return_value=value)
            p.start()
            self.addCleanup(p.stop)

    def month(self, who=None, f=None):
        q = {"p": (who or self.farhan).pk, "m": "2026-03", **({"f": f} if f else {})}
        r = self.client.get("/attendance/", q, **HX)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()

    def overview(self, f="all"):
        r = self.client.get(f"/overview/{D(12).isoformat()}/", {"f": f}, **HX)
        self.assertEqual(r.status_code, 200)
        return r.content.decode().split('class="rail')[0]

    # ---------- Attendance ----------

    def test_leave_days_count_as_on_leave_never_absent_or_late(self):
        html = self.month()
        self.assertEqual(tiles(html), {"In office": 3, "Late": 1, "On leave": 5, "Absent": 3, "All days": 12})
        self.assertIn("<small> of 8 days</small>", html)  # the two full days of leave are not expected

    def test_each_leave_day_says_on_leave_with_its_type_and_half(self):
        rows = day_rows(self.month())
        self.assertEqual(rows[2], "Monday Casual leave On leave Casual leave – –")  # beside the day; on phones the pill
        self.assertEqual(rows[8], "Sunday Annual leave, first half On leave Annual leave, first half – –")
        self.assertIn("Casual leave", rows[3])  # worked anyway: the hour is kept, the day is still leave
        self.assertIn("1h", rows[3])
        self.assertNotIn("late", rows[4])  # first half off: no late check
        self.assertIn("40m late", rows[5])  # second half off: the morning is checked
        self.assertIn("Sick leave, second half", rows[5])
        self.assertEqual([rows[n] for n in (9, 10, 11)], ["{} Absent – –".format(rules.WD[D(n).weekday()])
                                                          for n in (9, 10, 11)])

    def test_the_on_leave_tile_lists_the_leave_days(self):
        self.assertEqual(sorted(day_rows(self.month(f="leave"))), [2, 3, 4, 5, 8])

    def test_today_is_not_in_yet_until_the_absent_time_then_absent(self):
        self.assertEqual(day_rows(self.month())[12], "Today Not in yet – –")
        self.assertEqual(tiles(self.month())["Absent"], 3)
        Workspace.objects.filter(pk=1).update(absent_at=9 * 60 + 30)
        self.assertEqual(day_rows(self.month())[12], "Today Absent – –")
        self.assertEqual(tiles(self.month())["Absent"], 4)

    def test_everyone_counts_leave_and_leaves_it_out_of_absent(self):
        r = self.client.get("/attendance/", {"p": "all", "m": "2026-03"}, **HX).content.decode()
        row = text(re.search(r'<button type="button" class="al-row sum".*?Farhan.*?</button>', r, re.S).group(0))
        self.assertIn("Farhan Ali 3 of 8 1 5 3 ", row)  # in office, late, on leave, absent

    def test_an_employee_sees_only_their_own_days(self):
        self.client.force_login(self.farhan)
        html = self.month()
        self.assertEqual(tiles(html)["On leave"], 5)
        self.assertNotIn("Nadia", html)
        self.assertEqual(self.client.get("/attendance/", {"p": self.nadia.pk}, **HX).status_code, 404)
        self.client.force_login(self.nadia)
        self.assertEqual(day_rows(self.month(self.nadia))[12], "Today Sick leave On leave Sick leave – –")
        self.assertEqual(day_rows(self.month(self.nadia))[2], "Monday Absent – –")  # Farhan's leave is his own

    # ---------- Overview ----------

    def test_the_overview_has_five_cards_with_not_in_yet_between_late_and_absent(self):
        cards = re.findall(r'<span class="rc-tn">([\w ]+)</span><b>(\d+)', self.overview())
        self.assertEqual(cards, [("In", "0"), ("Late", "0"), ("Not in yet", "1"), ("Absent", "0"), ("Everyone", "2")])
        self.at(11 * 60)
        self.assertEqual(tiles(self.overview())["Absent"], 1)
        self.assertEqual(tiles(self.overview())["Not in yet"], 0)

    def test_not_in_yet_filters_like_the_other_cards(self):
        html = self.overview("notin")
        self.assertIn(">Not in yet today</h2>", html)
        self.assertIn("Farhan", html)
        self.assertNotIn("Nadia", html)

    def test_leave_shows_on_the_overview_row_never_absent(self):
        html = self.overview()
        nadia = text(re.search(r'<a class="rc-row[^"]*"[^>]*>(?:(?!</a>).)*Nadia.*?</a>', html, re.S).group(0))
        self.assertIn("On leave Sick leave", nadia)
        self.assertNotIn("Nadia", self.overview("absent"))
        self.assertIn("<b>0<small> of 1</small></b>", html)  # nobody expects Nadia in

    def test_past_days_are_never_not_in_yet(self):
        self.at(8 * 60, day=13 + 2)  # Sunday 15 at 8 am: Thursday 12 is past
        r = self.client.get(f"/overview/{D(12).isoformat()}/", {"f": "all"}, **HX).content.decode()
        self.assertEqual(tiles(r), {"In": 0, "Late": 0, "Absent": 1, "Everyone": 2})  # no Not in yet card


class Lock(TestCase):
    """A full day of approved leave never counts toward the 1-3 working day lock, like a holiday."""

    @classmethod
    def setUpTestData(cls):
        set_up_office(lock_days=1)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN)
        cls.emp = User.objects.create_user(email="f@x.example", password=PW, name="Farhan Ali")

    def test_leave_days_dont_count_and_cancelling_puts_them_back(self):
        sun, mon, tue = D(1), D(2), D(3)
        for d in (mon, tue):
            Entry.objects.create(user=self.emp, day=d, start=600, end=660, text="Work")
        with mock.patch("core.rules.today", return_value=D(4)):
            self.assertTrue(scope.past_lock(self.emp, sun))  # Monday and Tuesday worked: two later days
            r = request(self.emp, "casual", LeaveRequest.APPROVED, mon)
            self.assertFalse(scope.past_lock(self.emp, sun))  # Monday was leave: only Tuesday counts
            leave.cancel(self.md, r)
            self.assertTrue(scope.past_lock(self.emp, sun))

    def test_half_days_still_count(self):
        sun, mon, tue = D(1), D(2), D(3)
        for d in (mon, tue):
            Entry.objects.create(user=self.emp, day=d, start=600, end=660, text="Work")
        request(self.emp, "casual", LeaveRequest.APPROVED, mon, part="second")
        with mock.patch("core.rules.today", return_value=D(4)):
            self.assertTrue(scope.past_lock(self.emp, sun))
