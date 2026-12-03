"""Overview: the admins' roll call for a day. Every check is a request to the real URLs."""
import re
from datetime import timedelta

from django.test import TestCase

from core import rules
from core.models import Attendance, Entry, User
from core.tests.office import set_up_office

PW = "pw123456"
HX = {"HTTP_HX_REQUEST": "true"}


def past_working_day():
    d = rules.today() - timedelta(days=1)
    while rules.is_weekend(d):
        d -= timedelta(days=1)
    return d


def past_weekend_day():
    d = rules.today() - timedelta(days=1)
    while not rules.is_weekend(d):
        d -= timedelta(days=1)
    return d


def counts(html):
    """The four cards as the admin reads them: {'In': 2, 'Late': 1, ...}."""
    return {k: int(n) for k, n in re.findall(r'<span class="rc-tn">(\w+)</span><b>(\d+)', html)}


def rows(html):
    """The people listed under the picked card, in order: the first names on their rows."""
    return re.findall(r'<a class="rc-row[^"]*"[^>]*>.*?<b>(\w+)', html, re.S)


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.it = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.farhan = User.objects.create_user(email="f@x.example", password=PW, name="Farhan Ali")
        cls.nadia = User.objects.create_user(email="n@x.example", password=PW, name="Nadia Rahman")
        cls.tanvir = User.objects.create_user(email="t@x.example", password=PW, name="Tanvir Ahmed")
        cls.day = past_working_day()
        # Farhan: in on time (9:05, grace runs to 9:15). Nadia: late (9:40, 40 min after 9:00).
        # Tanvir: no office time but an entry, so in office. Walid: nothing, so absent.
        Attendance.objects.create(user=cls.farhan, day=cls.day, time_in=545, time_out=1080)
        Attendance.objects.create(user=cls.nadia, day=cls.day, time_in=580)
        Entry.objects.create(user=cls.tanvir, day=cls.day, start=600, end=660, text="Bank reconciliation")

    def setUp(self):
        self.client.force_login(self.md)

    def overview(self, day=None, f=None):
        url = f"/overview/{day.isoformat()}/" if day else "/overview/"
        return self.client.get(url + (f"?f={f}" if f else ""), **HX).content.decode()


class Access(Base):
    def test_employees_get_not_found(self):
        self.client.force_login(self.farhan)
        for url in ("/overview/", f"/overview/{self.day.isoformat()}/", f"/overview/{self.day.isoformat()}/?f=all"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)


class RollCall(Base):
    def test_counts_follow_the_rules(self):
        html = self.overview(self.day)
        self.assertEqual(counts(html), {"In": 3, "Late": 1, "Absent": 1, "Everyone": 4})

    def test_the_list_shows_who_is_in_by_default_and_each_card_filters_it(self):
        self.assertEqual(sorted(rows(self.overview(self.day))), ["Farhan", "Nadia", "Tanvir"])
        self.assertEqual(rows(self.overview(self.day, "late")), ["Nadia"])
        self.assertEqual(rows(self.overview(self.day, "absent")), ["Walid"])
        self.assertEqual(sorted(rows(self.overview(self.day, "all"))), ["Farhan", "Nadia", "Tanvir", "Walid"])

    def test_weekends_and_holidays_show_nobody_absent_or_late(self):
        from core.models import Holiday
        sat = past_weekend_day()
        Attendance.objects.create(user=self.nadia, day=sat, time_in=700)  # came in late on a weekend
        Holiday.objects.create(day=self.day, name="Victory Day")
        for day, label in ((sat, "Weekend"), (self.day, "Victory Day")):
            with self.subTest(day=day):
                html = self.overview(day, "absent")
                self.assertEqual(counts(html), {})  # no cards to count anyone as absent or late
                self.assertIn(f"{label}. Nobody is expected in.", html)
                self.assertNotIn("Absent<", html)
                self.assertNotIn('class="lt"', html)
                self.assertEqual(len(rows(html)), 4)  # everyone, with what they did that day

    def test_people_who_do_not_log_work_never_appear(self):
        html = self.overview(self.day, "all")
        self.assertNotIn("Kamal", html.split('id="overview"')[1].split('class="rail')[0])

    def test_deactivated_people_show_on_past_days_they_worked_but_not_today(self):
        User.objects.filter(pk=self.tanvir.pk).update(is_active=False)
        html = self.overview(self.day, "all")  # Tanvir logged work that day: history stays
        self.assertEqual(counts(html), {"In": 3, "Late": 1, "Absent": 1, "Everyone": 4})
        self.assertIn("Tanvir", html)
        Entry.objects.create(user=self.tanvir, day=rules.today(), start=540, end=600, text="Last morning")
        today = self.overview(f="all")
        self.assertNotIn("Tanvir", today.split('id="overview"')[1].split('class="rail')[0])

    def test_deactivated_people_are_never_counted_absent(self):
        User.objects.filter(pk=self.it.pk).update(is_active=False)  # Walid did nothing that day
        html = self.overview(self.day, "all")
        self.assertEqual(counts(html), {"In": 3, "Late": 1, "Absent": 0, "Everyone": 3})
        self.assertNotIn("Walid", html.split('id="overview"')[1].split('class="rail')[0])


