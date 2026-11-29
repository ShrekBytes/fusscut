"""An employee never sees or changes another employee's work. Every check is a request to the real URLs."""
from datetime import timedelta

from django.core.management import call_command
from django.test import TestCase

from core import rules
from core.models import Attendance, DayNote, Entry, EntryComment, User


class Privacy(TestCase):
    @classmethod
    def setUpTestData(cls):
        call_command("seed", stdout=open("/dev/null", "w"))
        cls.farhan = User.objects.get(email="farhan@company.example")
        cls.nadia = User.objects.get(email="nadia@company.example")
        cls.owner = User.objects.get(role=User.OWNER)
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

    def test_owner_cannot_edit_employee_work(self):
        self.client.force_login(self.owner)
        mine = Entry.objects.filter(user=self.farhan, day=rules.today()).first()
        self.assertEqual(self.client.post(f"/entries/{mine.pk}/delete/").status_code, 404)

    def test_signed_out_gets_sign_in(self):
        self.client.logout()
        r = self.client.get(f"/my-day/{self.today}/")
        self.assertEqual(r.status_code, 302)
        self.assertIn("/sign-in/", r["Location"])


class Flow(TestCase):
    """The happy path through htmx requests."""

    @classmethod
    def setUpTestData(cls):
        cls.u = User.objects.create_user(email="a@x.example", password="pw123456", name="Ana Das")
        User.objects.create_user(email="b@x.example", password="pw123456", name="Boss", role=User.OWNER)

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

    def test_typed_range_shortcut(self):
        self.client.post(f"/my-day/{self.day}/entries/", {"s": "", "e": "", "d": "2-3:30 Supplier call"}, **self.h)
        e = Entry.objects.get()
        self.assertEqual((e.start, e.end, e.text), (14 * 60, 15 * 60 + 30, "Supplier call"))

    def test_bad_time_shows_message_and_keeps_text(self):
        r = self.client.post(f"/my-day/{self.day}/entries/", {"s": "9:30", "e": "8", "d": "Oops"}, **self.h)
        self.assertContains(r, "The end time needs to be after the start.")
        self.assertContains(r, 'value="Oops"')
        self.assertFalse(Entry.objects.exists())

    def test_office_time_and_day_note(self):
        self.client.post(f"/my-day/{self.day}/office-time/", {"w": "i", "v": "9:05"}, **self.h)
        self.assertEqual(Attendance.objects.get().time_in, 9 * 60 + 5)
        self.client.post(f"/my-day/{self.day}/note/", {"t": "Left early for the bank"}, **self.h)
        self.assertTrue(DayNote.objects.filter(text="Left early for the bank").exists())


class Rules(TestCase):
    def test_parse_t(self):
        for s, m in [("9:30", 570), ("930", 570), ("2:15 pm", 855), ("5p", 1020), ("3", 900), ("14:00", 840),
                     ("12am", 0), ("25:00", None), ("9:75", None), ("x", None)]:
            self.assertEqual(rules.parse_t(s), m, s)

    def test_lock_working_days_skip_weekends(self):
        from datetime import date
        thu, sun, mon = date(2026, 11, 26), date(2026, 11, 29), date(2026, 11, 30)
        self.assertFalse(rules.past_lock(thu, 1, {sun}, set(), sun))
        self.assertTrue(rules.past_lock(thu, 1, {sun, mon}, set(), mon))
        self.assertFalse(rules.past_lock(thu, 7, set(), set(), mon))
