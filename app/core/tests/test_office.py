"""Nothing about one office is in the code: its name, time zone, weekend and first day of the week are Workspace
settings, set by the super admin (or at first setup) and read by every page."""
import re
from datetime import date, datetime, timezone as dt_tz
from io import StringIO
from unittest import mock

from django.core.management import CommandError, call_command
from django.test import TestCase

from core import rules
from core.models import User, Workspace
from core.tests.office import set_up_office

PW = "pw123456"
FRI, SAT, SUN, MON = date(2026, 11, 27), date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30)


class Defaults(TestCase):
    def test_a_new_install_assumes_nothing_about_the_office(self):
        ws = Workspace.get()
        self.assertEqual((ws.office_name, ws.time_zone, ws.weekend_days, ws.week_start),
                         ("", "UTC", frozenset({5, 6}), 0))  # Saturday and Sunday off, weeks from Monday

    def test_the_product_name_stands_in_until_the_office_has_one(self):
        self.assertContains(self.client.get("/sign-in/"), "<title>Sign in · Office Portal</title>", html=False)


class Calendar(TestCase):
    def test_the_weekend_is_whatever_the_office_says(self):
        set_up_office(weekend="5,6")
        self.assertEqual([rules.is_weekend(d) for d in (FRI, SAT, SUN, MON)], [False, True, True, False])
        set_up_office(weekend="4,5")
        self.assertEqual([rules.is_weekend(d) for d in (FRI, SAT, SUN, MON)], [True, True, False, False])
        set_up_office(weekend="")
        self.assertFalse(any(rules.is_weekend(d) for d in (FRI, SAT, SUN, MON)))

    def test_weeks_start_on_the_offices_day(self):
        set_up_office(week_start=0)
        self.assertEqual((rules.week_start(SUN), rules.week_letters()[0]), (date(2026, 11, 23), "M"))
        set_up_office(week_start=6)
        self.assertEqual((rules.week_start(SUN), rules.week_letters()), (SUN, list("SMTWTFS")))
        set_up_office(week_start=5)
        self.assertEqual(rules.week_start(FRI), date(2026, 11, 21))

    def test_the_month_calendar_lines_up_with_the_first_day(self):
        set_up_office(week_start=0)
        cells = rules.month("2026-11", SUN, MON, set(), set())["cells"]
        self.assertEqual(cells.index(next(c for c in cells if c)), 6)  # 1 Nov 2026 is a Sunday: last column
        set_up_office(week_start=6)
        cells = rules.month("2026-11", SUN, MON, set(), set())["cells"]
        self.assertIsNotNone(cells[0])

    def test_date_tiles_rest_only_on_the_offices_weekend(self):
        set_up_office(weekend="5,6")
        self.assertEqual((rules.day_cls(FRI), rules.day_cls(SAT)), ("d5", "d6 dr"))

    def test_today_is_the_offices_today(self):
        moment = datetime(2026, 11, 30, 20, 0, tzinfo=dt_tz.utc)  # Monday evening in UTC
        with mock.patch("django.utils.timezone.now", return_value=moment):
            set_up_office(time_zone="Asia/Dhaka")
            self.assertEqual((rules.today(), rules.now_min()), (date(2026, 12, 1), 2 * 60))
            set_up_office(time_zone="America/Los_Angeles")
            self.assertEqual((rules.today(), rules.now_min()), (date(2026, 11, 30), 12 * 60))


class Pages(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office(office_name="Acme Trading", weekend="5,6", week_start=0, time_zone="Europe/London")
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")

    def setUp(self):
        self.client.force_login(self.emp)

    def test_pages_carry_the_office_name_and_time_zone(self):
        html = self.client.get(f"/my-day/{MON.isoformat()}/").content.decode()
        self.assertIn("· Acme Trading</title>", html)
        self.assertIn('<a class="brand" href="/"><i></i><span>Acme Trading</span></a>', html)
        self.assertIn('data-tz="Europe/London"', html)

    def test_my_days_week_strip_and_calendar_follow_the_office(self):
        html = self.client.get(f"/my-day/{MON.isoformat()}/").content.decode()
        strip = html.split('class="days"')[1].split("</div>")[0]
        labels = re.findall(r"(Mon|Tue|Wed|Thu|Fri|Sat|Sun) \d+", strip)
        self.assertEqual(labels[0], "Mon")
        self.assertIn("Sat 05, weekend", strip)  # Saturday is off here
        self.assertNotIn("Fri 4, weekend", strip)  # Friday is a working day here
        self.assertIn('<span class="mw">M</span>', html.split('class="mg"')[1][:40])


class SuperAdminSetsTheOffice(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.it = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN)

    def post(self, **data):
        return self.client.post("/workspace/settings/", {"weekend_set": "1", **data})

    def test_the_super_admin_saves_name_time_zone_weekend_and_week_start(self):
        self.client.force_login(self.it)
        r = self.post(office_name=" Acme Trading ", time_zone="Asia/Kolkata", weekend=["6"], week_start="0")
        self.assertEqual(r.status_code, 302)
        ws = Workspace.get()
        self.assertEqual((ws.office_name, ws.time_zone, ws.weekend, ws.week_start), ("Acme Trading", "Asia/Kolkata", "6", 0))

    def test_no_weekend_is_allowed_but_not_seven_days_off(self):
        self.client.force_login(self.it)
        self.post()
        self.assertEqual(Workspace.get().weekend_days, frozenset())
        self.assertEqual(self.post(weekend=[str(d) for d in range(7)]).status_code, 400)

    def test_unknown_values_are_refused(self):
        self.client.force_login(self.it)
        for data in ({"time_zone": "Mars/Olympus"}, {"week_start": "7"}, {"weekend": ["x"]}):
            with self.subTest(data=data):
                self.assertEqual(self.post(**data).status_code, 400)
        self.assertEqual(Workspace.get().time_zone, "UTC")

    def test_other_forms_leave_the_weekend_alone(self):
        self.client.force_login(self.it)
        self.post(weekend=["4", "5"])
        self.client.post("/workspace/settings/", {"grace": "30"})
        self.assertEqual(Workspace.get().weekend, "4,5")

    def test_only_the_super_admin(self):
        self.client.force_login(self.md)
        self.assertEqual(self.post(office_name="Mine").status_code, 404)
        self.assertEqual(Workspace.get().office_name, "")


class FirstSetup(TestCase):
    def test_create_can_name_the_office_and_its_time_zone(self):
        call_command("superadmin", "create", "--email", "it@x.example", "--name", "Walid Hasan", "--office", "Acme",
                     "--time-zone", "Africa/Nairobi", stdout=StringIO())
        ws = Workspace.get()
        self.assertEqual((ws.office_name, ws.time_zone), ("Acme", "Africa/Nairobi"))

    def test_an_unknown_time_zone_stops_setup(self):
        with self.assertRaises(CommandError):
            call_command("superadmin", "create", "--email", "it@x.example", "--name", "Walid", "--time-zone", "Dhaka",
                         stdout=StringIO())
        self.assertFalse(User.objects.exists())


class Phones(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")

    def test_numbers_from_any_country(self):
        self.client.force_login(self.emp)
        for n in ("+44 20 7946 0958", "(555) 123-4567", "030.1234.5678", "01711 000111"):
            with self.subTest(n=n):
                self.client.post(f"/profile/{self.emp.pk}/phone/", {"v": n})
                self.emp.refresh_from_db()
                self.assertEqual(self.emp.phone, n)
        self.client.post(f"/profile/{self.emp.pk}/phone/", {"v": "call me"})
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.phone, "01711 000111")
