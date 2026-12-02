"""Profile: each person's own page; admins read anyone's. Every check uses the real URLs."""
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
                                           designation="Sales", phone="01711 000111",
                                           emergency_name="Rina Ali", emergency_phone="01811 222333")
        cls.other = User.objects.create_user(email="nadia@x.example", password=PW, name="Nadia Rahman",
                                             phone="01999 444555", emergency_name="Sami Rahman",
                                             emergency_phone="01555 666777")

    def setUp(self):
        self.client.force_login(self.emp)


class Opening(Base):
    def test_own_profile_shows_every_field(self):
        r = self.client.get("/profile/")
        for text in ("Farhan Ali", "Sales", "emp@x.example", "01711 000111", "Rina Ali", "01811 222333", "Sign out",
                     "Change password"):
            self.assertContains(r, text)

    def test_change_password_opens_as_a_dialog_on_your_own_profile_only(self):
        self.assertContains(self.client.get("/profile/"), '<dialog class="modal" id="pwd"')
        self.client.force_login(self.boss)
        self.assertNotContains(self.client.get(f"/profile/{self.emp.pk}/"), 'id="pwd"')

    def test_admins_open_anyones_profile(self):
        for who in (self.md, self.boss):
            self.client.force_login(who)
            with self.subTest(who=who.name):
                r = self.client.get(f"/profile/{self.emp.pk}/")
                self.assertContains(r, "01711 000111")
                self.assertContains(r, "Rina Ali")

    def test_an_employee_gets_not_found_for_another_persons_profile(self):
        self.assertEqual(self.client.get(f"/profile/{self.other.pk}/").status_code, 404)
        self.assertEqual(self.client.get(f"/profile/{self.emp.pk}/").status_code, 200)

    def test_admin_who_does_not_log_work_has_a_profile(self):
        self.client.force_login(self.md)
        self.assertContains(self.client.get("/profile/"), "Kamal Uddin")


class EditingYourOwn(Base):
    def save(self, field, pk=None, **data):
        return self.client.post(f"/profile/{pk or self.emp.pk}/{field}/", data)

    def test_change_name_phone_and_emergency_contact(self):
        self.assertRedirects(self.save("name", v="Farhan Ahmed Ali"), "/profile/", fetch_redirect_response=False)
        self.save("phone", v="+880 1711-999888")
        self.save("emergency", v="Mita Ali", v2="01822 333444")
        r = self.client.get("/profile/")
        for text in ("Farhan Ahmed Ali", "+880 1711-999888", "Mita Ali", "01822 333444"):
            self.assertContains(r, text)

    def test_pencil_opens_the_field_with_save_and_cancel(self):
        r = self.client.get("/profile/?edit=phone")
        self.assertContains(r, 'value="01711 000111"')
        self.assertContains(r, "Save")
        self.assertContains(r, "Cancel")

    def test_emergency_contact_is_optional_and_cleared_together(self):
        self.save("emergency", v="", v2="")
        self.assertNotContains(self.client.get("/profile/"), "Rina Ali")
        r = self.save("emergency", v="Mita Ali", v2="")
        self.assertContains(r, "Add both a name and a phone number", status_code=400)

    def test_bad_values_are_refused_with_the_reason(self):
        self.assertContains(self.save("name", v="  "), "Add your name", status_code=400)
        self.assertContains(self.save("phone", v="call me"), "read that phone number", status_code=400)
        self.assertContains(self.client.get("/profile/"), "Farhan Ali")

    def test_email_and_designation_are_not_yours_to_change(self):
        for field in ("email", "designation"):
            with self.subTest(field=field):
                self.assertEqual(self.save(field, v="x@x.example").status_code, 404)
        self.assertNotContains(self.client.get("/profile/"), "?edit=email")
        self.assertContains(self.client.get("/profile/"), "emp@x.example")

    def test_nobody_changes_another_persons_own_fields(self):
        for who in (self.emp, self.md, self.boss):
            self.client.force_login(who)
            for field in ("name", "phone", "emergency"):
                with self.subTest(who=who.name, field=field):
                    self.assertEqual(self.save(field, pk=self.other.pk, v="Hacked", v2="0123456").status_code, 404)
        self.other.refresh_from_db()
        self.assertEqual(self.other.name, "Nadia Rahman")


