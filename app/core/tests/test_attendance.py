"""Attendance: everyone's own month, and the admins' Everyone view. Every check is a request to the real URLs.

The fixture month is March 2026: Sunday 1 to Tuesday 31, weekends on Fri/Sat 6-7, 13-14, 20-21, 27-28,
and Thursday 26 March (Independence Day) set as a holiday. That leaves 22 working days.
"""
import re
from datetime import date

from django.test import TestCase

from core import rules
from core.models import Attendance, Entry, Holiday, User
from core.tests.office import set_up_office

PW = "pw123456"
HX = {"HTTP_HX_REQUEST": "true"}
BOOSTED = {"HTTP_HX_REQUEST": "true", "HTTP_HX_BOOSTED": "true"}  # a link in the app (the nav, a day row)
RESTORE = {"HTTP_HX_REQUEST": "true", "HTTP_HX_HISTORY_RESTORE_REQUEST": "true"}  # the browser's Back
MARCH = "2026-03"


def D(n):
    return date(2026, 3, n)


def tiles(html):
    """The four month tiles as the person reads them: {'In office': 4, 'Late': 2, ...}."""
    return {k: int(n) for k, n in re.findall(r'<span class="rc-tn">([\w ]+)</span><b>(\d+)', html)}


def day_rows(html):
    """The listed days, in order: (day of month, what the row says), e.g. (2, 'in') or (7, 'Weekend')."""
    out = []
    for cls, n, rest in re.findall(r'<(?:a|div) class="al-row ([\w-]+)"[^>]*>.*?<b>(\d+)</b>(.*?)</(?:a|div)>', html, re.S):
        if cls == "in":
            out.append((int(n), "in"))
        else:
            out.append((int(n), re.search(r'class="pill[^"]*"[^>]*>([^<]+)<', rest).group(1)))
    return out


def summary(html):
    """Everyone: {first name: [in office, late, on leave, absent, usual arrival, usual leaving]} as the admin reads
    them."""
    out = {}
    for row in re.findall(r'<button type="button" class="al-row sum".*?</button>', html, re.S):
        name = re.search(r"<b>(\w+)", row).group(1)
        out[name] = [re.sub(r"<[^>]+>", "", c) for c in re.findall(r'<span class="n[ \w]*"[^>]*>(.*?)</span>', row)]
    return out


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.it = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.farhan = User.objects.create_user(email="f@x.example", password=PW, name="Farhan Ali")
        cls.nadia = User.objects.create_user(email="n@x.example", password=PW, name="Nadia Rahman")
        Holiday.objects.create(day=D(26), name="Independence Day")
        # Farhan in March: on time Sun 1; late Mon 2 (9:40, no out); in Tue 3 with only an entry;
        # late Wed 4 (9:16, one minute past the 9:15 grace); came in Fri 6 (weekend) at 11:00, never late.
        Attendance.objects.create(user=cls.farhan, day=D(1), time_in=545, time_out=1080)
        Attendance.objects.create(user=cls.farhan, day=D(2), time_in=580)
        Entry.objects.create(user=cls.farhan, day=D(3), start=600, end=660, text="Customer calls")
        Attendance.objects.create(user=cls.farhan, day=D(4), time_in=556, time_out=1020)
        Attendance.objects.create(user=cls.farhan, day=D(6), time_in=660, time_out=720)

    def setUp(self):
        self.client.force_login(self.md)

    def get(self, headers=HX, **q):
        return self.client.get("/attendance/", q, **headers)

    def html(self, headers=HX, **q):
        r = self.get(headers, **q)
        self.assertEqual(r.status_code, 200)
        return r.content.decode()


class Privacy(Base):
    def test_an_employee_gets_not_found_for_everyone_and_other_peoples_months(self):
        self.client.force_login(self.farhan)
        for q in ({"p": "all"}, {"p": self.nadia.pk}, {"p": self.it.pk, "m": MARCH}):
            with self.subTest(q=q):
                self.assertEqual(self.get(**q).status_code, 404)

    def test_an_employee_gets_not_found_for_other_peoples_days(self):
        self.client.force_login(self.nadia)
        self.assertEqual(self.client.get(f"/team-log/{self.farhan.pk}/{D(2).isoformat()}/").status_code, 404)

    def test_an_employee_sees_only_their_own_month_and_its_days_open_my_day(self):
        self.client.force_login(self.farhan)
        html = self.html(p=self.farhan.pk, m=MARCH)
        self.assertEqual(tiles(html)["In office"], 4)
        self.assertNotIn("Everyone", html)
        self.assertNotIn("Nadia", html)
        self.assertIn(f'href="/my-day/{D(2).isoformat()}/"', html)
        self.assertNotIn("/team-log/", html)

    def test_people_who_neither_log_work_nor_are_admins_have_no_attendance(self):
        u = User.objects.create_user(email="x@x.example", password=PW, name="Rafi Khan", logs_work=False)
        self.client.force_login(u)
        self.assertEqual(self.client.get("/attendance/").status_code, 404)


