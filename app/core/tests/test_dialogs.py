"""A mistake in a dialog's form comes back into the dialog; success moves the page on."""
from django.test import TestCase

from core.models import Task, User
from core.tests.office import set_up_office

PW = "pw123456"
HX = {"HX-Request": "true"}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)

    def setUp(self):
        self.client.force_login(self.boss)

    def assert_only_the_form(self, r, *texts):
        self.assertEqual(r.status_code, 200)
        html = r.content.decode().strip()
        self.assertTrue(html.startswith("<form"), html[:80])
        self.assertNotIn("<dialog", html)
        for text in texts:
            self.assertIn(text, html)


class AddPerson(Base):
    def test_a_mistake_keeps_what_was_typed(self):
        r = self.client.post("/workspace/people/new/", {"name": "", "email": "s@x.example"}, headers=HX)
        self.assert_only_the_form(r, 'class="ferr"', 'value="s@x.example"', "hx-post")

    def test_success_shows_the_temporary_password_in_the_page(self):
        r = self.client.post("/workspace/people/new/", {"name": "Sadia Karim", "email": "s@x.example"}, headers=HX)
        self.assertContains(r, 'id="temp-pw"')
        self.assertNotContains(r, "<html")
        self.assertEqual(r["HX-Retarget"], "#main")
        self.assertEqual(r["Cache-Control"], "no-store")

    def test_without_htmx_it_is_still_a_page(self):
        r = self.client.post("/workspace/people/new/", {"name": "", "email": "s@x.example"})
        self.assertContains(r, "<html", status_code=400)


class NewTask(Base):
    def test_a_mistake_keeps_what_was_typed(self):
        r = self.client.post("/tasks/new/", {"title": "VAT return", "to": self.boss.pk, "due": "someday"}, headers=HX)
        self.assert_only_the_form(r, 'class="ferr"', 'value="VAT return"')

    def test_success_moves_the_page_on(self):
        r = self.client.post("/tasks/new/", {"title": "VAT return", "to": self.boss.pk, "due": "2099-01-01",
                                             "next": "/tasks/"}, headers=HX)
        self.assertTrue(Task.objects.filter(title="VAT return").exists())
        self.assertEqual((r.status_code, r["HX-Redirect"]), (204, "/tasks/"))


class ChangePassword(Base):
    def test_a_mistake_stays_in_the_form(self):
        r = self.client.post("/profile/password/", {"old_password": "no", "new_password1": "abcdefgh1",
                                                    "new_password2": "abcdefgh1"}, headers=HX)
        self.assert_only_the_form(r, "your current password")

    def test_success_goes_to_the_profile(self):
        r = self.client.post("/profile/password/", {"old_password": PW, "new_password1": "abcdefgh1",
                                                    "new_password2": "abcdefgh1"}, headers=HX)
        self.assertEqual((r.status_code, r["HX-Redirect"]), (204, "/profile/"))
