"""Tasks from start to finish, for admins and employees. Every check is a request to the real URLs."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from core import rules
from core.models import Activity, Entry, Task, User
from core.tests.office import set_up_office

PW = "pw123456"
HX = {"HTTP_HX_REQUEST": "true"}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")
        cls.other = User.objects.create_user(email="o@x.example", password=PW, name="Nadia Rahman")
        cls.today = rules.today()
        cls.week = cls.today + timedelta(days=7)

    def setUp(self):
        self.client.force_login(self.md)

    def assign(self, title="Quote for Rahim Textiles", to=None, due=None, **kw):
        return self.client.post("/tasks/new/", {"title": title, "to": (to or self.emp).pk,
                                                "due": (due or self.week).isoformat(), **kw})


class AdminRunsTasks(Base):
    def test_due_date_fields_start_the_calendar_today(self):
        self.assign()
        t = Task.objects.latest("pk")
        for url in ("/tasks/new/", f"/tasks/{t.pk}/?edit=due"):
            with self.subTest(url=url):
                self.assertContains(self.client.get(url), f'data-min="{self.today.isoformat()}"')

    def test_admin_creates_and_assigns_a_task(self):
        r = self.assign(brief="Sizes are in the email")
        t = Task.objects.get(title="Quote for Rahim Textiles")
        self.assertEqual((t.assignee, t.due, t.brief, t.status, t.progress), (self.emp, self.week,
                                                                             "Sizes are in the email", "todo", 0))
        self.assertFalse(t.self_added)
        self.assertEqual(r.status_code, 302)
        a = Activity.objects.get(task=t)
        self.assertEqual((a.actor, a.subject, a.kind), (self.md, self.emp, Activity.TASK))
        self.assertEqual(a.wording(self.md), f"assigned {t.code} Quote for Rahim Textiles to Farhan Ali")
        self.assertEqual(a.wording(self.emp), f"assigned {t.code} Quote for Rahim Textiles to you")

    def test_admin_edits_and_reassigns_any_task(self):
        self.assign()
        t = Task.objects.get()
        for field, v in [("title", "Quote for Rahim Textiles, 400 units"), ("brief", "Use the new price list"),
                         ("due", (self.today + timedelta(days=3)).isoformat()), ("assignee", self.other.pk)]:
            with self.subTest(field=field):
                r = self.client.post(f"/tasks/{t.pk}/{field}/", {"v": v}, **HX)
                self.assertEqual(r.status_code, 200)
        t.refresh_from_db()
        self.assertEqual((t.title, t.brief, t.due, t.assignee), ("Quote for Rahim Textiles, 400 units",
                                                                "Use the new price list",
                                                                self.today + timedelta(days=3), self.other))
        moved = Activity.objects.filter(task=t).first()  # newest first
        self.assertEqual((moved.subject, moved.wording(self.md)), (self.other, f"reassigned {t.code} to Nadia Rahman"))

    def test_cannot_reassign_to_someone_who_does_not_log_work(self):
        self.assign()
        t = Task.objects.get()
        self.assertEqual(self.client.post(f"/tasks/{t.pk}/assignee/", {"v": self.md.pk}).status_code, 404)

    def test_status_and_progress(self):
        self.assign()
        t = Task.objects.get()
        self.client.post(f"/tasks/{t.pk}/progress/", {"v": "40"}, **HX)
        t.refresh_from_db()
        self.assertEqual((t.progress, t.status), (40, "doing"))  # work started
        self.client.post(f"/tasks/{t.pk}/status/", {"v": "done"}, **HX)
        t.refresh_from_db()
        self.assertEqual((t.status, t.progress, t.done_on), ("done", 100, self.today))
        self.client.post(f"/tasks/{t.pk}/status/", {"v": "doing"}, **HX)
        t.refresh_from_db()
        self.assertIsNone(t.done_on)
        for bad in ("101", "-5", "lots"):
            self.assertEqual(self.client.post(f"/tasks/{t.pk}/progress/", {"v": bad}).status_code, 400)
        self.assertEqual(self.client.post(f"/tasks/{t.pk}/status/", {"v": "maybe"}).status_code, 400)

    def test_empty_title_is_refused_and_kept(self):
        self.assign()
        t = Task.objects.get()
        r = self.client.post(f"/tasks/{t.pk}/title/", {"v": "  "}, **HX)
        self.assertContains(r, "Give the task a title.")
        t.refresh_from_db()
        self.assertEqual(t.title, "Quote for Rahim Textiles")


class EmployeeOnAssignedTask(Base):
    def setUp(self):
        self.client.force_login(self.md)
        self.assign()
        self.t = Task.objects.get()
        self.client.force_login(self.emp)

    def test_changes_status_and_progress_only(self):
        self.assertEqual(self.client.post(f"/tasks/{self.t.pk}/status/", {"v": "blocked"}, **HX).status_code, 200)
        self.assertEqual(self.client.post(f"/tasks/{self.t.pk}/progress/", {"v": "30"}, **HX).status_code, 200)
        for field, v in [("title", "Mine now"), ("brief", "x"), ("due", self.today.isoformat()),
                         ("assignee", self.emp.pk)]:
            with self.subTest(field=field):
                self.assertEqual(self.client.post(f"/tasks/{self.t.pk}/{field}/", {"v": v}).status_code, 404)
        self.assertEqual(self.client.post(f"/tasks/{self.t.pk}/delete/").status_code, 404)
        self.t.refresh_from_db()
        self.assertEqual((self.t.title, self.t.status, self.t.progress, self.t.due),
                         ("Quote for Rahim Textiles", "blocked", 30, self.week))

    def test_task_page_offers_only_status_and_progress(self):
        html = self.client.get(f"/tasks/{self.t.pk}/").content.decode()
        self.assertIn("Quote for Rahim Textiles", html)
        self.assertNotIn("?edit=", html)
        self.assertNotIn("Delete task", html)
        self.assertIn('name="v" type="range"', html)

    def test_marking_blocked_reaches_admins_as_an_update(self):
        self.client.post(f"/tasks/{self.t.pk}/status/", {"v": "blocked"}, **HX)
        self.client.force_login(self.md)
        html = self.client.get("/feed/?tab=up").content.decode()
        self.assertIn(f"marked <span class=\"tid\"", html)
        self.assertIn("as blocked", html)


class SelfAdded(Base):
    def setUp(self):
        self.client.force_login(self.emp)

    def test_employee_adds_edits_and_deletes_their_own_task(self):
        r = self.client.post("/tasks/new/", {"title": "Call back Dhaka Home Decor", "due": self.week.isoformat()})
        self.assertRedirects(r, "/my-tasks/", fetch_redirect_response=False)
        t = Task.objects.get()
        self.assertEqual((t.assignee, t.self_added), (self.emp, True))
        for field, v in [("title", "Call back Dhaka Home Decor today"), ("brief", "Ask about the sofa order"),
                         ("due", self.today.isoformat())]:
            self.assertEqual(self.client.post(f"/tasks/{t.pk}/{field}/", {"v": v}, **HX).status_code, 200)
        self.assertEqual(self.client.post(f"/tasks/{t.pk}/assignee/", {"v": self.other.pk}).status_code, 404)
        t.refresh_from_db()
        self.assertEqual((t.title, t.due, t.assignee), ("Call back Dhaka Home Decor today", self.today, self.emp))
        self.client.post(f"/tasks/{t.pk}/delete/")
        self.assertFalse(Task.objects.exists())

    def test_cannot_give_a_task_to_someone_else(self):
        r = self.client.post("/tasks/new/", {"title": "For Nadia", "to": self.other.pk, "due": self.week.isoformat()})
        self.assertEqual(r.status_code, 404)
        self.assertFalse(Task.objects.exists())

    def test_admins_see_it_tagged_self_added_and_get_an_update(self):
        self.client.post("/tasks/new/", {"title": "Call back Dhaka Home Decor", "due": self.week.isoformat()})
        t = Task.objects.get()
        self.client.force_login(self.md)
        self.assertContains(self.client.get(f"/tasks/{t.pk}/"), "Self-added")
        self.assertContains(self.client.get("/tasks/?f=all"), "Self-added")
        self.assertContains(self.client.get("/feed/?tab=up"), "added <span class=\"tid\"")

    def test_due_date_in_the_past_is_refused(self):
        r = self.client.post("/tasks/new/", {"title": "Late", "due": (self.today - timedelta(days=1)).isoformat()})
        self.assertContains(r, "Pick a due date from today on.", status_code=400)


class Privacy(Base):
    """An employee never sees or changes another person's tasks; to them those tasks don't exist."""

    def setUp(self):
        self.client.force_login(self.md)
        self.assign(to=self.other, title="Onboard new delivery partner")
        self.theirs = Task.objects.get()
        self.client.post(f"/tasks/{self.theirs.pk}/comments/", {"t": "Any news from them?"})
        self.client.force_login(self.emp)

    def test_another_persons_task_is_not_found_everywhere(self):
        pk = self.theirs.pk
        c = self.theirs.comments.get()
        for method, url in [("get", f"/tasks/{pk}/"), ("get", f"/tasks/{pk}/?edit=title"),
                            ("post", f"/tasks/{pk}/status/"), ("post", f"/tasks/{pk}/progress/"),
                            ("post", f"/tasks/{pk}/title/"), ("post", f"/tasks/{pk}/assignee/"),
                            ("post", f"/tasks/{pk}/delete/"), ("post", f"/tasks/{pk}/comments/"),
                            ("post", f"/task-comments/{c.pk}/edit/"), ("post", f"/task-comments/{c.pk}/delete/")]:
            with self.subTest(url=url):
                r = getattr(self.client, method)(url, {"v": "done", "t": "mine"})
                self.assertEqual(r.status_code, 404)
                self.assertNotIn("Onboard new delivery partner", r.content.decode())
        self.theirs.refresh_from_db()
        self.assertEqual((self.theirs.status, self.theirs.assignee), ("todo", self.other))
        self.assertEqual(self.theirs.comments.count(), 1)

    def test_lists_show_only_my_tasks(self):
        self.assertNotContains(self.client.get("/my-tasks/"), "Onboard new delivery partner")
        self.assertEqual(self.client.get("/tasks/").status_code, 404)

    def test_csv_export_is_not_found(self):
        for url in ("/export/work-log.csv", "/export/tasks.csv"):
            self.assertEqual(self.client.get(url).status_code, 404)

    def test_entry_links_only_to_a_task_assigned_to_its_author(self):
        mine = Task.objects.create(title="Mine", assignee=self.emp, created_by=self.md, due=self.week)
        day = f"/my-day/{self.today.isoformat()}/entries/"
        self.client.post(day, {"s": "9:00", "e": "9:30", "d": "Sneaky", "k": self.theirs.pk})
        self.client.post(day, {"s": "9:30", "e": "10:00", "d": "Honest", "k": mine.pk})
        self.assertIsNone(Entry.objects.get(text="Sneaky").task)
        self.assertEqual(Entry.objects.get(text="Honest").task, mine)


class DeletingAndTalking(Base):
    def test_deleting_a_task_keeps_the_time_logged_against_it(self):
        self.assign()
        t = Task.objects.get()
        e = Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="Drafted the quote", task=t)
        r = self.client.post(f"/tasks/{t.pk}/delete/", **HX)
        self.assertEqual(r["HX-Redirect"], "/tasks/")
        self.assertFalse(Task.objects.exists())
        e.refresh_from_db()
        self.assertEqual((e.text, e.minutes, e.task), ("Drafted the quote", 60, None))
        self.assertEqual(Activity.objects.first().text, f"deleted {t.code} Quote for Rahim Textiles")

    def test_comments_only_the_author_changes_and_the_assignee_hears_of_them(self):
        self.assign()
        t = Task.objects.get()
        self.client.post(f"/tasks/{t.pk}/comments/", {"t": "Use the new price list"}, **HX)
        c = t.comments.get()
        self.client.force_login(self.emp)
        self.assertContains(self.client.get("/feed/?tab=up"), "commented on <span class=\"tid\"")
        self.client.post(f"/tasks/{t.pk}/comments/", {"t": "Will do, sending it today"}, **HX)
        self.assertEqual(self.client.post(f"/task-comments/{c.pk}/edit/", {"t": "x"}).status_code, 404)
        self.assertEqual(self.client.post(f"/task-comments/{c.pk}/delete/").status_code, 404)
        mine = t.comments.get(author=self.emp)
        self.client.post(f"/task-comments/{mine.pk}/edit/", {"t": "Will do, sending it tomorrow"}, **HX)
        mine.refresh_from_db()
        self.assertEqual(mine.text, "Will do, sending it tomorrow")
        self.assertIsNotNone(mine.edited)
        self.assertContains(self.client.get(f"/tasks/{t.pk}/"), "edited")
        self.client.post(f"/task-comments/{mine.pk}/delete/", **HX)
        self.assertEqual(list(t.comments.values_list("text", flat=True)), ["Use the new price list"])
        self.client.force_login(self.md)
        self.assertContains(self.client.get("/feed/?tab=up"), "Farhan")  # the employee's comment is an Update


class CsvExport(Base):
    def read(self, url):
        import csv
        import io
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r["Content-Type"])
        self.assertIn("attachment", r["Content-Disposition"])
        body = r.content
        self.assertTrue(body.startswith(b"\xef\xbb\xbf"))  # UTF-8 mark: spreadsheets then read Bangla correctly
        return list(csv.reader(io.StringIO(body.decode("utf-8-sig"))))

    def test_work_log_includes_bangla_and_deactivated_people(self):
        self.assign()
        t = Task.objects.get()
        Entry.objects.create(user=self.emp, day=self.today, start=540, end=615, text="গ্রাহকের সাথে কথা, \"urgent\"", task=t)
        Entry.objects.create(user=self.other, day=self.today, start=600, end=630, text="=HYPERLINK(\"x\")")
        Entry.all_objects.create(user=self.other, day=self.today, start=700, end=730, text="Deleted one",
                                 deleted_at="2026-01-01T00:00Z")
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        rows = self.read("/export/work-log.csv")
        self.assertEqual(rows[0], ["Date", "Person", "Email", "Start", "End", "Minutes", "What", "Task", "Task title"])
        self.assertIn([self.today.isoformat(), "Farhan Ali", "emp@x.example", "09:00", "10:15", "75",
                       "গ্রাহকের সাথে কথা, \"urgent\"", t.code, "Quote for Rahim Textiles"], rows)
        self.assertIn("'=HYPERLINK(\"x\")", [r[6] for r in rows])  # a spreadsheet must not run it
        self.assertNotIn("Deleted one", str(rows))

    def test_tasks_include_done_ones_and_time_logged(self):
        self.assign()
        t = Task.objects.get()
        tasks_done = self.client.post(f"/tasks/{t.pk}/status/", {"v": "done"})
        self.assertEqual(tasks_done.status_code, 302)
        Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="a", task=t)
        Entry.objects.create(user=self.emp, day=self.today, start=570, end=630, text="b", task=t)  # overlaps: once
        rows = self.read("/export/tasks.csv")
        self.assertEqual(rows[0], ["Task", "Title", "Assigned to", "Status", "Progress", "Logged minutes", "Due",
                                   "Done on", "Created", "Created by", "Self-added", "Brief"])
        self.assertEqual(rows[1], [t.code, "Quote for Rahim Textiles", "Farhan Ali", "Done", "100", "90",
                                   self.week.isoformat(), self.today.isoformat(), timezone.localdate(t.created).isoformat(),
                                   "Kamal Uddin", "No", ""])


class AroundTheApp(Base):
    def test_a_task_update_opens_the_task(self):
        self.assign()
        t = Task.objects.get()
        a = Activity.objects.get(task=t)
        self.client.force_login(self.emp)
        self.assertContains(self.client.get("/feed/?tab=up"), f'href="/feed/{a.pk}/"')
        self.assertRedirects(self.client.get(f"/feed/{a.pk}/"), f"/tasks/{t.pk}/", fetch_redirect_response=False)
        self.assertTrue(a.read_by.filter(pk=self.emp.pk).exists())

    def test_after_a_reassign_the_old_assignee_cannot_follow_their_feed_to_it(self):
        self.client.force_login(self.emp)
        self.client.post("/tasks/new/", {"title": "Mine first", "due": self.week.isoformat()})
        t = Task.objects.get()
        added = Activity.objects.get(task=t)
        self.client.force_login(self.md)
        self.client.post(f"/tasks/{t.pk}/assignee/", {"v": self.other.pk})
        self.client.force_login(self.emp)
        self.assertNotContains(self.client.get("/feed/?tab=all"), f'href="/feed/{added.pk}/"')
        self.assertEqual(self.client.get(f"/feed/{added.pk}/").status_code, 404)

    def test_overview_lists_open_tasks_with_open_overdue_and_blocked_tabs(self):
        self.assign(title="Due soon")
        self.assign(title="Long overdue")
        Task.objects.filter(title="Long overdue").update(due=self.today - timedelta(days=3))
        self.assign(title="Finished")
        Task.objects.filter(title="Finished").update(status="done")
        html = self.client.get("/overview/").content.decode()
        self.assertIn('role="tablist" aria-label="Open tasks"', html)
        self.assertRegex(html, r'id="ot-open" aria-selected="true"[^>]*>Open tasks<em>2</em>')
        self.assertRegex(html, r'id="ot-overdue"[^>]*>Overdue<em class="late">1</em>')
        self.assertRegex(html, r'id="ot-blocked"[^>]*>Blocked<em>0</em>')
        self.assertIn("Long overdue", html)
        self.assertNotIn("Finished", html)

    def test_overview_task_tabs_show_only_overdue_or_blocked_tasks(self):
        self.assign(title="Due soon")
        self.assign(title="Long overdue")
        Task.objects.filter(title="Long overdue").update(due=self.today - timedelta(days=3))
        self.assign(title="Waiting on supplier")
        Task.objects.filter(title="Waiting on supplier").update(status="blocked")
        html = self.client.get("/overview/tasks/?t=overdue").content.decode()
        self.assertIn("Long overdue", html)
        self.assertNotIn("Due soon", html)
        self.assertNotIn("Waiting on supplier", html)
        self.assertRegex(html, r'id="ot-overdue" aria-selected="true"')
        html = self.client.get("/overview/tasks/?t=blocked").content.decode()
        self.assertIn("Waiting on supplier", html)
        self.assertNotIn("Long overdue", html)
        self.assertIn('href="/tasks/?s=blocked"', html)
        Task.objects.filter(title="Waiting on supplier").update(status="doing")
        self.assertContains(self.client.get("/overview/tasks/?t=blocked"), "Nothing blocked.")
        self.assertContains(self.client.get("/overview/tasks/?t=nonsense"), 'id="ot-open" aria-selected="true"')

    def test_overview_task_tabs_are_for_admins_only(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get("/overview/tasks/").status_code, 404)

    def test_nav_has_tasks_for_admins_and_my_tasks_for_people_who_log_work(self):
        self.assertContains(self.client.get("/overview/"), 'href="/tasks/"')
        self.client.force_login(self.emp)
        html = self.client.get("/my-tasks/").content.decode()
        self.assertIn('href="/my-tasks/" aria-current="page"', html)
        self.assertNotIn('href="/tasks/"', html)

    def test_editing_an_entry_keeps_its_task_after_a_reassign(self):
        self.client.force_login(self.md)
        self.assign()
        t = Task.objects.get()
        e = Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="Drafted", task=t)
        self.client.post(f"/tasks/{t.pk}/assignee/", {"v": self.other.pk})
        self.client.force_login(self.emp)
        self.assertContains(self.client.get(f"/entries/{e.pk}/edit/"), f'<option value="{t.pk}"')
        self.client.post(f"/entries/{e.pk}/save/", {"s": "9:00", "e": "10:30", "d": "Drafted", "k": t.pk})
        e.refresh_from_db()
        self.assertEqual((e.end, e.task), (630, t))


class EdgeCases(Base):
    def setUp(self):
        super().setUp()
        self.assign()
        self.t = Task.objects.get()

    def test_saving_a_deactivated_assignee_unchanged_is_not_an_error(self):
        User.objects.filter(pk=self.emp.pk).update(is_active=False)
        self.assertEqual(self.client.post(f"/tasks/{self.t.pk}/assignee/", {"v": self.emp.pk}, **HX).status_code, 200)

    def test_a_huge_number_in_the_search_is_just_no_match(self):
        self.assertContains(self.client.get("/tasks/?q=99999999999999999999999"), "No tasks match.")

    def test_a_due_date_moved_into_the_past_is_refused(self):
        r = self.client.post(f"/tasks/{self.t.pk}/due/", {"v": (self.today - timedelta(days=1)).isoformat()}, **HX)
        self.assertContains(r, "Pick a due date from today on.")
        self.t.refresh_from_db()
        self.assertEqual(self.t.due, self.week)

    def test_lowering_progress_on_a_done_task_reopens_it(self):
        self.client.post(f"/tasks/{self.t.pk}/status/", {"v": "done"})
        self.client.post(f"/tasks/{self.t.pk}/progress/", {"v": "80"})
        self.t.refresh_from_db()
        self.assertEqual((self.t.status, self.t.progress, self.t.done_on), ("doing", 80, None))


class ReassignedConversation(Base):
    """The conversation is the task's progress, so it moves with the task: a new assignee reads every comment
    on it, the previous assignee's included. Their logged time stays private."""

    def test_new_assignee_reads_the_whole_conversation_but_not_the_old_time(self):
        self.assign()
        t = Task.objects.get()
        Entry.objects.create(user=self.emp, day=self.today, start=540, end=600, text="Called the supplier", task=t)
        self.client.force_login(self.emp)
        self.client.post(f"/tasks/{t.pk}/comments/", {"t": "Sizes are in the shared folder"})
        self.client.force_login(self.md)
        self.client.post(f"/tasks/{t.pk}/assignee/", {"v": self.other.pk})
        self.client.force_login(self.other)
        html = self.client.get(f"/tasks/{t.pk}/").content.decode()
        self.assertIn("Sizes are in the shared folder", html)
        self.assertNotIn("Called the supplier", html)
