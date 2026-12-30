"""Workspace: only the super admin manages people, roles and office settings. Every check uses the real URLs."""
from django.test import TestCase

from core.models import User
from core.tests.office import set_up_office

PW = "pw123456"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali",
                                           designation="Sales")

    def setUp(self):
        self.client.force_login(self.boss)


class Access(Base):
    def test_super_admin_opens_workspace(self):
        self.assertContains(self.client.get("/workspace/"), "Farhan Ali")

    def test_employees_get_not_found(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get("/workspace/").status_code, 404)

    def test_admins_read_the_people_only(self):
        """An admin's Workspace lists the active people, each linked to their profile, and nothing else."""
        User.objects.filter(pk=self.emp.pk).update(is_active=False)
        self.client.force_login(self.md)
        r = self.client.get("/workspace/")
        self.assertContains(r, f'href="/profile/{self.boss.pk}/"')
        self.assertNotContains(r, f'href="/profile/{self.emp.pk}/"')  # deactivated
        for absent in ("Add person", "Reset password", "Deactivate", "Office hours", "Holidays", "/workspace/settings/"):
            with self.subTest(absent):
                self.assertNotContains(r, absent)

    def test_each_tab_shows_its_own_settings(self):
        shows = {"/workspace/": "Reset password", "/workspace/leave/": "Add holiday", "/workspace/office/": "Office starts at",
                 "/workspace/stationery/": "Storekeeper", "/workspace/data/": "/export/work-log.csv"}
        for url in shows:
            html = self.client.get(url).content.decode()
            with self.subTest(url):
                self.assertIn(f'<a href="{url}" aria-current="page">', html)
                self.assertEqual([u for u, text in shows.items() if text in html], [url])

    def test_admins_have_the_people_and_leave_tabs_only(self):
        self.client.force_login(self.md)
        r = self.client.get("/workspace/leave/")
        self.assertContains(r, '<a href="/workspace/">People</a>')
        self.assertNotContains(r, "Add holiday")
        for url in ("/workspace/office/", "/workspace/stationery/", "/workspace/data/"):
            with self.subTest(url):
                self.assertNotContains(r, url)
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_saving_stays_on_the_tab(self):
        from core.models import Holiday
        post = lambda url, **data: self.client.post(f"/workspace/{url}/", data)
        self.assertRedirects(post("settings", grace="30"), "/workspace/office/")
        self.assertRedirects(post("stationery", storekeeper="", approver=""), "/workspace/stationery/")
        self.assertRedirects(post("holidays", day="2026-12-16", name="Victory Day"), "/workspace/leave/")
        year = working_day().year
        gone = post(f"holidays/{Holiday.objects.get().pk}/delete", year=year)
        self.assertRedirects(gone, f"/workspace/leave/?year={year}")
        refused = {"settings": ("office", {"grace": "-1"}), "extra-days": ("leave", {"day": "", "note": ""})}
        for url, (tab, data) in refused.items():
            with self.subTest(url):
                self.assertContains(post(url, **data), f'<a href="/workspace/{tab}/" aria-current="page">', status_code=400)


def temp_password(resp):
    import re
    m = re.search(r'id="temp-pw">([^<]+)<', resp.content.decode())
    assert m, "no temporary password on the page"
    return m[1]


