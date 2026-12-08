"""The page shell: the phone's bottom tab bar and top bar, and the keyboard shortcuts list."""
import re

from django.test import TestCase

from core.models import Task, User
from core.tests.office import set_up_office

PW = "pw123456"


def tab_bar(resp):
    m = re.search(r'<nav class="tabs"[^>]*>(.*?)</nav>', resp.content.decode(), re.S)
    assert m, "no tab bar on the page"
    return re.findall(r'<a href="([^"]+)"', m[1])


def top_bar(resp):
    m = re.search(r'<aside class="side"[^>]*>(.*?)</aside>', resp.content.decode(), re.S)
    assert m, "no sidebar on the page"
    return m[1]


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali",
                                           designation="Sales")


class TabBar(Base):
    def test_the_super_admin_who_logs_work_gets_five_tabs_without_workspace(self):
        self.client.force_login(self.boss)
        self.assertEqual(tab_bar(self.client.get("/my-day/")),
                         ["/my-day/", "/overview/", "/team-log/", "/tasks/", "/attendance/"])

    def test_admins_reach_workspace_from_the_top_bar(self):
        for who in (self.boss, self.md):
            with self.subTest(who.name):
                self.client.force_login(who)
                side = top_bar(self.client.get("/attendance/"))
                self.assertRegex(side, r'<a class="tbw" href="/workspace/"[^>]*aria-label="Workspace"')

    def test_employees_get_no_workspace_link(self):
        self.client.force_login(self.emp)
        r = self.client.get("/my-day/")
        self.assertEqual(tab_bar(r), ["/my-day/", "/my-tasks/", "/attendance/", "/leave/", "/updates/"])
        self.assertNotIn("/workspace/", r.content.decode())

    def test_admins_reach_leave_from_the_top_bar(self):
        """Their five tabs are full, so Leave sits beside Workspace, as Workspace does: everyone's leave."""
        for who in (self.boss, self.md):
            with self.subTest(who.name):
                self.client.force_login(who)
                self.assertRegex(top_bar(self.client.get("/attendance/")),
                                 r'<a class="tbw" href="/leave/team/"[^>]*aria-label="Leave"')


class ShortcutsList(Base):
    def test_every_signed_in_page_carries_the_list(self):
        self.client.force_login(self.emp)
        for url in ("/my-day/", "/my-tasks/", "/attendance/", "/updates/", "/profile/"):
            with self.subTest(url):
                r = self.client.get(url)
                self.assertContains(r, '<dialog class="modal keysd" id="keys"')
                self.assertContains(r, "Keyboard shortcuts")
                self.assertContains(r, "2:15p")  # the note on loosely typed times

    def test_new_entry_is_listed_only_for_people_who_log_work(self):
        self.client.force_login(self.emp)
        self.assertContains(self.client.get("/my-day/"), "<dd>New entry")
        self.client.force_login(self.md)
        r = self.client.get("/overview/")
        self.assertContains(r, 'id="keys"')
        self.assertNotContains(r, "<dd>New entry")

    def test_the_sign_in_page_has_none(self):
        self.assertNotContains(self.client.get("/sign-in/"), 'id="keys"')


class SidebarCounts(Base):
    def test_every_workspace_page_has_them(self):
        from core.rules import today
        for who in (self.boss, self.emp):
            Task.objects.create(title="Price list", assignee=who, created_by=self.md, due=today())
        self.client.force_login(self.boss)
        counts = lambda r: re.findall(r'<span class="bd">(\d+)</span>', top_bar(r))
        person = f"/workspace/people/{self.emp.pk}/"
        self.assertEqual(counts(self.client.get("/attendance/")), ["1", "2"])  # My tasks, Tasks
        for url in ("/workspace/", "/workspace/leave/", "/workspace/office/", "/workspace/stationery/", "/workspace/data/",
                    "/workspace/people/new/", person):
            with self.subTest(url):
                self.assertEqual(counts(self.client.get(url)), ["1", "2"])
        self.assertEqual(counts(self.client.post(f"{person}reset-password/")), ["1", "2"])