class SuperAdminFields(Base):
    def setUp(self):
        self.client.force_login(self.boss)

    def test_super_admin_changes_email_and_designation_including_their_own(self):
        for p in (self.emp, self.boss):
            with self.subTest(who=p.name):
                self.client.post(f"/profile/{p.pk}/email/", {"v": f"New.{p.pk}@X.example"})
                self.client.post(f"/profile/{p.pk}/designation/", {"v": "Head of things"})
                p.refresh_from_db()
                self.assertEqual((p.email, p.designation), (f"new.{p.pk}@x.example", "Head of things"))

    def test_an_email_someone_else_uses_is_refused(self):
        r = self.client.post(f"/profile/{self.emp.pk}/email/", {"v": "nadia@x.example"})
        self.assertContains(r, "Someone already signs in with that email", status_code=400)

    def test_an_admin_cannot(self):
        self.client.force_login(self.md)
        for field in ("email", "designation"):
            with self.subTest(field=field):
                self.assertEqual(self.client.post(f"/profile/{self.md.pk}/{field}/", {"v": "a@b.example"}).status_code,
                                 404)


def image(fmt="JPEG", size=(600, 300), mode="RGB", exif=True, name=None):
    """A picture as an upload, by default a wide JPEG carrying camera and GPS data."""
    from io import BytesIO

    from django.core.files.uploadedfile import SimpleUploadedFile
    from PIL import Image

    im = Image.new(mode, size, (200, 40, 40, 128) if mode == "RGBA" else (200, 40, 40))
    buf, kw = BytesIO(), {}
    if exif:
        ex = Image.Exif()
        ex[0x010F] = "PhoneMaker"  # camera make
        ex[0x8825] = {1: "N", 2: (23.0, 48.0, 0.0)}  # GPS latitude
        kw["exif"] = ex.tobytes()
    im.save(buf, fmt, **kw)
    ext = {"JPEG": "jpg", "PNG": "png", "WEBP": "webp", "GIF": "gif"}[fmt]
    return SimpleUploadedFile(name or f"me.{ext}", buf.getvalue(), content_type=f"image/{ext}")


def served(resp):
    from io import BytesIO

    from PIL import Image
    return Image.open(BytesIO(b"".join(resp.streaming_content) if resp.streaming else resp.content))


