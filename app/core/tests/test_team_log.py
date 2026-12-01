"""Team log: admins read anyone's day, comment on it and unlock it. Every check is a request to the real URLs."""
from datetime import timedelta
from unittest import mock

from django.test import TestCase

from core import rules
from core.models import Attendance, DayNote, Entry, EntryComment, User
from core.tests.office import set_up_office

PW = "pw123456"
HX = {"HTTP_HX_REQUEST": "true"}


def working_days_back(n):
    d = rules.today()
    while n:
        d -= timedelta(days=1)
        if not rules.is_weekend(d):
            n -= 1
    return d


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.it = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")
        cls.other = User.objects.create_user(email="o@x.example", password=PW, name="Nadia Rahman")
        cls.today = rules.today()
        cls.old = cls.today - timedelta(days=20)  # past the default 1-week lock
        cls.e = Entry.objects.create(user=cls.emp, day=cls.today, start=540, end=600, text="Called Rahim Textiles")
        cls.old_e = Entry.objects.create(user=cls.emp, day=cls.old, start=540, end=600, text="Old quote")
        Attendance.objects.create(user=cls.emp, day=cls.today, time_in=535)

    def setUp(self):
        self.client.force_login(self.md)

    def team(self, person, day):
        return f"/team-log/{person.pk}/{day.isoformat()}/"


class Reading(Base):
    def test_admin_reads_anyones_day_read_only(self):
        r = self.client.get(self.team(self.emp, self.today))
        self.assertContains(r, "Called Rahim Textiles")
        html = r.content.decode()
        self.assertNotIn("/entries/", html.replace(f"/team-log/entries/{self.e.pk}/comments/", ""))
        self.assertNotIn("office-time", html)
        self.assertNotIn('class="qa', html)  # no entry form

    def test_team_log_opens_on_someone_who_logs_work(self):
        r = self.client.get("/team-log/")
        self.assertEqual(r.status_code, 302)
        self.assertIn(f"/team-log/{self.emp.pk}/", r["Location"])

    def test_people_who_do_not_log_work_have_no_team_log(self):
        self.assertEqual(self.client.get(self.team(self.md, self.today)).status_code, 404)

    def test_employees_get_not_found(self):
        self.client.force_login(self.emp)
        for url in ("/team-log/", self.team(self.emp, self.today), self.team(self.other, self.today)):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_admin_cannot_change_entries_or_office_time(self):
        self.client.force_login(self.it)  # logs work, so has My day endpoints
        for url, data in [(f"/entries/{self.e.pk}/save/", {"s": "9", "e": "11", "d": "x"}),
                          (f"/entries/{self.e.pk}/delete/", {}),
                          (f"/my-day/{self.today.isoformat()}/office-time/", {"w": "i", "v": "8:00"})]:
            self.client.post(url, data)
        self.e.refresh_from_db()
        self.assertEqual((self.e.end, self.e.text, self.e.deleted_at), (600, "Called Rahim Textiles", None))
        self.assertEqual(Attendance.objects.get(user=self.emp).time_in, 535)


def unread(client):
    """The unread count on the Updates tab, as the person sees it."""
    import re
    m = re.search(r'aria-label="(\d+) unread"', client.get("/feed/").content.decode())
    return int(m[1]) if m else 0


class Commenting(Base):
    def comment(self, text="Good call. Copy me on the email."):
        return self.client.post(f"/team-log/entries/{self.e.pk}/comments/", {"t": text}, **HX)

    def test_admin_comment_reaches_the_persons_updates_unread_and_opening_it_clears_the_dot(self):
        self.assertContains(self.comment(), "Good call")
        emp = self.client_class()
        emp.force_login(self.emp)
        self.assertEqual(unread(emp), 1)
        feed = emp.get("/feed/").content.decode()
        self.assertIn("commented on your entry", feed)
        import re
        href = re.search(r'href="(/feed/\d+/)"', feed)[1]
        r = emp.get(href)
        self.assertRedirects(r, f"/my-day/{self.today.isoformat()}/", fetch_redirect_response=False)
        self.assertEqual(unread(emp), 0)
        self.assertContains(emp.get(r["Location"]), "Good call")  # in the thread on My day, marked new
        self.assertEqual(EntryComment.objects.get().seen, False)

    def test_admin_day_note_reaches_the_person(self):
        self.client.post(self.team(self.emp, self.today) + "note/", {"t": "Busy day, well handled."}, **HX)
        emp = self.client_class()
        emp.force_login(self.emp)
        self.assertEqual(unread(emp), 1)
        self.assertContains(emp.get(f"/my-day/{self.today.isoformat()}/"), "Busy day, well handled.")

    def test_admins_comment_on_locked_days_too(self):
        self.client.post(f"/team-log/entries/{self.old_e.pk}/comments/", {"t": "Still fine"}, **HX)
        self.assertTrue(EntryComment.objects.filter(entry=self.old_e, text="Still fine").exists())

    def test_employees_cannot_use_team_log_comments(self):
        self.client.force_login(self.other)
        self.assertEqual(self.comment("sneaky").status_code, 404)
        r = self.client.post(self.team(self.emp, self.today) + "note/", {"t": "sneaky"})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(EntryComment.objects.exists() or DayNote.objects.exists())