class PickingADay(Base):
    def test_picking_a_day_in_the_calendar_shows_that_days_roll_call(self):
        cal = self.client.get(f"/overview/?cal={self.day:%Y-%m}", **HX).content.decode()
        link = f'hx-get="/overview/{self.day.isoformat()}/"'
        self.assertIn(link, cal)
        html = self.overview(self.day, "late")
        self.assertEqual(rows(html), ["Nadia"])
        self.assertIn("40m", html)  # minutes late, counted from office start
        self.assertIn('aria-current="date"', html)

    def test_a_row_opens_in_place_to_that_persons_entries(self):
        d = self.day.isoformat()
        closed = self.overview(self.day, "all")
        self.assertIn(f'href="/overview/{d}/?f=all&amp;open={self.tanvir.pk}"', closed)
        self.assertNotIn("Bank reconciliation</p>", closed)
        html = self.client.get(f"/overview/{d}/?f=all&open={self.tanvir.pk}", **HX).content.decode()
        self.assertIn("Bank reconciliation</p>", html)  # the entry, as on Team log
        self.assertIn('aria-expanded="true"', html)
        self.assertNotIn(f'href="/team-log/{self.tanvir.pk}/{d}/"', html)  # the entries are enough: no link under them
        self.assertIn('name="in" value="ov"', html)  # a comment from here comes back here

    def test_a_comment_from_an_open_row_comes_back_to_the_overview(self):
        e = Entry.objects.get(user=self.tanvir)
        r = self.client.post(f"/team-log/entries/{e.pk}/comments/", {"t": "Which bank?", "in": "ov", "f": "all"}, **HX)
        html = r.content.decode()
        self.assertIn('id="overview"', html)
        self.assertIn("Which bank?", html)
        self.assertIn('aria-expanded="true"', html)

    def test_employees_cannot_open_a_row(self):
        self.client.force_login(self.farhan)
        r = self.client.get(f"/overview/{self.day.isoformat()}/?open={self.tanvir.pk}")
        self.assertEqual(r.status_code, 404)

    def test_a_future_day_goes_back_to_today(self):
        r = self.client.get(f"/overview/{(rules.today() + timedelta(days=1)).isoformat()}/")
        self.assertRedirects(r, "/overview/", fetch_redirect_response=False)

    def test_admins_who_do_not_log_work_land_on_the_overview(self):
        self.client.logout()
        r = self.client.post("/sign-in/", {"username": "md@x.example", "password": PW}, follow=True)
        self.assertEqual(r.redirect_chain[-1][0], "/overview/")
        self.assertContains(r, 'id="overview"')


class AdminFeed(Base):
    """Admins read Updates and Activity on the Overview, not in the sidebar."""

    def updates(self, client):
        return client.get("/feed/?tab=up").content.decode()

    def test_updates_are_other_peoples_comments_and_unlocks_and_activity_has_the_rest(self):
        old = rules.today() - timedelta(days=20)
        old_e = Entry.objects.create(user=self.farhan, day=old, start=540, end=600, text="Old quote")
        e = Entry.objects.get(user=self.tanvir)
        it = self.client_class()
        it.force_login(self.it)
        it.post(f"/team-log/entries/{e.pk}/comments/", {"t": "Thanks"})  # another admin's comment
        it.post(f"/team-log/{self.farhan.pk}/{old.isoformat()}/unlock/")  # another admin's unlock
        farhan = self.client_class()
        farhan.force_login(self.farhan)
        farhan.post(f"/entries/{old_e.pk}/save/", {"s": "9", "e": "10", "d": "Fixed quote"})  # change on unlocked day
        self.client.post(f"/team-log/entries/{e.pk}/comments/", {"t": "My own comment"})

        up = self.updates(self.client)
        self.assertIn("Walid Hasan</b> commented on Tanvir Ahmed", up)
        self.assertIn("Walid Hasan</b> unlocked Farhan Ali", up)
        self.assertNotIn("changed an entry", up)
        self.assertNotIn("You</b>", up)
        everything = self.client.get("/feed/?tab=all").content.decode()
        self.assertIn("changed an entry on unlocked", everything)
        self.assertIn("You</b> commented on Tanvir", everything)

    def test_the_feed_is_on_the_overview_and_not_in_the_sidebar(self):
        self.client.force_login(self.it)  # logs work, so has My day too
        self.assertEqual(self.client.get("/overview/").content.decode().count('id="sfeed"'), 1)
        self.assertNotIn('id="sfeed"', self.client.get(f"/my-day/{self.day.isoformat()}/").content.decode())
        self.assertNotIn('id="sfeed"', self.client.get(f"/team-log/{self.farhan.pk}/{self.day.isoformat()}/").content.decode())
