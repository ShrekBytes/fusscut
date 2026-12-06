"""Leave requests: the rules in core/leave.py, then the pages through the real URLs.

The test office (core/tests/office.py) has a Friday and Saturday weekend, so Friday 18 and Saturday 19 Dec 2026 are
weekend days and Wednesday 16 Dec is a holiday below."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase

from core import leave
from core.models import Allowance, Holiday, LeaveRequest, User, Workspace
from core.tests.office import set_up_office

PW = "pw123456"
TODAY = date(2026, 12, 6)  # a Sunday, a working day here


def text(r):
    """A page as it reads: no tags, entities decoded."""
    import html
    import re
    return html.unescape(re.sub(r"<[^>]+>", "", r.content.decode()))


def on(*isos, part="full"):
    return {d: part for d in isos}


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN,
                                          logs_work=False)
        cls.gm = User.objects.create_user(email="gm@x.example", password=PW, name="Rina Akter", role=User.ADMIN,
                                          logs_work=False)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")
        cls.other = User.objects.create_user(email="nadia@x.example", password=PW, name="Nadia Rahman")
        Workspace.objects.filter(pk=1).update(leave_reviewer=cls.md)
        Holiday.objects.create(day=date(2026, 12, 16), name="Victory Day")
        for p in (cls.emp, cls.other, cls.boss):
            Allowance.objects.create(user=p, year=2026, casual=10, annual=Decimal("5"), sick=7)

    def setUp(self):
        patcher = mock.patch("core.rules.today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def ask(self, who=None, kind="annual", days=None, **kw):
        return leave.apply(who or self.emp, kind=kind, days=days or on("2026-12-14"), reason=kw.pop("reason", "Family"),
                           **kw)


class Counting(Base):
    def test_working_days_count_one_each_and_half_days_a_half(self):
        r = self.ask(days={"2026-12-14": "full", "2026-12-15": "first", "2026-12-17": "second"})
        self.assertEqual(leave.cost(r), Decimal("2"))

    def test_weekends_and_holidays_cannot_be_picked(self):
        for iso, why in (("2026-12-18", "Friday, 18 December isn't a working day."),
                         ("2026-12-16", "Wednesday, 16 December isn't a working day.")):
            with self.subTest(iso):
                with self.assertRaisesMessage(ValidationError, why):
                    self.ask(days=on("2026-12-14", iso))
        self.assertFalse(LeaveRequest.objects.exists())

    def test_a_request_with_no_days_is_refused(self):
        with self.assertRaisesMessage(ValidationError, "Pick at least one day"):
            leave.apply(self.emp, kind="annual", days={}, reason="Family")


class Balance(Base):
    def test_balance_is_allowance_less_approved_and_waiting(self):
        self.ask(days=on("2026-12-14", "2026-12-15"))  # waiting
        done = self.ask(days=on("2026-12-21", part="first"))
        LeaveRequest.objects.filter(pk=done.pk).update(status=LeaveRequest.APPROVED)
        withdrawn = self.ask(days=on("2026-12-22"))
        leave.withdraw(self.emp, withdrawn)
        b = leave.balances(self.emp, 2026)["annual"]
        self.assertEqual((b.total, b.taken, b.waiting, b.left), (5, Decimal("0.5"), 2, Decimal("2.5")))

    def test_going_over_the_balance_is_refused_and_suggests_other_leave(self):
        self.ask(days=on("2026-12-07", "2026-12-08", "2026-12-09", "2026-12-10"))
        with self.assertRaisesMessage(ValidationError, "You have 1 annual day left. Ask for the rest as other leave."):
            self.ask(days=on("2026-12-14", "2026-12-15"))
        self.ask(days=on("2026-12-14"))  # exactly what is left is fine

    def test_each_calendar_year_has_its_own_allowance(self):
        Allowance.objects.create(user=self.emp, year=2027, annual=1)
        self.ask(days=on("2026-12-31", "2027-01-03"))
        with self.assertRaisesMessage(ValidationError, "You have no annual days left in 2027."):
            self.ask(days=on("2027-01-04"))

    def test_other_leave_has_no_limit_and_never_reduces_a_balance(self):
        days = on(*[f"2026-12-{d:02d}" for d in (7, 8, 9, 10, 13, 14, 15, 17, 20, 21)])
        self.ask(kind="other", other_what="Wedding", days=days)
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].left, 5)
        self.assertEqual(leave.balances(self.emp, 2026)["other"].taken, 0)  # waiting, not taken

    def test_other_leave_says_what_it_is_for(self):
        with self.assertRaisesMessage(ValidationError, "Say what the other leave is for."):
            self.ask(kind="other")

    def test_overlapping_your_own_waiting_or_approved_leave_is_refused(self):
        self.ask(days=on("2026-12-14", part="first"))
        with self.assertRaisesMessage(ValidationError, "You already have leave on Monday, 14 December."):
            self.ask(kind="sick", days=on("2026-12-14"))
        self.ask(kind="sick", days=on("2026-12-14", part="second"))  # the other half is free

    def test_withdrawn_leave_frees_its_days(self):
        r = self.ask()
        leave.withdraw(self.emp, r)
        self.ask()

    def test_past_days_are_allowed(self):
        self.assertEqual(leave.cost(self.ask(days=on("2026-11-02"))), 1)

    def test_a_reason_is_needed(self):
        with self.assertRaisesMessage(ValidationError, "Give a reason."):
            self.ask(reason="  ")


class Who(Base):
    def test_requests_are_off_until_a_reviewer_is_chosen(self):
        Workspace.objects.filter(pk=1).update(leave_reviewer=None)
        with self.assertRaises(ValidationError):
            self.ask()

    def test_a_request_waits_for_review(self):
        r = self.ask()
        self.assertEqual(r.status, LeaveRequest.REVIEW)
        self.assertEqual(leave.with_whom(r), [self.md])

    def test_people_who_dont_log_work_cannot_ask(self):
        from django.http import Http404
        with self.assertRaises(Http404):
            self.ask(who=self.gm)

    def test_the_reviewers_own_request_skips_review_to_the_approvers_they_pick(self):
        User.objects.filter(pk=self.md.pk).update(logs_work=True)
        self.md.refresh_from_db()
        Allowance.objects.create(user=self.md, year=2026, annual=5)
        with self.assertRaisesMessage(ValidationError, "Pick who approves it."):
            self.ask(who=self.md)
        with self.assertRaisesMessage(ValidationError, "Pick who approves it."):
            self.ask(who=self.md, approvers=[self.md.pk])  # never themselves
        r = self.ask(who=self.md, approvers=[self.gm.pk, self.boss.pk])
        self.assertEqual(r.status, LeaveRequest.APPROVAL)
        self.assertEqual(set(leave.with_whom(r)), {self.gm, self.boss})


class WithdrawAndCancel(Base):
    def test_a_waiting_request_can_be_withdrawn_any_time(self):
        r = self.ask(days=on("2026-11-02"))
        leave.withdraw(self.emp, r)
        self.assertEqual(r.status, LeaveRequest.WITHDRAWN)
        with self.assertRaises(ValidationError):
            leave.withdraw(self.emp, r)

    def test_only_the_person_withdraws(self):
        from django.http import Http404
        r = self.ask()
        with self.assertRaises(Http404):
            leave.withdraw(self.other, r)

    def approved(self, iso):
        r = self.ask(days=on(iso))
        LeaveRequest.objects.filter(pk=r.pk).update(status=LeaveRequest.APPROVED)
        r.refresh_from_db()
        return r

    def test_the_person_cancels_approved_leave_until_it_starts(self):
        r = self.approved("2026-12-07")
        leave.cancel(self.emp, r)
        self.assertEqual((r.status, r.decided_by), (LeaveRequest.CANCELLED, self.emp))
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].left, 5)  # the days come back

    def test_after_it_starts_only_an_admin_cancels(self):
        r = self.approved("2026-12-06")
        with self.assertRaisesMessage(ValidationError, "has started. Ask an admin to cancel it."):
            leave.cancel(self.emp, r)
        leave.cancel(self.md, r)
        self.assertEqual(r.status, LeaveRequest.CANCELLED)

    def test_waiting_requests_are_withdrawn_not_cancelled(self):
        with self.assertRaises(ValidationError):
            leave.cancel(self.emp, self.ask())


class WorkspaceLeave(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def test_the_super_admin_picks_the_reviewer_and_it_is_in_activity(self):
        r = self.client.post("/workspace/leave/reviewer/", {"reviewer": self.gm.pk})
        self.assertRedirects(r, "/workspace/", fetch_redirect_response=False)
        self.assertEqual(leave.reviewer(), self.gm)
        from core.models import Activity
        a = Activity.objects.get(kind=Activity.LEAVE)
        self.assertEqual((a.actor, a.subject), (self.boss, self.gm))
        self.assertEqual(a.wording(self.gm), "made you the leave reviewer")

    def test_the_reviewer_is_an_active_admin(self):
        r = self.client.post("/workspace/leave/reviewer/", {"reviewer": self.emp.pk})
        self.assertContains(r, "Pick an active admin.", status_code=400)
        self.assertEqual(leave.reviewer(), self.md)

    def test_requests_waiting_for_review_move_to_the_new_reviewer(self):
        req = self.ask()
        self.client.post("/workspace/leave/reviewer/", {"reviewer": self.gm.pk})
        self.assertEqual(leave.with_whom(req), [self.gm])

    def save(self, **values):
        data = {"year": "2026", **{f"a-{self.emp.pk}-{k}": v for k, v in
                                   {"casual": "10", "annual": "5", "sick": "7", **values}.items()}}
        return self.client.post("/workspace/leave/allowances/", data)

    def test_the_super_admin_sets_allowances_with_half_days(self):
        self.assertRedirects(self.save(annual="7.5"), "/workspace/?year=2026", fetch_redirect_response=False)
        self.assertEqual(leave.allowance(self.emp, 2026)["annual"], Decimal("7.5"))
        from core.models import Activity
        a = Activity.objects.get(kind=Activity.LEAVE)
        self.assertEqual(a.wording(self.emp), "set your annual allowance for 2026 to 7½ days")
        self.save(annual="7.5")
        self.assertEqual(Activity.objects.filter(kind=Activity.LEAVE).count(), 1)  # nothing changed, nothing said

    def test_an_allowance_is_whole_or_half_days(self):
        for bad in ("7.3", "-1", "lots", "400"):
            with self.subTest(bad):
                r = self.save(casual=bad)
                self.assertContains(r, "Allowances are whole or half days, such as 10 or 7.5.", status_code=400)
        self.assertEqual(leave.allowance(self.emp, 2026)["casual"], 10)

    def test_others_get_not_found_for_every_change(self):
        for who in (self.md, self.emp):
            self.client.force_login(who)
            for url in ("/workspace/leave/reviewer/", "/workspace/leave/allowances/"):
                with self.subTest(who=who.name, url=url):
                    self.assertEqual(self.client.post(url, {"reviewer": self.gm.pk, "year": "2026",
                                                            f"a-{self.emp.pk}-casual": "1"}).status_code, 404)
        self.assertEqual(leave.reviewer(), self.md)
        self.assertEqual(leave.allowance(self.emp, 2026)["casual"], 10)

    def test_admins_read_allowances_and_employees_dont(self):
        self.client.force_login(self.md)
        r = self.client.get("/workspace/")
        self.assertContains(r, "Leave allowances")
        self.assertContains(r, "Farhan Ali")
        self.assertNotContains(r, "/workspace/leave/allowances/")
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get("/workspace/").status_code, 404)

    def test_the_super_admin_sees_the_forms(self):
        r = self.client.get("/workspace/?year=2027")
        self.assertContains(r, 'action="/workspace/leave/allowances/"')
        self.assertContains(r, 'action="/workspace/leave/reviewer/"')
        self.assertContains(r, "2027")


def jpeg_with_location():
    from io import BytesIO
    from PIL import Image
    im = Image.new("RGB", (40, 30), "red")
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"
    gps = exif.get_ifd(0x8825)
    gps[1], gps[2] = "N", (23.0, 48.0, 0.0)
    out = BytesIO()
    im.save(out, "JPEG", exif=exif)
    return out.getvalue()


PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def upload(name, data, ctype="application/octet-stream"):
    from django.core.files.uploadedfile import SimpleUploadedFile
    return SimpleUploadedFile(name, data, content_type=ctype)


class Pages(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.emp)

    def send(self, **kw):
        data = {"kind": "annual", "reason": "Family visit", "day": ["2026-12-14", "2026-12-15"],
                "part-2026-12-15": "first", **kw}
        return self.client.post("/leave/apply/", data)

    def test_people_who_dont_log_work_have_no_leave_page(self):
        self.client.force_login(self.md)
        for url in ("/leave/", "/leave/apply/"):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get("/overview/"), 'href="/leave/"')

    def test_leave_sits_after_attendance_in_the_sidebar(self):
        html = self.client.get("/leave/").content.decode()
        nav = html[html.index('class="nav"'):html.index("</nav>")]
        self.assertLess(nav.index('href="/attendance/"'), nav.index('href="/leave/"'))

    def test_without_a_reviewer_the_page_says_requests_are_off(self):
        Workspace.objects.filter(pk=1).update(leave_reviewer=None)
        r = self.client.get("/leave/")
        self.assertContains(r, "Leave requests open once a reviewer is chosen")
        self.assertNotContains(r, 'href="/leave/apply/"')
        self.assertRedirects(self.client.get("/leave/apply/"), "/leave/", fetch_redirect_response=False)
        self.assertContains(self.send(), "Leave requests open once a reviewer is chosen", status_code=400)

    def test_sending_a_request_lands_on_the_leave_page(self):
        r = self.send()
        self.assertRedirects(r, "/leave/", fetch_redirect_response=False)
        req = LeaveRequest.objects.get()
        self.assertEqual([(d.day.isoformat(), d.part) for d in req.days.all()],
                         [("2026-12-14", "full"), ("2026-12-15", "first")])
        html = text(self.client.get("/leave/"))
        self.assertIn("3½ of 5 left", html)  # the annual tile
        self.assertIn("1½ waiting", html)
        self.assertIn("Waiting for review", html)
        self.assertIn("Kamal Uddin", html)  # who it is with
        self.assertIn("Victory Day", html)  # in the calendar and the year's holidays

    def test_the_server_refuses_over_balance_overlap_and_empty(self):
        self.assertContains(self.send(day=[]), "Pick at least one day", status_code=400)
        self.assertContains(self.send(day=["2026-12-%02d" % d for d in (7, 8, 9, 10, 13, 14)]),
                            "You have 5 annual days left. Ask for the rest as other leave.", status_code=400)
        self.send()
        self.assertContains(self.send(kind="sick", day=["2026-12-14"]), "You already have leave on Monday, 14 December.",
                            status_code=400)
        self.assertEqual(LeaveRequest.objects.count(), 1)

    def test_the_live_total(self):
        r = self.client.post("/leave/apply/", {"kind": "annual", "day": ["2026-12-14", "2026-12-15", "2026-12-17", "2026-12-20"],
                                               "part-2026-12-20": "second", "preview": "1"}, HTTP_HX_REQUEST="true")
        self.assertContains(r, "3½ working days · 1½ of 5 annual left after this")
        self.assertNotContains(r, "disabled")
        r = self.client.post("/leave/apply/", {"kind": "annual", "day": ["2026-12-%02d" % d for d in (7, 8, 9, 10, 13, 14)],
                                               "preview": "1"}, HTTP_HX_REQUEST="true")
        self.assertContains(r, "Ask for the rest as other leave.")
        self.assertContains(r, "disabled")

    def test_an_employee_gets_not_found_for_anyone_elses_request(self):
        theirs = self.ask(who=self.other)
        for method, url in (("get", f"/leave/{theirs.pk}/"), ("post", f"/leave/{theirs.pk}/withdraw/"),
                            ("post", f"/leave/{theirs.pk}/cancel/")):
            with self.subTest(url):
                self.assertEqual(getattr(self.client, method)(url).status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, LeaveRequest.REVIEW)
        self.assertNotContains(self.client.get("/leave/"), "Family")

    def test_a_request_opens_to_its_details_with_withdraw(self):
        mine = self.ask()
        r = self.client.get(f"/leave/{mine.pk}/")
        self.assertContains(r, "Annual leave")
        self.assertContains(r, f'action="/leave/{mine.pk}/withdraw/"')
        self.assertRedirects(self.client.post(f"/leave/{mine.pk}/withdraw/"), "/leave/", fetch_redirect_response=False)
        mine.refresh_from_db()
        self.assertEqual(mine.status, LeaveRequest.WITHDRAWN)
        self.assertNotContains(self.client.get(f"/leave/{mine.pk}/"), "/withdraw/")


class Files(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.emp)

    def send(self, *files):
        return self.client.post("/leave/apply/", {"kind": "sick", "reason": "Fever", "day": ["2026-12-14"],
                                                  "files": list(files)})

    def test_pictures_lose_location_data_and_pdfs_are_kept(self):
        self.assertEqual(self.send(upload("photo.jpeg", jpeg_with_location()), upload("note.pdf", PDF)).status_code, 302)
        req = LeaveRequest.objects.get()
        pic, pdf = req.files.all()
        self.assertEqual((pic.name, pic.content_type), ("photo.jpg", "image/jpeg"))
        r = self.client.get(f"/leave/files/{pic.pk}/")
        data = b"".join(r)
        self.assertNotIn(b"Exif", data)
        self.assertNotIn(b"PhoneMaker", data)
        self.assertIn("no-store", r["Cache-Control"])
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")
        self.assertEqual(b"".join(self.client.get(f"/leave/files/{pdf.pk}/")), PDF)

    def test_wrong_types_big_files_and_a_sixth_file_are_refused_with_a_reason(self):
        for files, why in (
                ([upload("notes.txt", b"hello")], "notes.txt isn't a PDF, JPG, PNG or WebP file."),
                ([upload("fake.pdf", b"%PDF-1.4 but cut off")], "fake.pdf isn't a complete PDF."),
                ([upload("big.pdf", PDF + b"0" * (5 * 1024 * 1024))], "big.pdf is over 5 MB."),
                ([upload(f"n{i}.pdf", PDF) for i in range(6)], "Send at most 5 files with a request.")):
            with self.subTest(why):
                r = self.send(*files)
                self.assertEqual(r.status_code, 400)
                self.assertIn(why, text(r))
        self.assertFalse(LeaveRequest.objects.exists())

    def test_only_the_person_the_reviewer_and_its_approvers_open_files(self):
        self.send(upload("note.pdf", PDF))
        f = LeaveRequest.objects.get().files.get()
        for who, status in ((self.emp, 200), (self.md, 200), (self.other, 404), (self.gm, 404), (self.boss, 404)):
            with self.subTest(who.name):
                self.client.force_login(who)
                self.assertEqual(self.client.get(f"/leave/files/{f.pk}/").status_code, status)
        f.request.approvers.add(self.gm)
        self.client.force_login(self.gm)
        self.assertEqual(self.client.get(f"/leave/files/{f.pk}/").status_code, 200)


class FilesInBackups(TransactionTestCase):
    def test_files_survive_backup_and_restore(self):
        import io
        import tempfile
        from pathlib import Path
        from django.core.management import call_command
        from core.models import LeaveFile
        set_up_office()
        md = User.objects.create_user(email="md@x.example", password=PW, name="Kamal Uddin", role=User.ADMIN)
        emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")
        Workspace.objects.filter(pk=1).update(leave_reviewer=md)
        with mock.patch("core.rules.today", return_value=TODAY):
            leave.apply(emp, kind="other", other_what="Doctor", days=on("2026-12-14"), reason="Check-up",
                        files=[upload("note.pdf", PDF)])
        copy = Path(tempfile.mkdtemp()) / "fusscut.sqlite3"
        call_command("backup", str(copy))
        LeaveFile.objects.all().delete()
        call_command("restore", str(copy), "--yes", stdout=io.StringIO())
        self.assertEqual(bytes(LeaveFile.objects.get().data), PDF)


class Feed(Base):
    def test_leave_items_open_the_request_for_those_who_may(self):
        from core.models import Activity
        req = self.ask()
        a = Activity.objects.get(leave=req)
        self.assertEqual(a.wording(self.emp), "asked for 1 day of annual leave, 14 Dec")
        self.client.force_login(self.emp)
        self.assertRedirects(self.client.get(f"/feed/{a.pk}/"), f"/leave/{req.pk}/", fetch_redirect_response=False)
        self.client.force_login(self.gm)  # an admin who is neither reviewer nor approver reads it, but can't open it
        self.assertContains(self.client.get("/overview/?tab=all"), "asked for 1 day of annual leave")
        self.assertEqual(self.client.get(f"/feed/{a.pk}/").status_code, 404)

    def test_the_feed_never_says_what_other_leave_is_for(self):
        from core.models import Activity
        req = self.ask(kind="other", other_what="Hospital visit")
        self.assertEqual(Activity.objects.get(leave=req).wording(self.gm), "asked for 1 day of other leave, 14 Dec")
