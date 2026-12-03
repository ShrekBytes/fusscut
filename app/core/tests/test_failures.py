"""What people see when something goes wrong: signed out mid-page, a wrong address, a stale or broken page."""
from django.template.loader import render_to_string
from django.test import Client, SimpleTestCase, TestCase

from core import rules
from core.models import Entry, User
from core.tests.office import set_up_office

PW = "pw123456"


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")


class SignedOutMidPage(Base):
    def test_an_in_page_request_moves_the_whole_page_to_sign_in_and_back(self):
        r = self.client.get("/my-day/2026-01-04/", headers={
            "HX-Request": "true", "HX-Current-URL": "http://testserver/tasks/?s=all&q=vat"})
        self.assertEqual(r.status_code, 204)
        self.assertEqual(r["HX-Redirect"], "/sign-in/?next=/tasks/%3Fs%3Dall%26q%3Dvat")

    def test_an_ordinary_request_is_redirected_as_before(self):
        self.assertRedirects(self.client.get("/tasks/"), "/sign-in/?next=/tasks/", fetch_redirect_response=False)

    def test_back_and_forward_is_redirected_as_before(self):
        r = self.client.get("/tasks/", headers={"HX-Request": "true", "HX-History-Restore-Request": "true"})
        self.assertEqual(r.status_code, 302)


class ErrorPages(Base):
    def test_a_wrong_address_gets_the_apps_own_page_with_a_way_back(self):
        self.client.force_login(self.emp)
        r = self.client.get("/tasks/99999/")
        for text in ("Page not found", 'href="/"', "css/app.css"):
            self.assertContains(r, text, status_code=404)

    def test_a_stale_form_gets_the_apps_own_page(self):
        r = Client(enforce_csrf_checks=True).post("/sign-in/", {"username": "emp@x.example", "password": PW})
        self.assertContains(r, "This page is out of date", status_code=403)

    def test_an_office_without_a_logo_still_has_a_tab_icon(self):
        self.assertContains(self.client.get("/sign-in/"), "favicon.svg")

    def test_sign_in_is_not_the_danger_button(self):
        self.assertContains(self.client.get("/sign-in/"), '<button class="btn">Sign in</button>')


class ServerError(SimpleTestCase):
    def test_the_page_needs_nothing_from_the_request(self):
        self.assertIn("Something went wrong", render_to_string("500.html"))


class TimeBreakdown(Base):
    def test_a_bar_never_outgrows_its_card_when_work_overlaps(self):
        for text in ("Calls", "Emails"):
            Entry.objects.create(user=self.emp, day=rules.today(), start=600, end=660, text=text)
        self.client.force_login(self.emp)
        r = self.client.get(f"/my-day/{rules.today().isoformat()}/")
        self.assertContains(r, '<i style="width:100.0%"></i>')