class ChangingComments(Base):
    def setUp(self):
        super().setUp()
        self.c = EntryComment.objects.create(entry=self.old_e, author=self.md, text="First thought")
        self.n = DayNote.objects.create(user=self.emp, day=self.old, author=self.md, text="Day thought")

    def test_author_edits_and_it_shows_edited_even_on_a_locked_day(self):
        r = self.client.post(f"/comments/{self.c.pk}/edit/", {"t": "Second thought", "in": "team"}, **HX)
        self.assertContains(r, "Second thought")
        self.assertContains(r, "edited")
        r = self.client.post(f"/day-notes/{self.n.pk}/edit/", {"t": "Better day thought", "in": "team"}, **HX)
        self.assertContains(r, "edited")
        page = self.client.get(self.team(self.emp, self.old)).content.decode()
        self.assertIn("Second thought", page)
        self.assertIn("Better day thought", page)
        self.assertEqual(page.count(">edited<"), 1)  # the entry comment
        self.assertIn("· edited", page)  # the day note

    def test_author_deletes(self):
        self.client.post(f"/comments/{self.c.pk}/delete/?in=team", **HX)
        self.client.post(f"/day-notes/{self.n.pk}/delete/?in=team", **HX)
        self.assertFalse(EntryComment.objects.exists() or DayNote.objects.exists())

    def test_nobody_else_can_change_them(self):
        for who in (self.it, self.emp):  # another admin; the person whose work it is
            self.client.force_login(who)
            for url in (f"/comments/{self.c.pk}/edit/", f"/comments/{self.c.pk}/delete/",
                        f"/day-notes/{self.n.pk}/edit/", f"/day-notes/{self.n.pk}/delete/"):
                with self.subTest(who=who.name, url=url):
                    self.assertEqual(self.client.post(url, {"t": "hijack"}).status_code, 404)
        self.c.refresh_from_db()
        self.n.refresh_from_db()
        self.assertEqual((self.c.text, self.n.text, self.c.edited), ("First thought", "Day thought", None))

    def test_the_person_edits_their_own_comment_on_my_day(self):
        mine = EntryComment.objects.create(entry=self.old_e, author=self.emp, text="Typo hre", seen=True)
        self.client.force_login(self.emp)
        r = self.client.post(f"/comments/{mine.pk}/edit/", {"t": "Typo here"}, **HX)
        self.assertContains(r, "edited")
        self.assertContains(self.client.post(f"/comments/{mine.pk}/delete/", **HX), "Old quote")


