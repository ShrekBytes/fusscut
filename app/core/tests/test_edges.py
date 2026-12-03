"""Edge cases found in the v1 review: sign-in, office time, the lock, odd input, feed wording, comments and photos.
Every check is a request to the real URLs, or the rule it depends on."""
from datetime import timedelta

from django.test import TestCase

from core import rules, scope, tasks
from core.models import COMMENT_MAX, Activity, Attendance, Entry, EntryComment, Photo, Task, TaskComment, User, Workspace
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

    def setUp(self):
        self.client.force_login(self.emp)


class SignIn(TestCase):
    def test_the_email_is_read_whatever_its_case(self):
        User.objects.create_user(email="farhan@x.example", password=PW, name="Farhan Ali")
        r = self.client.post("/sign-in/", {"username": " Farhan@X.example", "password": PW})
        self.assertEqual(r.status_code, 302)


class OfficeTime(Base):
    def set(self, w, v, day=None, **extra):
        return self.client.post(f"/my-day/{(day or self.today).isoformat()}/office-time/", {"w": w, "v": v, **extra},
                                **HX)

    def test_out_must_be_after_in(self):
        self.set("i", "6 pm")
        r = self.set("o", "9:00 am")
        self.assertIn("Office out needs to be after office in", r["HX-Trigger"])
        a = Attendance.objects.get(user=self.emp, day=self.today)
        self.assertEqual((a.time_in, a.time_out), (18 * 60, None))
        self.set("o", "7 pm")
        a.refresh_from_db()
        self.assertEqual(a.time_out, 19 * 60)

    def test_in_after_out_is_refused_too(self):
        self.set("o", "5 pm")
        self.set("i", "6 pm")
        self.assertIsNone(Attendance.objects.get(user=self.emp, day=self.today).time_in)

    def test_a_bare_office_out_up_to_nine_is_in_the_evening(self):
        for typed, m in [("5", 17 * 60), ("9", 21 * 60), ("10", 10 * 60), ("11", 11 * 60), ("12", 12 * 60),
                         ("9am", 9 * 60)]:
            self.set("o", typed)
            self.assertEqual(Attendance.objects.get(user=self.emp, day=self.today).time_out, m, typed)

    def test_a_bare_seven_is_a_morning_arrival(self):
        self.set("i", "7:45")
        self.assertEqual(Attendance.objects.get(user=self.emp, day=self.today).time_in, 7 * 60 + 45)

    def test_cleared_office_times_do_not_count_as_a_worked_day_for_the_lock(self):
        Workspace.objects.update_or_create(pk=1, defaults={"lock_days": 1})
        day, later = working_days_back(3), [working_days_back(2), working_days_back(1)]
        for d in later:
            Attendance.objects.create(user=self.emp, day=d)  # typed, then cleared
        self.assertFalse(scope.past_lock(self.emp, day))
        Attendance.objects.filter(user=self.emp).update(time_in=540)
        self.assertTrue(scope.past_lock(self.emp, day))


class OddInput(Base):
    def test_an_entry_with_a_task_id_that_is_not_a_number_is_saved_without_a_task(self):
        r = self.client.post(f"/my-day/{self.today.isoformat()}/entries/", {"s": "9", "e": "10", "d": "Calls", "k": "abc"},
                             **HX)
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(Entry.objects.get(user=self.emp).task)

    def test_reassigning_to_someone_who_is_not_a_number_is_not_found(self):
        t = tasks.create(self.md, "Quote", self.emp.pk, self.today)
        self.client.force_login(self.md)
        self.assertEqual(self.client.post(f"/tasks/{t.pk}/assignee/", {"v": "abc"}, **HX).status_code, 404)
        self.assertEqual(self.client.post("/tasks/new/", {"title": "x", "to": "abc", "due": "x"}).status_code, 404)

    def test_an_admin_who_logs_work_gets_not_found_for_someone_elses_entry_row(self):
        e = Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="Calls")
        self.client.force_login(self.it)
        self.assertEqual(self.client.get(f"/entries/{e.pk}/").status_code, 404)


class Names(Base):
    def test_avatar_initials_pass_over_titles(self):
        for name, initials in [("Md. Rahim Uddin", "RU"), ("Dr Ayesha Siddiqua", "AS"), ("Farhan Ali", "FA"),
                               ("Md.", "M")]:
            self.assertEqual(User(name=name).initials, initials, name)