class AddPerson(Base):
    def test_workspace_opens_it_as_a_dialog_that_posts_to_the_page(self):
        r = self.client.get("/workspace/")
        self.assertContains(r, '<dialog class="modal" id="addp"')
        self.assertContains(r, 'action="/workspace/people/new/"')

    def test_plain_admins_get_no_add_person_dialog(self):
        self.client.force_login(self.md)
        self.assertNotContains(self.client.get("/workspace/"), 'id="addp"')

    def add(self, **kw):
        data = {"name": "Sadia Karim", "email": "Sadia@X.example", "designation": "Warehouse", "logs_work": "1", **kw}
        return self.client.post("/workspace/people/new/", data)

    def test_new_person_must_choose_a_password_before_anything_else(self):
        pw = temp_password(self.add())
        self.client.logout()
        r = self.client.post("/sign-in/", {"username": "sadia@x.example", "password": pw})
        self.assertEqual(r.status_code, 302)
        for url in ("/", f"/my-day/", "/feed/"):
            with self.subTest(url=url):
                self.assertRedirects(self.client.get(url), "/set-password/", fetch_redirect_response=False)
        r = self.client.post("/set-password/", {"new_password1": "short", "new_password2": "short"})
        self.assertContains(r, "at least 8 characters", status_code=400)
        r = self.client.post("/set-password/", {"new_password1": "sadia-own-pw", "new_password2": "sadia-own-pw"})
        self.assertEqual(r.status_code, 302)
        self.assertEqual(self.client.get("/my-day/", follow=True).status_code, 200)
        self.client.logout()
        self.assertTrue(self.client.login(username="sadia@x.example", password="sadia-own-pw"))

    def test_email_must_be_unique(self):
        r = self.add(email="EMP@x.example")
        self.assertContains(r, "already", status_code=400)
        self.assertEqual(User.objects.filter(email="emp@x.example").count(), 1)


class Passwords(Base):
    def test_reset_gives_a_new_temporary_password_and_ends_their_sessions(self):
        other = self.client_class()
        other.force_login(self.emp)
        pw = temp_password(self.client.post(f"/workspace/people/{self.emp.pk}/reset-password/"))
        self.assertEqual(other.get("/my-day/").status_code, 302)  # signed out
        self.assertFalse(other.login(username="emp@x.example", password=PW))
        self.assertTrue(other.login(username="emp@x.example", password=pw))
        self.assertRedirects(other.get("/my-day/"), "/set-password/", fetch_redirect_response=False)


class Deactivate(Base):
    def test_deactivated_person_cannot_sign_in_and_keeps_their_history(self):
        from core import scope
        from core.models import Entry
        from core.rules import today
        e = Entry.objects.create(user=self.emp, day=today(), start=540, end=600, text="Old work")
        other = self.client_class()
        other.force_login(self.emp)
        self.client.post(f"/workspace/people/{self.emp.pk}/deactivate/")
        self.assertEqual(other.get("/my-day/").status_code, 302)
        self.assertFalse(other.login(username="emp@x.example", password=PW))
        self.assertTrue(scope.entries(self.md).filter(pk=e.pk).exists())
        self.assertContains(self.client.get("/workspace/"), "Deactivated")
        self.client.post(f"/workspace/people/{self.emp.pk}/reactivate/")
        self.assertTrue(other.login(username="emp@x.example", password=PW))

    def test_super_admin_cannot_deactivate_themselves(self):
        r = self.client.post(f"/workspace/people/{self.boss.pk}/deactivate/")
        self.assertEqual(r.status_code, 400)
        self.boss.refresh_from_db()
        self.assertTrue(self.boss.is_active)


class Details(Base):
    def test_edit_email_and_designation(self):
        self.client.post(f"/workspace/people/{self.emp.pk}/", {"email": " Farhan@X.example ", "designation": "Lead"})
        self.emp.refresh_from_db()
        self.assertEqual((self.emp.email, self.emp.designation), ("farhan@x.example", "Lead"))

    def test_email_taken_by_someone_else_is_refused(self):
        r = self.client.post(f"/workspace/people/{self.emp.pk}/", {"email": "md@x.example", "designation": ""})
        self.assertContains(r, "already", status_code=400)