class Photos(Base):
    def upload(self, f):
        return self.client.post("/profile/photo/", {"photo": f})

    def test_upload_comes_back_as_a_small_square_without_camera_data(self):
        self.assertRedirects(self.upload(image()), "/profile/", fetch_redirect_response=False)
        r = self.client.get(f"/profile/{self.emp.pk}/photo/")
        self.assertEqual(r["Content-Type"], "image/jpeg")
        im = served(r)
        self.assertEqual(im.format, "JPEG")
        self.assertEqual(im.size[0], im.size[1])
        self.assertLessEqual(im.size[0], 256)
        self.assertEqual(dict(im.getexif()), {})
        self.assertNotIn(b"PhoneMaker", r.content)

    def test_png_and_webp_are_accepted(self):
        for f in (image("PNG", mode="RGBA", exif=False), image("WEBP")):
            with self.subTest(f=f.name):
                self.upload(f)
                self.assertEqual(served(self.client.get(f"/profile/{self.emp.pk}/photo/")).format, "JPEG")

    def test_the_photo_shows_instead_of_initials(self):
        self.upload(image())
        self.assertContains(self.client.get("/profile/"), f'src="/profile/{self.emp.pk}/photo/?v=')

    def test_other_files_are_refused_with_a_clear_message(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        for f in (SimpleUploadedFile("me.jpg", b"not a picture at all", content_type="image/jpeg"),
                  image("GIF", exif=False)):
            with self.subTest(f=f.name):
                self.assertContains(self.upload(f), "Choose a JPG, PNG or WebP picture", status_code=400)
        self.assertEqual(self.client.get(f"/profile/{self.emp.pk}/photo/").status_code, 404)

    def test_over_5_mb_is_refused(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        big = image().read() + b"\0" * (5 * 1024 * 1024)
        r = self.upload(SimpleUploadedFile("big.jpg", big, content_type="image/jpeg"))
        self.assertContains(r, "under 5 MB", status_code=400)

    def test_remove_brings_back_initials(self):
        self.upload(image())
        self.client.post("/profile/photo/remove/")
        self.assertEqual(self.client.get(f"/profile/{self.emp.pk}/photo/").status_code, 404)
        self.assertNotContains(self.client.get("/profile/"), "/photo/?v=")

    def test_only_the_person_and_admins_get_the_photo(self):
        self.upload(image())
        url = f"/profile/{self.emp.pk}/photo/"
        for who in (self.md, self.boss):
            self.client.force_login(who)
            with self.subTest(who=who.name):
                self.assertEqual(self.client.get(url).status_code, 200)
        self.client.force_login(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertNotEqual(self.client.get(url).status_code, 200)


class EmployeeGetsNotFound(Base):
    """The acceptance check: another person's profile, phone, emergency contact and photo are not found."""

    def test_every_profile_url_of_another_person(self):
        self.client.force_login(self.other)
        Photos.upload(self, image())
        self.client.force_login(self.emp)
        pk = self.other.pk
        for method, url in [("get", f"/profile/{pk}/"), ("get", f"/profile/{pk}/?edit=phone"),
                            ("get", f"/profile/{pk}/photo/"), ("post", f"/profile/{pk}/phone/"),
                            ("post", f"/profile/{pk}/emergency/"), ("post", f"/profile/{pk}/name/")]:
            with self.subTest(url=url, method=method):
                r = getattr(self.client, method)(url, {"v": "x"} if method == "post" else None)
                self.assertEqual(r.status_code, 404)
                self.assertNotContains(r, "01999 444555", status_code=404)
                self.assertNotContains(r, "Sami Rahman", status_code=404)


class ChangePassword(Base):
    def change(self, old=PW, new="farhan-new-pw", again=None):
        return self.client.post("/profile/password/", {"old_password": old, "new_password1": new,
                                                       "new_password2": new if again is None else again})

    def test_change_and_stay_signed_in(self):
        self.assertRedirects(self.change(), "/profile/", fetch_redirect_response=False)
        self.assertEqual(self.client.get("/profile/").status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username="emp@x.example", password=PW))
        self.assertTrue(self.client.login(username="emp@x.example", password="farhan-new-pw"))

    def test_refused_with_the_reason(self):
        for kw, reason in [({"old": "wrong-one"}, "current password"), ({"new": "short"}, "at least 8 characters"),
                           ({"again": "different-pw"}, "didn")]:
            with self.subTest(reason=reason):
                self.assertContains(self.change(**kw), reason, status_code=400)
        self.client.logout()
        self.assertTrue(self.client.login(username="emp@x.example", password=PW))


class InPlaceEditing(Base):
    """With htmx the pencil, Save and Cancel swap only the row; the page never reloads."""
    HX = {"HTTP_HX_REQUEST": "true"}

    def test_pencil_swaps_in_the_field_and_cancel_swaps_it_back(self):
        r = self.client.get(f"/profile/{self.emp.pk}/phone/?edit=1", **self.HX)
        self.assertContains(r, 'value="01711 000111"')
        self.assertContains(r, "Cancel")
        self.assertNotContains(r, "<html")
        r = self.client.get(f"/profile/{self.emp.pk}/phone/", **self.HX)
        self.assertContains(r, "01711 000111")
        self.assertNotContains(r, "<input")

    def test_save_returns_the_row_and_a_toast(self):
        r = self.client.post(f"/profile/{self.emp.pk}/phone/", {"v": "01700 123456"}, **self.HX)
        self.assertContains(r, "01700 123456")
        self.assertNotContains(r, "<input")
        self.assertIn("Saved", r["HX-Trigger"])

    def test_a_refused_value_stays_in_the_row_with_the_reason(self):
        r = self.client.post(f"/profile/{self.emp.pk}/phone/", {"v": "call me"}, **self.HX)
        self.assertEqual(r.status_code, 200)  # htmx swaps only 2xx answers
        self.assertContains(r, "read that phone number")
        self.assertContains(r, 'value="call me"')
        self.assertNotContains(r, "<html")

    def test_a_new_name_also_updates_the_page_heading_and_sidebar(self):
        r = self.client.post(f"/profile/{self.emp.pk}/name/", {"v": "Farhan Ahmed Ali"}, **self.HX)
        self.assertContains(r, 'id="pf-who" hx-swap-oob="true"')
        self.assertContains(r, 'id="me" hx-swap-oob="true"')
        self.assertContains(r, "Farhan Ahmed Ali", count=3)

    def test_without_htmx_the_row_links_still_work(self):
        self.assertRedirects(self.client.get(f"/profile/{self.emp.pk}/phone/?edit=1"), "/profile/?edit=phone",
                             fetch_redirect_response=False)

    def test_an_employee_gets_not_found_for_another_persons_rows(self):
        for url in (f"/profile/{self.other.pk}/phone/", f"/profile/{self.other.pk}/emergency/?edit=1"):
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url, **self.HX).status_code, 404)

    def test_a_field_you_may_not_change_has_no_edit_form(self):
        self.assertEqual(self.client.get(f"/profile/{self.emp.pk}/email/?edit=1", **self.HX).status_code, 404)
        self.assertEqual(self.client.get(f"/profile/{self.emp.pk}/nonsense/", **self.HX).status_code, 404)