class FeedWording(Base):
    def a(self, actor, subject, text):
        return Activity.objects.create(actor=actor, subject=subject, kind=Activity.COMMENT, text=text)

    def test_each_viewer_reads_it_from_where_they_stand(self):
        a = self.a(self.md, self.emp, "commented on {whose} entry")
        self.assertEqual(a.wording(self.it), "commented on Farhan Ali's entry")
        self.assertEqual(a.wording(self.emp), "commented on your entry")
        own = self.a(self.emp, self.emp, "commented on {whose} day")
        self.assertEqual(own.wording(self.md), "commented on their own day")
        self.assertEqual(own.wording(self.emp), "commented on your own day")

    def test_people_sharing_a_first_name_are_not_mixed_up(self):
        twin = User.objects.create_user(email="f2@x.example", password=PW, name="Farhan Kabir")
        a = self.a(self.md, twin, "commented on {whose} entry")
        self.assertEqual(a.wording(self.emp), "commented on Farhan Kabir's entry")  # not "your"

    def test_braces_in_a_task_title_stay_as_typed(self):
        t = tasks.create(self.md, "Fix {who} label", self.emp.pk, self.today)
        a = Activity.objects.get(task=t)
        self.assertEqual(a.wording(self.emp), f"assigned {t.code} Fix {{who}} label to you")

    def test_the_feed_shows_the_wording(self):
        self.a(self.md, self.emp, "commented on {whose} entry")
        self.assertContains(self.client.get("/feed/?tab=up"), "commented on your entry")


class Comments(Base):
    def setUp(self):
        super().setUp()
        self.e = Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="Calls")

    def test_a_comment_keeps_its_line_breaks(self):
        self.client.post(f"/entries/{self.e.pk}/comments/", {"t": "First line\nSecond line"}, **HX)
        self.assertContains(self.client.get(f"/my-day/{self.today.isoformat()}/"), "First line<br>Second line")

    def test_too_long_is_refused_everywhere(self):
        long = "x" * (COMMENT_MAX + 1)
        self.client.post(f"/entries/{self.e.pk}/comments/", {"t": long}, **HX)
        self.client.post(f"/my-day/{self.today.isoformat()}/note/", {"t": long}, **HX)
        t = tasks.create(self.emp, "Mine", self.emp.pk, self.today)
        self.client.post(f"/tasks/{t.pk}/comments/", {"t": long}, **HX)
        self.client.force_login(self.md)
        self.client.post(f"/team-log/entries/{self.e.pk}/comments/", {"t": long}, **HX)
        self.assertFalse(EntryComment.objects.exists())
        self.assertFalse(TaskComment.objects.exists())
        self.assertFalse(self.emp.day_notes.exists())

    def test_an_edit_that_is_too_long_is_refused(self):
        c = EntryComment.objects.create(entry=self.e, author=self.emp, text="Short")
        r = self.client.post(f"/comments/{c.pk}/edit/", {"t": "x" * (COMMENT_MAX + 1)}, **HX)
        self.assertContains(r, "Keep it under")
        c.refresh_from_db()
        self.assertEqual(c.text, "Short")


class Photos(Base):
    def test_a_photo_is_never_kept_by_the_browser(self):
        Photo.objects.create(user=self.emp, data=b"\xff\xd8jpeg")
        r = self.client.get(f"/profile/{self.emp.pk}/photo/")
        self.assertEqual(r.status_code, 200)
        self.assertIn("no-store", r["Cache-Control"])


class ProfileLinks(Base):
    """Only the super admin's Workspace links to other people's profiles, as in the prototype."""

    def setUp(self):
        self.client.force_login(self.md)

    def test_team_log_has_no_profile_link(self):
        self.assertNotContains(self.client.get(f"/team-log/{self.emp.pk}/{self.today.isoformat()}/"),
                               f'href="/profile/{self.emp.pk}/"')

    def test_their_attendance_month_has_no_profile_link(self):
        r = self.client.get("/attendance/", {"p": self.emp.pk}, **HX)
        self.assertNotContains(r, f'href="/profile/{self.emp.pk}/"')

    def test_employees_get_no_such_link(self):
        self.client.force_login(self.emp)
        self.assertNotContains(self.client.get("/attendance/", {"p": self.emp.pk}, **HX), f'href="/profile/{self.emp.pk}/"')