class Roles(Base):
    def test_granting_admin_gives_the_admin_pages_and_removing_takes_them_away(self):
        c = self.client_class()
        c.force_login(self.emp)
        self.assertEqual(c.get("/overview/").status_code, 404)
        self.client.post(f"/workspace/people/{self.emp.pk}/role/", {"admin": "1"})
        self.assertEqual(c.get("/overview/").status_code, 200)
        self.client.post(f"/workspace/people/{self.emp.pk}/role/", {"admin": "0"})
        self.assertEqual(c.get("/overview/").status_code, 404)

    def test_logs_work_can_be_turned_on_for_an_admin(self):
        c = self.client_class()
        c.force_login(self.md)
        self.assertEqual(c.get("/my-day/", follow=True).status_code, 404)
        self.client.post(f"/workspace/people/{self.md.pk}/logs-work/", {"on": "1"})
        self.assertEqual(c.get("/my-day/", follow=True).status_code, 200)

    def test_super_admin_role_is_not_changed_by_grant_or_remove(self):
        self.assertEqual(self.client.post(f"/workspace/people/{self.boss.pk}/role/", {"admin": "0"}).status_code, 400)
        self.boss.refresh_from_db()
        self.assertTrue(self.boss.is_super_admin)

    def test_hand_over_leaves_exactly_one_super_admin(self):
        self.client.post(f"/workspace/people/{self.md.pk}/hand-over/")
        self.assertEqual(list(User.objects.filter(role=User.SUPER)), [self.md])
        self.boss.refresh_from_db()
        self.assertEqual(self.boss.role, User.ADMIN)
        self.assertNotContains(self.client.get("/workspace/"), "Add person")  # now an admin: People only

    def test_hand_over_only_to_an_active_admin(self):
        self.assertEqual(self.client.post(f"/workspace/people/{self.emp.pk}/hand-over/").status_code, 400)
        User.objects.filter(pk=self.md.pk).update(is_active=False)
        self.assertEqual(self.client.post(f"/workspace/people/{self.md.pk}/hand-over/").status_code, 400)
        self.assertEqual(list(User.objects.filter(role=User.SUPER)), [self.boss])


class Settings(Base):
    """Settings take effect at once in lock, late and absent."""

    def test_lock_rule_change_applies_straight_away(self):
        from datetime import timedelta
        from core import scope
        from core.rules import today
        old = today() - timedelta(days=20)
        self.client.post("/workspace/settings/", {"lock_days": "9999"})
        self.assertFalse(scope.is_locked(self.emp, old))
        self.client.post("/workspace/settings/", {"lock_days": "7"})
        self.assertTrue(scope.is_locked(self.emp, old))

    def test_office_start_and_grace_decide_late(self):
        from core import scope
        from core.models import Attendance
        day = working_day()
        Attendance.objects.create(user=self.emp, day=day, time_in=9 * 60 + 20)
        self.client.post("/workspace/settings/", {"office_start": "9:00 am", "grace": "15"})
        self.assertEqual(scope.day_status(self.emp, day), ("in", 20))
        self.client.post("/workspace/settings/", {"grace": "30"})
        self.assertEqual(scope.day_status(self.emp, day), ("in", None))

    def test_office_start_takes_any_minute_in_either_format(self):
        from core.models import Workspace
        for typed, minutes in (("9:07 am", 547), ("06:00", 360), ("14:23", 863), ("12:00 am", 0)):
            with self.subTest(typed=typed):
                self.client.post("/workspace/settings/", {"office_start": typed})
                self.assertEqual(Workspace.get().office_start, minutes)

    def test_an_early_office_start_survives_saving_in_24_hour_format(self):
        from core.models import Workspace
        self.client.post("/workspace/settings/", {"office_start": "06:30", "h12": "0"})
        self.assertContains(self.client.get("/workspace/office/"), 'value="06:30"')

    def test_time_format(self):
        from core.models import Workspace
        self.client.post("/workspace/settings/", {"h12": "0"})
        self.assertFalse(Workspace.get().h12)

    def test_values_outside_the_choices_are_refused(self):
        from core.models import Workspace
        for data in ({"lock_days": "5"}, {"grace": "-1"}, {"office_start": "abc"}, {"office_start": ""}, {"office_start": "25:00"}, {"h12": "2"}):
            with self.subTest(data=data):
                self.assertEqual(self.client.post("/workspace/settings/", data).status_code, 400)
        self.assertEqual(Workspace.get().lock_days, 7)