class PersonsMonth(Base):
    def month(self, f=None):
        return self.html(p=self.farhan.pk, m=MARCH, **({"f": f} if f else {}))

    def test_the_tiles_count_by_the_overviews_rules(self):
        # 22 working days; in on 1-4; late on 2 and 4; the weekend day he came in counts for nothing
        self.assertEqual(tiles(self.month()), {"In office": 4, "Late": 2, "On leave": 0, "Absent": 18, "All days": 31})
        self.assertIn("<small> of 22 days</small>", self.month())  # as the prototype words it

    def test_every_day_of_the_month_has_its_own_row_newest_first(self):
        rows = day_rows(self.month())
        self.assertEqual([n for n, _ in rows], list(range(31, 0, -1)))
        said = dict(rows)
        self.assertEqual([said[n] for n in (1, 2, 3, 4, 5)], ["in", "in", "in", "in", "Absent"])
        self.assertEqual(said[6], "in")  # came in on a Friday: its own day, not Weekend
        self.assertEqual([said[n] for n in (7, 13, 14, 27, 28)], ["Weekend"] * 5)
        self.assertEqual(said[26], "Independence Day")  # a holiday's pill says its name
        self.assertEqual(list(said.values()).count("Absent"), 18)

    def test_holidays_and_weekends_are_never_absent_or_late(self):
        Attendance.objects.create(user=self.farhan, day=D(26), time_in=700)  # came in late on the holiday
        html = self.month()
        self.assertEqual(tiles(html), {"In office": 4, "Late": 2, "On leave": 0, "Absent": 18, "All days": 31})
        self.assertIn("Independence Day", html)

    def test_each_tile_filters_the_day_list(self):
        self.assertEqual(day_rows(self.month("late")), [(4, "in"), (2, "in")])
        self.assertEqual([n for n, _ in day_rows(self.month("in"))], [4, 3, 2, 1])
        absent = day_rows(self.month("absent"))
        self.assertEqual(len(absent), 18)
        self.assertEqual({s for _, s in absent}, {"Absent"})

    def test_a_row_shows_in_out_time_in_office_and_time_logged(self):
        html = self.month("in")
        self.assertIn("9:05 am", html)
        self.assertIn("6:00 pm", html)
        self.assertIn("8h 55m", html)  # 9:05 to 6:00
        self.assertIn("40m late", html)
        self.assertIn("1h", html)  # the hour logged on the 3rd

    def test_only_days_with_something_in_them_open_that_days_team_log(self):
        html = self.month()
        links = re.findall(r'<a class="al-row in" href="([^"]+)"', html)
        self.assertEqual(links, [f"/team-log/{self.farhan.pk}/{D(n).isoformat()}/" for n in (6, 4, 3, 2, 1)])


class Everyone(Base):
    def test_admins_open_on_everyone_one_row_per_person_who_logs_work(self):
        html = self.html(BOOSTED)
        self.assertEqual(sorted(summary(html)), ["Farhan", "Nadia", "Walid"])  # not Kamal: he does not log work
        self.assertIn(">Month summary</h2>", html)
        self.assertIn(">Days in office</span>", html)

    def test_each_row_counts_the_month_as_that_persons_tiles_do(self):
        rows = summary(self.html(p="all", m=MARCH))
        self.assertEqual(rows["Farhan"], ["4 of 22", "2", "0", "18", "9:16 am", "6:00 pm"])
        self.assertEqual(rows["Nadia"], ["0 of 22", "0", "0", "22", "–", "–"])

    def test_a_row_opens_that_persons_month(self):
        html = self.html(p="all", m=MARCH, f="late")
        self.assertIn(f'hx-get="/attendance/?p={self.farhan.pk}&amp;m={MARCH}&amp;f=late"', html)

    def test_deactivated_people_show_in_past_months_they_worked_not_in_months_after(self):
        User.objects.filter(pk=self.farhan.pk).update(is_active=False)
        self.assertIn("Farhan", summary(self.html(p="all", m=MARCH)))
        self.assertNotIn("Farhan", summary(self.html(p="all", m="2026-04")))
        self.assertNotIn("Farhan", summary(self.html(p="all", m=rules.today().strftime("%Y-%m"))))

    def test_deactivated_people_are_not_absent_after_their_last_day(self):
        User.objects.filter(pk=self.farhan.pk).update(is_active=False)  # last worked Friday 6 March
        self.assertEqual(summary(self.html(p="all", m=MARCH))["Farhan"][:4], ["4 of 5", "2", "0", "1"])  # Thu 5 absent
        self.assertEqual([n for n, _ in day_rows(self.html(p=self.farhan.pk, m=MARCH))], [6, 5, 4, 3, 2, 1])


