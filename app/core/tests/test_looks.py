"""How an install and a person make the app their own: the office logo and each person's skin and accent colour."""
import json
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from PIL import Image

from core.models import Logo, User, Workspace
from core.tests.office import set_up_office

PW = "pw123456"


def picture(size=(600, 200), fmt="PNG", name="logo.png"):
    out = BytesIO()
    Image.new("RGBA" if fmt == "PNG" else "RGB", size, (40, 90, 160)).save(out, fmt)
    return SimpleUploadedFile(name, out.getvalue())


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.admin = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")


class OfficeLogo(Base):
    def upload(self, f):
        return self.client.post("/workspace/logo/", {"logo": f})

    def test_the_super_admin_uploads_it_and_everyone_sees_it_even_signed_out(self):
        self.client.force_login(self.boss)
        self.assertEqual(self.upload(picture()).status_code, 302)
        v = Workspace.get().logo_v
        page = self.client.get("/attendance/")
        self.assertContains(page, '<img class="logo" src="data:image/png;base64,')  # no fetch, so no flash
        self.assertNotContains(page, "/logo/?v=")
        self.client.logout()
        self.assertContains(self.client.get("/sign-in/"), f"/logo/?v={v}")
        r = self.client.get("/logo/")
        self.assertEqual((r.status_code, r["Content-Type"]), (200, "image/png"))
        self.assertEqual(Image.open(BytesIO(r.content)).size, (256, 85))  # smaller, same shape

    def test_a_new_logo_gets_a_new_address(self):
        self.client.force_login(self.boss)
        self.upload(picture())
        first = Workspace.get().logo_v
        self.upload(picture((100, 100)))
        self.assertNotEqual(Workspace.get().logo_v, first)

    def test_remove_brings_back_the_plain_mark(self):
        self.client.force_login(self.boss)
        self.upload(picture())
        self.client.post("/workspace/logo/remove/")
        self.assertFalse(Logo.objects.exists())
        self.assertEqual(self.client.get("/logo/").status_code, 404)
        self.assertContains(self.client.get("/attendance/"), '<a class="brand" href="/"><i></i>')

    def test_anything_but_a_picture_is_refused(self):
        self.client.force_login(self.boss)
        svg = SimpleUploadedFile("logo.svg", b'<svg xmlns="http://www.w3.org/2000/svg"/>')
        self.assertContains(self.upload(svg), "Choose a JPG, PNG or WebP picture", status_code=400)
        self.assertFalse(Logo.objects.exists())

    def test_nobody_else_changes_it(self):
        for who in (self.admin, self.emp):
            with self.subTest(who.name):
                self.client.force_login(who)
                self.assertEqual(self.upload(picture()).status_code, 404)
                self.assertEqual(self.client.post("/workspace/logo/remove/").status_code, 404)
        self.assertFalse(Logo.objects.exists())


class AccentColour(Base):
    def test_each_person_picks_their_own(self):
        self.client.force_login(self.emp)
        r = self.client.post("/profile/accent/", {"accent": "teal"}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 204)
        self.assertContains(self.client.get("/my-day/"), 'data-accent="teal"')
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/my-day/"), 'data-accent="indigo"')

    def test_a_colour_off_the_list_is_refused(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.post("/profile/accent/", {"accent": "red"}).status_code, 400)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.accent, "indigo")

    def test_only_your_own_profile_offers_it(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/profile/"), 'name="accent"')
        self.assertNotContains(self.client.get(f"/profile/{self.emp.pk}/"), 'name="accent"')


class Skin(Base):
    def pick(self, v, **kw):
        return self.client.post("/profile/skin/", {"skin": v}, **kw)

    def test_each_person_picks_their_own(self):
        self.client.force_login(self.emp)
        self.assertContains(self.client.get("/my-day/"), 'data-skin="standard"')
        r = self.pick("classic", HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 204)
        self.assertEqual(json.loads(r["HX-Trigger"])["accent"], {"v": "green"})
        self.assertContains(self.client.get("/my-day/"), 'data-skin="classic"')
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/my-day/"), 'data-skin="standard"')

    def test_choosing_a_password_stays_standard(self):
        User.objects.filter(pk=self.emp.pk).update(skin="colourful", must_change_password=True)
        self.client.force_login(User.objects.get(pk=self.emp.pk))
        self.assertNotContains(self.client.get("/set-password/"), "data-skin")

    def test_without_script_it_returns_to_the_profile(self):
        self.client.force_login(self.emp)
        self.assertRedirects(self.pick("colourful"), "/profile/")

    def test_standard_and_classic_each_keep_their_own_accent(self):
        self.client.force_login(self.emp)
        self.client.post("/profile/accent/", {"accent": "plum"})
        self.pick("classic")
        self.assertContains(self.client.get("/my-day/"), 'data-accent="green"')  # Classic starts green all the same
        self.client.post("/profile/accent/", {"accent": "blue"})
        self.assertContains(self.client.get("/my-day/"), 'data-accent="blue"')
        self.pick("standard")
        self.assertContains(self.client.get("/my-day/"), 'data-accent="plum"')

    def test_a_skin_off_the_list_is_refused(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.pick("dark").status_code, 400)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.skin, "standard")

    def test_only_your_own_profile_offers_it(self):
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/profile/"), 'name="skin"')
        self.assertNotContains(self.client.get(f"/profile/{self.emp.pk}/"), 'name="skin"')


class Palette(Base):
    def test_each_person_picks_their_own(self):
        self.client.force_login(self.emp)
        r = self.client.post("/profile/palette/", {"palette": "lagoon"}, HTTP_HX_REQUEST="true")
        self.assertEqual(r.status_code, 204)
        self.assertContains(self.client.get("/my-day/"), 'data-palette="lagoon"')
        self.client.force_login(self.boss)
        self.assertContains(self.client.get("/my-day/"), 'data-palette="nordic"')
        self.assertNotContains(self.client.get(f"/profile/{self.emp.pk}/"), 'name="palette"')

    def test_a_palette_off_the_list_is_refused(self):
        self.client.force_login(self.emp)
        self.assertEqual(self.client.post("/profile/palette/", {"palette": "neon"}).status_code, 400)
        self.emp.refresh_from_db()
        self.assertEqual(self.emp.palette, "nordic")


class Pickers(Base):
    def setUp(self):
        User.objects.filter(pk=self.emp.pk).update(designation="Sales and support")
        self.client.force_login(self.boss)

    def test_new_task_shows_designations_and_one_due_date(self):
        r = self.client.get("/tasks/new/")
        self.assertContains(r, "<em>Sales and support</em>")
        self.assertContains(r, 'type="date" name="due"')
        for gone in ("Next week", "In 2 weeks", "Pick a date"):
            self.assertNotContains(r, gone)

    def test_team_log_tabs_show_designations(self):
        r = self.client.get(f"/team-log/{self.emp.pk}/2026-11-30/")
        self.assertContains(r, "<small>Sales and support</small>")