def working_day():
    """The most recent past working day (no holidays exist yet in these tests)."""
    from datetime import timedelta
    from core import rules
    d = rules.today() - timedelta(days=1)
    while rules.is_weekend(d):
        d -= timedelta(days=1)
    return d


class Holidays(Base):
    def test_date_fields_carry_the_offices_calendar_for_the_picker(self):
        self.client.post("/workspace/holidays/", {"day": "2026-12-16", "name": 'Victory "Day" <b>'})
        r = self.client.get("/workspace/holidays/")
        # the sample office: weeks from Sunday, Friday and Saturday off (as JavaScript numbers them)
        self.assertContains(r, 'data-dp data-today=')
        self.assertContains(r, 'data-first="0" data-weekend="5,6"')
        self.assertContains(r, 'data-holidays="{&quot;2026-12-16&quot;: &quot;Victory \\&quot;Day\\&quot; &lt;b&gt;&quot;}"')
        self.assertNotContains(r, "data-min=")  # a holiday may be any date

    def test_add_and_remove(self):
        from core.models import Holiday
        self.client.post("/workspace/holidays/", {"day": "2026-12-16", "name": "Victory Day"})
        self.assertContains(self.client.get("/workspace/leave/"), "Victory Day")
        r = self.client.post("/workspace/holidays/", {"day": "2026-12-16", "name": "Again"})
        self.assertContains(r, "already", status_code=400)
        h = Holiday.objects.get()
        self.client.post(f"/workspace/holidays/{h.pk}/delete/")
        self.assertFalse(Holiday.objects.exists())

    def test_holiday_is_like_a_weekend_nobody_late_or_absent(self):
        from core import scope
        from core.models import Attendance
        day = working_day()
        Attendance.objects.create(user=self.emp, day=day, time_in=11 * 60)
        self.assertEqual(scope.day_status(self.emp, day), ("in", 120))
        self.assertEqual(scope.day_status(self.md, day), ("absent", None))
        self.client.post("/workspace/holidays/", {"day": day.isoformat(), "name": "Eid"})
        self.assertEqual(scope.day_status(self.emp, day), ("holiday", None))
        self.assertEqual(scope.day_status(self.md, day), ("holiday", None))

    def test_holiday_never_counts_toward_the_working_day_lock(self):
        from datetime import date
        from core import rules
        wed, thu, sun = date(2026, 11, 25), date(2026, 11, 26), date(2026, 11, 29)
        worked = {thu, sun}
        self.assertTrue(rules.past_lock(wed, 1, worked, set(), sun))
        self.assertFalse(rules.past_lock(wed, 1, worked, {thu}, sun))


class EveryWorkspaceUrlIsNotFound(Base):
    """Employees and admins get "not found" for every Workspace action (admins may read the People list), and
    nothing changes."""

    def test_every_page_and_action(self):
        from core.models import Holiday, Workspace
        h = Holiday.objects.create(day="2026-12-16", name="Victory Day")
        pk = self.emp.pk
        urls = [("get", "/workspace/"), ("get", "/workspace/leave/"), ("get", "/workspace/office/"),
                ("get", "/workspace/stationery/"), ("get", "/workspace/data/"),
                ("get", "/workspace/people/new/"), ("post", "/workspace/people/new/"),
                ("get", f"/workspace/people/{pk}/"), ("post", f"/workspace/people/{pk}/")]
        urls += [("post", f"/workspace/people/{pk}/{a}/") for a in
                 ("reset-password", "deactivate", "reactivate", "role", "logs-work", "hand-over")]
        urls += [("post", "/workspace/settings/"), ("post", "/workspace/holidays/"),
                 ("post", f"/workspace/holidays/{h.pk}/delete/")]
        data = {"name": "X Y", "email": "x@x.example", "admin": "1", "on": "0", "lock_days": "9999",
                "day": "2026-12-17", "designation": "Boss"}
        for who in (self.emp, self.md):
            self.client.force_login(who)
            for method, url in urls:
                if who == self.md and url in ("/workspace/", "/workspace/leave/"):
                    continue  # admins read People and Leave; tested in Access
                with self.subTest(who=who.name, url=url, method=method):
                    self.assertEqual(getattr(self.client, method)(url, data).status_code, 404)
        self.assertEqual(User.objects.count(), 3)
        self.assertEqual(Workspace.get().lock_days, 7)
        self.assertEqual(list(Holiday.objects.values_list("name", flat=True)), ["Victory Day"])
        self.emp.refresh_from_db()
        self.assertEqual((self.emp.role, self.emp.designation, self.emp.is_active), (User.EMPLOYEE, "Sales", True))
        self.assertEqual(User.objects.get(role=User.SUPER), self.boss)