class RememberedPick(Base):
    def pick_farhans_late_days_in_march(self):
        self.html(p=self.farhan.pk, m=MARCH, f="late")

    def test_moving_between_pages_keeps_the_person_month_and_filter(self):
        self.pick_farhans_late_days_in_march()
        self.client.get(f"/team-log/{self.farhan.pk}/{D(2).isoformat()}/")  # opened a day
        for headers in (BOOSTED, RESTORE):  # the nav link, or Back
            with self.subTest(headers=headers):
                html = self.html(headers)
                self.assertIn("March 2026", html)
                self.assertEqual(day_rows(html), [(4, "in"), (2, "in")])
                self.assertIn('aria-pressed="true"><span class="rc-tn">Late', html)

    def test_a_refresh_returns_to_everyone_this_month(self):
        self.pick_farhans_late_days_in_march()
        html = self.html({})  # a plain page load
        self.assertEqual(sorted(summary(html)), ["Farhan", "Nadia", "Walid"])
        self.assertIn(rules.ML[rules.today().month - 1], html)
        self.assertEqual(sorted(summary(self.html(BOOSTED))), ["Farhan", "Nadia", "Walid"])  # and stays there

    def test_the_pick_is_never_in_the_address_or_the_browsers_history_cache(self):
        html = self.html({})
        self.assertNotIn("hx-push-url", html.split('id="att"')[1])
        self.assertIn('"historyCacheSize":0', html)  # so Back asks the server, which reads the session

    def test_a_remembered_person_with_no_history_who_stopped_logging_work_falls_back_to_everyone(self):
        self.html(p=self.nadia.pk, m=MARCH)
        User.objects.filter(pk=self.nadia.pk).update(logs_work=False)
        self.assertNotIn("Nadia", self.html(BOOSTED).split('id="att"')[1])

    def test_a_remembered_person_who_stopped_logging_work_keeps_their_history(self):
        self.pick_farhans_late_days_in_march()
        User.objects.filter(pk=self.farhan.pk).update(logs_work=False)
        self.assertEqual([n for n, _ in day_rows(self.html(BOOSTED))], [4, 2])

    def test_an_employee_keeps_their_month_and_filter_too(self):
        self.client.force_login(self.farhan)
        self.html(m=MARCH, f="absent")
        self.assertEqual(len(day_rows(self.html(RESTORE))), 18)

    def test_months_stop_at_this_month(self):
        nxt = self.html(p="all", m="2999-01")
        self.assertIn(f"{rules.ML[rules.today().month - 1]} {rules.today().year}", nxt)
        self.assertIn('disabled aria-label="Next month"', nxt)


class StoppedLoggingWork(Base):
    """Turning "logs work" off keeps a person's history, as deactivating does: it ends on their last day."""

    def setUp(self):
        super().setUp()
        User.objects.filter(pk=self.farhan.pk).update(logs_work=False)

    def test_their_month_still_opens_and_ends_on_their_last_day(self):
        rows = day_rows(self.html(p=self.farhan.pk, m=MARCH))
        self.assertEqual(rows[0], (6, "in"))  # nothing after 6 March counts as absent
        self.assertEqual(tiles(self.html(p=self.farhan.pk, m=MARCH))["Absent"], 1)  # only Thu 5, before he stopped

    def test_everyone_lists_them_in_months_they_worked(self):
        self.assertIn("Farhan", summary(self.html(p="all", m=MARCH)))

    def test_their_days_open_in_team_log(self):
        self.assertEqual(self.client.get(f"/team-log/{self.farhan.pk}/{D(3).isoformat()}/").status_code, 200)

    def test_their_past_days_show_on_the_overview(self):
        self.assertContains(self.client.get(f"/overview/{D(3).isoformat()}/?f=all"), "Farhan Ali")

    def test_someone_who_never_logged_work_has_no_team_log_or_month(self):
        self.assertEqual(self.client.get(f"/team-log/{self.md.pk}/{D(3).isoformat()}/").status_code, 404)
        self.assertEqual(self.get(p=self.md.pk, m=MARCH).status_code, 404)