class Unlocking(Base):
    def unlock(self, person=None, day=None):
        return self.client.post(self.team(person or self.emp, day or self.old) + "unlock/", **HX)

    def edit_old(self, client, text):
        return client.post(f"/entries/{self.old_e.pk}/save/", {"s": "9", "e": "10:00", "d": text}, **HX)

    def test_person_can_edit_until_the_end_of_the_next_working_day_then_it_relocks(self):
        thu = self.today  # unlock on a Thursday: the next working day is Sunday
        while thu.weekday() != 3:
            thu -= timedelta(days=1)
        sun, mon = thu + timedelta(days=3), thu + timedelta(days=4)
        emp = self.client_class()
        emp.force_login(self.emp)
        with mock.patch("core.rules.today", return_value=thu):
            self.assertContains(self.unlock(), "Lock again")
            self.assertEqual(self.edit_old(emp, "Fixed on Thursday").status_code, 200)
        with mock.patch("core.rules.today", return_value=sun):
            self.assertEqual(self.edit_old(emp, "Fixed on Sunday").status_code, 200)
        with mock.patch("core.rules.today", return_value=mon):
            self.assertEqual(self.edit_old(emp, "Too late").status_code, 404)
        self.old_e.refresh_from_db()
        self.assertEqual(self.old_e.text, "Fixed on Sunday")

    def test_unlock_and_changes_on_it_appear_in_activity_for_the_person_and_admins(self):
        self.unlock()
        emp = self.client_class()
        emp.force_login(self.emp)
        self.edit_old(emp, "Corrected")
        mine = emp.get("/feed/?tab=all").content.decode()
        self.assertIn("unlocked", mine)
        self.assertIn("your day", mine)
        self.assertIn("changed an entry on unlocked", mine)
        admins = self.client.get("/feed/?tab=all").content.decode()
        self.assertIn("changed an entry on unlocked", admins)

    def test_admin_locks_it_again(self):
        self.unlock()
        self.assertContains(self.client.post(self.team(self.emp, self.old) + "lock/", **HX), "Unlock for Farhan")
        emp = self.client_class()
        emp.force_login(self.emp)
        self.assertEqual(self.edit_old(emp, "x").status_code, 404)

    def test_admin_unlocks_their_own_day(self):
        Entry.objects.create(user=self.it, day=self.old, start=540, end=600, text="Router")
        self.client.force_login(self.it)
        self.assertEqual(self.unlock(self.it).status_code, 200)
        e = Entry.objects.get(text="Router")
        self.assertEqual(self.client.post(f"/entries/{e.pk}/delete/", **HX).status_code, 200)

    def test_only_locked_days_unlock(self):
        self.assertEqual(self.unlock(day=self.today).status_code, 404)

    def test_employees_get_not_found(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.unlock().status_code, 404)
        self.assertEqual(self.unlock(self.other).status_code, 404)
        self.assertEqual(self.client.post(self.team(self.emp, self.old) + "lock/").status_code, 404)
        self.assertEqual(self.edit_old(self.client, "x").status_code, 404)


class EmployeeFeed(Base):
    def test_never_mentions_another_persons_work(self):
        nadia_old = Entry.objects.create(user=self.other, day=self.old, start=540, end=600, text="Nadia's old work")
        self.client.post(f"/team-log/entries/{self.e.pk}/comments/", {"t": "For Farhan"})
        nadia_e = Entry.objects.create(user=self.other, day=self.today, start=540, end=600, text="Margins")
        self.client.post(f"/team-log/entries/{nadia_e.pk}/comments/", {"t": "For Nadia"})
        self.client.post(self.team(self.other, self.today) + "note/", {"t": "Nadia's day note"})
        self.client.post(self.team(self.other, self.old) + "unlock/")
        nadia = self.client_class()
        nadia.force_login(self.other)
        nadia.post(f"/entries/{nadia_old.pk}/save/",
                   {"s": "9", "e": "10", "d": "Nadia changed it"})
        self.client.force_login(self.emp)
        for tab in ("up", "all"):
            html = self.client.get(f"/feed/?tab={tab}").content.decode() + self.client.get(f"/updates/?tab={tab}").content.decode()
            with self.subTest(tab=tab):
                self.assertNotIn("Nadia", html)
                self.assertNotIn(f"/team-log/", html)
        self.assertIn("commented on your entry", self.client.get("/updates/").content.decode())
        # an update about someone else's day can't be opened by its address either
        from core.models import Activity
        theirs = Activity.objects.filter(subject=self.other).first()
        self.assertEqual(self.client.get(f"/feed/{theirs.pk}/").status_code, 404)


class UpdatesPage(Base):
    def test_employees_have_an_updates_page_with_the_unread_dot_on_the_tab(self):
        self.client.post(f"/team-log/entries/{self.e.pk}/comments/", {"t": "Nice"})
        self.client.force_login(self.emp)
        html = self.client.get("/updates/").content.decode()
        self.assertIn('<a href="/updates/" aria-current="page"', html)
        self.assertIn('class="dot"', html)  # phone tab bar
        self.assertEqual(html.count('id="sfeed"'), 1)  # not repeated in the sidebar

    def test_admins_go_to_the_overview(self):
        self.assertRedirects(self.client.get("/updates/"), "/overview/", fetch_redirect_response=False)
