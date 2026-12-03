"""An employee never sees or changes another employee's work. Every check is a request to the real URLs."""
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase

from core import rules, scope
from core.models import Attendance, DayNote, Entry, EntryComment, User
from core.tests.office import set_up_office


class Privacy(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        call_command("seed", stdout=open("/dev/null", "w"))
        cls.farhan = User.objects.get(email="farhan@company.example")
        cls.nadia = User.objects.get(email="nadia@company.example")
        cls.admin = User.objects.get(email="kamal@company.example")
        cls.super = User.objects.get(role=User.SUPER)
        cls.theirs = Entry.objects.filter(user=cls.nadia).first()
        cls.today = rules.today().isoformat()

    def setUp(self):
        self.client.force_login(self.farhan)

    def test_my_day_shows_only_my_entries(self):
        html = self.client.get(f"/my-day/{self.today}/").content.decode()
        self.assertIn("Merged 40 duplicate customer contacts", html)
        self.assertNotIn("Price list: updated margins sheet", html)  # Nadia's, same day

    def test_other_persons_entry_is_404_everywhere(self):
        pk = self.theirs.pk
        for method, url in [("get", f"/entries/{pk}/"), ("get", f"/entries/{pk}/edit/"),
                            ("post", f"/entries/{pk}/save/"), ("post", f"/entries/{pk}/delete/"),
                            ("post", f"/entries/{pk}/comments/"), ("post", f"/entries/{pk}/seen/")]:
            with self.subTest(url=url):
                r = getattr(self.client, method)(url, {"s": "9", "e": "10", "d": "x", "t": "hi"})
                self.assertEqual(r.status_code, 404)
        self.theirs.refresh_from_db()
        self.assertIsNone(self.theirs.deleted_at)
        self.assertFalse(EntryComment.objects.filter(entry=self.theirs, author=self.farhan).exists())

    def test_cannot_restore_someone_elses_deleted_entry(self):
        Entry.objects.filter(pk=self.theirs.pk).update(deleted_at="2026-01-01T00:00Z")
        self.assertEqual(self.client.post(f"/entries/{self.theirs.pk}/restore/").status_code, 404)

    def test_cannot_link_entry_to_someone_elses_task(self):
        task = self.nadia.tasks.first()
        self.client.post(f"/my-day/{self.today}/entries/", {"s": "16:00", "e": "16:30", "d": "sneaky", "k": task.pk})
        self.assertIsNone(Entry.objects.get(text="sneaky").task)

    def test_feed_has_only_my_work(self):
        html = self.client.get("/feed/?tab=all").content.decode()
        self.assertNotIn("Tanvir", html)
        self.assertNotIn("Nadia", html)
        self.assertIn("commented on your entry", html)

    def test_future_day_cannot_be_written(self):
        tomorrow = (rules.today() + timedelta(days=1)).isoformat()
        r = self.client.post(f"/my-day/{tomorrow}/entries/", {"s": "9", "e": "10:00", "d": "x"})
        self.assertEqual(r.status_code, 404)

    def test_locked_day_cannot_be_written(self):
        old = Entry.objects.filter(user=self.farhan).order_by("day").first()
        self.assertEqual(self.client.post(f"/entries/{old.pk}/delete/").status_code, 404)
        r = self.client.post(f"/my-day/{old.day.isoformat()}/office-time/", {"w": "i", "v": "9:00"})
        self.assertEqual(r.status_code, 404)

    def test_admins_cannot_edit_someone_elses_work(self):
        mine = Entry.objects.filter(user=self.farhan, day=rules.today()).first()
        for admin in (self.admin, self.super):
            self.client.force_login(admin)
            self.assertEqual(self.client.post(f"/entries/{mine.pk}/delete/").status_code, 404)

    def test_admins_see_everyone_employees_do_not(self):
        walid_entry = Entry.objects.filter(user=self.super).first()
        self.assertFalse(scope.entries(self.farhan).filter(pk=walid_entry.pk).exists())
        self.assertTrue(scope.entries(self.admin).filter(pk=walid_entry.pk).exists())

    def test_admin_who_logs_work_has_my_day(self):
        self.client.force_login(self.super)
        r = self.client.post(f"/my-day/{self.today}/entries/", {"s": "16:00", "e": "16:30", "d": "Router fix"})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(Entry.objects.filter(user=self.super, text="Router fix").exists())

    def test_admins_my_day_shows_only_their_own_work(self):
        self.client.force_login(self.super)
        html = self.client.get(f"/my-day/{self.today}/").content.decode()
        self.assertIn("ERPNext backup check", html)
        self.assertNotIn("Merged 40 duplicate customer contacts", html)  # Farhan's, same day
        self.assertNotIn("Quote for Rahim Textiles", html)  # Farhan's task, not in Walid's task picker

    def test_admin_cannot_log_own_entry_against_someone_elses_task(self):
        self.client.force_login(self.super)
        task = self.farhan.tasks.first()
        self.client.post(f"/my-day/{self.today}/entries/", {"s": "17:00", "e": "17:30", "d": "borrowed", "k": task.pk})
        self.assertIsNone(Entry.objects.get(text="borrowed").task)

    def test_admin_who_does_not_log_work_has_no_my_day(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(f"/my-day/{self.today}/").status_code, 404)
        self.assertEqual(self.client.get("/feed/").status_code, 200)

    def test_only_one_super_admin(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create_user(email="x@company.example", password="pw123456", name="X", role=User.SUPER)

    def test_signed_out_gets_sign_in(self):
        self.client.logout()
        r = self.client.get(f"/my-day/{self.today}/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/sign-in/", r["Location"])


class Flow(TestCase):
    """The happy path through htmx requests."""

    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.u = User.objects.create_user(email="a@x.example", password="pw123456", name="Ana Das")
        cls.admin = User.objects.create_user(email="b@x.example", password="pw123456", name="Boss Man",
                                             role=User.ADMIN, logs_work=False)

    def setUp(self):
        self.client.force_login(self.u)
        self.day = rules.today().isoformat()
        self.h = {"HTTP_HX_REQUEST": "true"}

    def test_add_edit_delete_undo(self):
        r = self.client.post(f"/my-day/{self.day}/entries/", {"s": "9:30", "e": "10:15", "d": "Emails"}, **self.h)
        self.assertContains(r, "Emails")
        self.assertIn("Added 45m", r["HX-Trigger"])
        e = Entry.objects.get()
        self.client.post(f"/entries/{e.pk}/save/", {"s": "9:30", "e": "11", "d": "Emails and calls"}, **self.h)
        e.refresh_from_db()
        self.assertEqual((e.end, e.text), (11 * 60, "Emails and calls"))
        r = self.client.post(f"/entries/{e.pk}/delete/", **self.h)
        self.assertNotContains(r, "Emails and calls")
        self.assertIn(f"/entries/{e.pk}/restore/", r["HX-Trigger"])
        self.assertContains(self.client.post(f"/entries/{e.pk}/restore/", **self.h), "Emails and calls")

    def test_after_adding_an_entry_no_field_asks_for_the_next_one(self):
        r = self.client.post(f"/my-day/{self.day}/entries/", {"s": "9", "e": "10", "d": "Emails"}, **self.h)
        self.assertNotContains(r, "autofocus")

    def test_a_short_break_is_shown(self):
        for s, e in [("9", "10"), ("10:10", "11"), ("11:04", "12")]:
            r = self.client.post(f"/my-day/{self.day}/entries/", {"s": s, "e": e, "d": "Calls"}, **self.h)
        self.assertContains(r, "10 min break")
        self.assertNotContains(r, "4 min break")

    def test_typed_range_shortcut(self):
        self.client.post(f"/my-day/{self.day}/entries/", {"s": "", "e": "", "d": "2-3:30 Supplier call"}, **self.h)
        e = Entry.objects.get()
        self.assertEqual((e.start, e.end, e.text), (14 * 60, 15 * 60 + 30, "Supplier call"))

    def test_bad_time_shows_message_and_keeps_text(self):
        r = self.client.post(f"/my-day/{self.day}/entries/", {"s": "9:30", "e": "8am", "d": "Oops"}, **self.h)
        self.assertContains(r, "The end time needs to be after the start.")
        self.assertContains(r, 'value="Oops"')
        self.assertFalse(Entry.objects.exists())

    def test_office_time_and_day_note(self):
        self.client.post(f"/my-day/{self.day}/office-time/", {"w": "i", "v": "9:05"}, **self.h)
        self.assertEqual(Attendance.objects.get().time_in, 9 * 60 + 5)
        self.client.post(f"/my-day/{self.day}/note/", {"t": "Left early for the bank"}, **self.h)
        self.assertTrue(DayNote.objects.filter(text="Left early for the bank").exists())


class Unlocking(TestCase):
    """Anyone who logs work is locked out of old days; any admin can unlock any day, their own included."""

    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.admin = User.objects.create_user(email="m@x.example", password="pw123456", name="Mina Akter",
                                             role=User.ADMIN)
        cls.old = rules.today() - timedelta(days=20)
        cls.e = Entry.objects.create(user=cls.admin, day=cls.old, start=540, end=600, text="Old work")

    def setUp(self):
        self.client.force_login(self.admin)

    def test_lock_applies_to_admins(self):
        self.assertEqual(self.client.post(f"/entries/{self.e.pk}/delete/").status_code, 404)

    def test_admin_can_unlock_own_day_and_it_is_recorded(self):
        from core.models import Activity
        scope.unlock(self.admin, self.admin, self.old)
        self.assertEqual(self.client.post(f"/entries/{self.e.pk}/delete/").status_code, 200)
        texts = list(Activity.objects.values_list("text", flat=True))
        self.assertTrue(any(t.startswith("unlocked") for t in texts))
        self.assertTrue(any(t.startswith("deleted an entry on unlocked") for t in texts))

    def test_unlock_relocks_after_next_working_day(self):
        from core.models import Unlock
        scope.unlock(self.admin, self.admin, self.old)
        u = Unlock.objects.get()
        self.assertGreater(u.until, rules.today())
        self.assertFalse(rules.is_weekend(u.until))
        Unlock.objects.update(until=rules.today() - timedelta(days=1))
        self.assertTrue(scope.is_locked(self.admin, self.old))

    def test_employee_cannot_unlock(self):
        emp = User.objects.create_user(email="e@x.example", password="pw123456", name="Emp Loyee")
        with self.assertRaises(Exception):
            scope.unlock(emp, emp, self.old)


class Rules(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()

    def test_parse_t(self):
        for s, m in [("9:30", 570), ("930", 570), ("2:15 pm", 855), ("5p", 1020), ("3", 900), ("14:00", 840),
                     ("7", 1140), ("8", 480), ("11", 660), ("12", 720), ("12:30", 750),
                     ("12am", 0), ("06:00", 360), ("6:00", 1080), ("25:00", None), ("9:75", None), ("x", None)]:
            self.assertEqual(rules.parse_t(s), m, s)

    def test_a_bare_end_time_is_the_first_reading_after_the_start(self):
        for start, end, m in [("9am", "5", "5pm"), ("9am", "10", "10am"), ("9am", "8", "8pm"), ("5pm", "8", "8pm"),
                              ("7am", "8", "8am"), ("8:15am", "8:45", "8:45am"), ("11am", "12", "12pm"),
                              ("8pm", "10", "10pm"), ("2pm", "9", "9pm")]:
            self.assertEqual(rules.parse_t(end, after=rules.parse_t(start)), rules.parse_t(m), (start, end))

    def test_an_end_is_not_guessed_late_at_night_after_a_daytime_start(self):
        self.assertEqual(rules.parse_t("10", after=11 * 60), 10 * 60)  # before the start, so the form says so
        self.assertEqual(rules.parse_t("10pm", after=11 * 60), 22 * 60)

    def test_a_bare_seven_arrival_is_morning(self):
        self.assertEqual(rules.parse_t("7", arrival=True), 7 * 60)
        self.assertEqual(rules.parse_t("6", arrival=True), 18 * 60)

    def test_lock_working_days_skip_weekends(self):
        from datetime import date
        thu, sun, mon = date(2026, 11, 26), date(2026, 11, 29), date(2026, 11, 30)
        self.assertFalse(rules.past_lock(thu, 1, {sun}, set(), sun))
        self.assertTrue(rules.past_lock(thu, 1, {sun, mon}, set(), mon))
        self.assertFalse(rules.past_lock(thu, 7, set(), set(), mon))

    def test_the_weekend_is_the_offices(self):
        from datetime import date
        thu, sun, mon = date(2026, 11, 26), date(2026, 11, 29), date(2026, 11, 30)
        set_up_office(weekend="5,6")  # Saturday and Sunday: Sunday no longer counts as a working day
        self.assertFalse(rules.past_lock(thu, 1, {sun, mon}, set(), mon))


class AfterSignOut(TestCase):
    """Back after signing out must never show the last person's pages from a cache: every signed-in page
    is marked not to be stored, and htmx keeps no copies of pages in the browser tab."""

    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.farhan = User.objects.create_user(email="f@x.example", password="pw123456", name="Farhan Ali")

    def test_signed_in_pages_are_never_stored(self):
        self.client.force_login(self.farhan)
        for url in ("/my-day/", "/attendance/", "/profile/", "/feed/?tab=all"):
            with self.subTest(url=url):
                r = self.client.get(url, follow=True)
                self.assertIn("no-store", r["Cache-Control"])
                self.assertIn("private", r["Cache-Control"])

    def test_htmx_keeps_no_page_copies_in_the_browser(self):
        self.client.force_login(self.farhan)
        html = self.client.get("/my-day/", follow=True).content.decode()
        self.assertIn('"historyCacheSize":0', html)
        self.client.logout()
        self.assertIn('"historyCacheSize":0', self.client.get("/sign-in/").content.decode())
