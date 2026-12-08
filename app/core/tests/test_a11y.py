"""Markup that screen readers depend on."""
import re

from django.test import TestCase

from core.models import User
from core.tests.office import set_up_office


class Markup(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password="pw123456", name="Walid Hasan",
                                            role=User.SUPER)

    def setUp(self):
        self.client.force_login(self.boss)

    def test_every_field_that_opens_a_picker_is_a_combobox(self):
        for url in ("/my-day/", "/workspace/office/"):
            with self.subTest(url):
                fields = re.findall(r'<input class="tin"[^>]*>', self.client.get(url, follow=True).content.decode())
                self.assertTrue(fields)
                for f in fields:
                    self.assertIn('role="combobox"', f)

    def test_the_overview_task_tab_list_holds_only_tabs(self):
        html = self.client.get("/overview/").content.decode()
        tabs = re.search(r'<div role="tablist" aria-label="Open tasks">(.*?)</div>', html, re.S)[1]
        self.assertIn('role="tab"', tabs)
        self.assertNotIn("<a ", tabs)
        self.assertIn(">All tasks</a>", html)