class SetupCommand(TestCase):
    """`manage.py superadmin create` on a new install, `manage.py superadmin reset` for a lost password."""

    def run_cmd(self, *args):
        from io import StringIO
        from django.core.management import call_command
        out = StringIO()
        call_command("superadmin", *args, stdout=out)
        return out.getvalue()

    def pw_from(self, out):
        import re
        return re.search(r"Temporary password: (\S+)", out)[1]

    def test_creates_the_first_super_admin_on_an_empty_database(self):
        out = self.run_cmd("create", "--email", "IT@X.example", "--name", "Walid Hasan")
        u = User.objects.get()
        self.assertEqual((u.email, u.role, u.must_change_password), ("it@x.example", User.SUPER, True))
        self.assertTrue(self.client.login(username="it@x.example", password=self.pw_from(out)))
        self.assertRedirects(self.client.get("/workspace/"), "/set-password/", fetch_redirect_response=False)

    def test_refuses_a_second_super_admin(self):
        from django.core.management import CommandError
        self.run_cmd("create", "--email", "it@x.example", "--name", "Walid Hasan")
        with self.assertRaises(CommandError):
            self.run_cmd("create", "--email", "other@x.example", "--name", "Other")
        self.assertEqual(User.objects.count(), 1)

    def test_reset_gives_the_super_admin_a_new_temporary_password(self):
        self.run_cmd("create", "--email", "it@x.example", "--name", "Walid Hasan")
        pw = self.pw_from(self.run_cmd("reset"))
        self.assertTrue(self.client.login(username="it@x.example", password=pw))

    def test_reset_without_a_super_admin_says_so(self):
        from django.core.management import CommandError
        with self.assertRaises(CommandError):
            self.run_cmd("reset")


class TimeFormat(Base):
    def test_24_hour_setting_changes_my_day(self):
        from core.models import Entry
        from core.rules import today
        Entry.objects.create(user=self.emp, day=today(), start=14 * 60, end=15 * 60 + 30, text="Supplier call")
        self.client.post("/workspace/settings/", {"h12": "0"})
        self.client.force_login(self.emp)
        html = self.client.get(f"/my-day/{today().isoformat()}/").content.decode()
        self.assertIn("15:30", html)
        self.assertNotIn("3:30 pm", html)
        self.assertIn('data-h12="0"', html)  # the time picker formats the same way


class FirstPasswordGate(Base):
    def test_htmx_actions_are_held_too(self):
        from core.models import Entry
        from core.rules import today
        User.objects.filter(pk=self.emp.pk).update(must_change_password=True)
        self.client.force_login(self.emp)
        r = self.client.post(f"/my-day/{today().isoformat()}/entries/", {"s": "9", "e": "10:00", "d": "x"},
                             HTTP_HX_REQUEST="true")
        self.assertEqual(r["HX-Redirect"], "/set-password/")
        self.assertFalse(Entry.objects.exists())
