"""Leave requests: the rules in core/leave.py, then the pages through the real URLs.

The test office (core/tests/office.py) has a Friday and Saturday weekend, so Friday 18 and Saturday 19 Dec 2026 are
weekend days and Wednesday 16 Dec is a holiday below."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.http import Http404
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


class Wording(Base):
    def test_none_left_is_plural_and_a_half_is_not(self):
        self.assertEqual(leave.days_word(0), "0 days")
        self.assertEqual(leave.days_word(Decimal("0.5")), "½ day")


class RememberedApprovers(Base):
    def test_the_reviewers_own_picks_are_there_next_time(self):
        Workspace.objects.filter(pk=1).update(leave_reviewer=self.boss)
        self.ask(who=self.boss, approvers=[self.md.pk])
        self.client.force_login(self.boss)
        html = self.client.get("/leave/apply/").content.decode()
        self.assertInHTML(f'<input type="checkbox" name="approvers" value="{self.md.pk}" checked>', html)
        self.assertInHTML(f'<input type="checkbox" name="approvers" value="{self.gm.pk}">', html)


class WithdrawAndCancel(Base):
    def test_a_withdrawn_request_says_when(self):
        r = self.ask()
        leave.withdraw(self.emp, r)
        self.client.force_login(self.emp)
        self.assertRegex(self.client.get(f"/leave/{r.pk}/").content.decode(),
                         r"Withdrawn</span> <small>[^<]*\d{1,2}:\d\d")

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


class Review(Base):
    """The reviewer rejects or forwards; approvers approve or reject; the first decision settles it."""

    def forwarded(self, to=None, **kw):
        r = self.ask(**kw)
        leave.forward(self.md, r, [p.pk for p in (to or [self.gm])])
        r.refresh_from_db()
        return r

    def test_the_reviewer_rejects_with_an_optional_reason_and_that_ends_it(self):
        r = self.ask()
        leave.reject(self.md, r, "Too many people off that week")
        r.refresh_from_db()
        self.assertEqual((r.status, r.decided_by, r.reject_reason),
                         (LeaveRequest.REJECTED, self.md, "Too many people off that week"))
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].left, 5)  # the days are free again
        with self.assertRaisesMessage(ValidationError, "This request was already rejected by you."):
            leave.forward(self.md, r, [self.gm.pk])
        leave.reject(self.md, self.ask(), "")  # the reason is optional

    def test_the_reviewer_forwards_to_active_admins_never_the_person_or_themselves(self):
        r = self.ask()
        for bad in ([], [self.emp.pk], [self.md.pk], [self.other.pk], ["x"]):
            with self.subTest(bad):
                with self.assertRaisesMessage(ValidationError, "Pick who approves it."):
                    leave.forward(self.md, r, bad)
        leave.forward(self.md, r, [self.gm.pk, self.boss.pk])
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.APPROVAL)
        self.assertEqual(set(leave.with_whom(r)), {self.gm, self.boss})

    def test_the_reviewer_cannot_approve(self):
        r = self.ask()
        with self.assertRaises(Http404):
            leave.approve(self.md, r)
        r = self.forwarded(days=on("2026-12-15"))
        with self.assertRaises(Http404):
            leave.approve(self.md, r)
        self.assertEqual(r.status, LeaveRequest.APPROVAL)

    def test_only_the_reviewer_reviews(self):
        r = self.ask()
        for who in (self.gm, self.boss, self.emp, self.other):
            with self.subTest(who.name):
                with self.assertRaises(Http404):
                    leave.forward(who, r, [self.gm.pk])
                with self.assertRaises(Http404):
                    leave.reject(who, r, "")

    def test_an_approver_decides_only_on_requests_forwarded_to_them(self):
        r = self.forwarded(to=[self.gm])
        for fn in (leave.approve, lambda a, q: leave.reject(a, q, "")):
            with self.assertRaises(Http404):
                fn(self.boss, r)
        leave.approve(self.gm, r)
        r.refresh_from_db()
        self.assertEqual((r.status, r.decided_by), (LeaveRequest.APPROVED, self.gm))
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].taken, 1)

    def test_an_approver_rejects_with_a_reason(self):
        r = self.forwarded()
        leave.reject(self.gm, r, "Busy week")
        r.refresh_from_db()
        self.assertEqual((r.status, r.reject_reason), (LeaveRequest.REJECTED, "Busy week"))

    def test_the_first_approver_settles_it_and_the_second_gets_a_clear_message(self):
        r = self.forwarded(to=[self.gm, self.boss])
        stale = LeaveRequest.objects.get(pk=r.pk)  # the second approver's page, opened before the first decided
        leave.approve(self.gm, r)
        with self.assertRaisesMessage(ValidationError, "This request was already approved by Rina Akter."):
            leave.reject(self.boss, stale, "")
        with self.assertRaisesMessage(ValidationError, "already approved by Rina Akter"):
            leave.approve(self.boss, stale)
        r.refresh_from_db()
        self.assertEqual((r.status, r.decided_by), (LeaveRequest.APPROVED, self.gm))

    def test_a_withdrawn_request_cannot_be_decided(self):
        r = self.forwarded()
        leave.withdraw(self.emp, r)
        with self.assertRaisesMessage(ValidationError, "Farhan Ali withdrew this request."):
            leave.approve(self.gm, r)

    def test_nobody_decides_on_their_own_request(self):
        User.objects.filter(pk__in=[self.md.pk, self.gm.pk]).update(logs_work=True)
        self.gm.refresh_from_db()
        Allowance.objects.create(user=self.gm, year=2026, annual=5)
        r = self.ask(who=self.gm)
        with self.assertRaisesMessage(ValidationError, "Pick who approves it."):
            leave.forward(self.md, r, [self.gm.pk])  # never to the person who asked
        leave.forward(self.md, r, [self.gm.pk, self.boss.pk])  # the person is dropped from the list
        r.refresh_from_db()
        self.assertEqual(leave.with_whom(r), [self.boss])
        with self.assertRaises(Http404):
            leave.approve(self.gm, r)

    def test_a_new_reviewers_own_waiting_request_waits_for_them_to_pick_approvers(self):
        """Asked before they became the reviewer: they can't reject their own, only send it to approvers."""
        User.objects.filter(pk=self.gm.pk).update(logs_work=True)
        self.gm.refresh_from_db()
        Allowance.objects.create(user=self.gm, year=2026, annual=5)
        r = self.ask(who=self.gm)
        Workspace.objects.filter(pk=1).update(leave_reviewer=self.gm)
        with self.assertRaises(Http404):
            leave.reject(self.gm, r, "")
        leave.forward(self.gm, r, [self.md.pk])
        r.refresh_from_db()
        self.assertEqual(leave.with_whom(r), [self.md])

    def test_when_every_approver_is_deactivated_it_goes_back_to_the_reviewer(self):
        r = self.forwarded(to=[self.gm])
        User.objects.filter(pk=self.gm.pk).update(is_active=False)
        self.assertEqual(leave.with_whom(r), [self.md])
        leave.forward(self.md, r, [self.boss.pk])  # the reviewer forwards it again
        r.refresh_from_db()
        self.assertEqual(leave.with_whom(r), [self.boss])

    def test_an_approver_who_becomes_the_reviewer_no_longer_approves(self):
        r = self.forwarded(to=[self.gm])
        Workspace.objects.filter(pk=1).update(leave_reviewer=self.gm)
        with self.assertRaises(Http404):
            leave.approve(self.gm, r)
        self.assertEqual(leave.with_whom(r), [self.gm])  # back with them as the reviewer, to forward again
        leave.forward(self.gm, r, [self.boss.pk])
        r.refresh_from_db()
        self.assertEqual(leave.with_whom(r), [self.boss])

    def test_an_approver_who_is_no_longer_an_admin_cannot_decide(self):
        r = self.forwarded(to=[self.gm, self.boss])
        User.objects.filter(pk=self.gm.pk).update(role=User.EMPLOYEE)
        self.gm.refresh_from_db()
        with self.assertRaises(Http404):
            leave.approve(self.gm, r)
        self.assertEqual(leave.with_whom(r), [self.boss])


class RejectionReason(Base):
    def test_only_those_who_read_the_requests_reason_read_why_it_was_rejected(self):
        from core.models import Activity
        r = self.ask()
        leave.reject(self.md, r, "Month-end close")
        for who, reads in ((self.emp, True), (self.md, True), (self.gm, False), (self.boss, False)):
            with self.subTest(who.name):
                self.client.force_login(who)
                page = self.client.get(f"/leave/{r.pk}/").content.decode()
                self.assertEqual("Month-end close" in page, reads)
        self.assertFalse(Activity.objects.filter(text__contains="Month-end close").exists())

    def test_the_reject_box_says_who_reads_it(self):
        r = self.ask()
        self.client.force_login(self.md)
        self.assertContains(self.client.get(f"/leave/{r.pk}/"), "the reviewer and the approvers it went to can read it")


class LeaveUpdates(Base):
    """Updates go only to the people the rules name; every step is in Activity."""

    def updated(self, who):
        from core import scope
        return [f"{a.actor.name} {a.wording(who)}" for a in scope.updates(who)]

    def test_the_reviewer_hears_when_a_request_arrives(self):
        self.ask()
        self.assertEqual(self.updated(self.md), ["Farhan Ali asked for 1 day of annual leave, 14 Dec"])
        for who in (self.gm, self.boss, self.emp, self.other):
            self.assertEqual(self.updated(who), [], who.name)

    def test_the_chosen_approvers_hear_when_it_is_forwarded(self):
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk])
        self.assertEqual(self.updated(self.gm), ["Kamal Uddin sent Farhan Ali's leave request for 14 Dec to Rina Akter"])
        for who in (self.boss, self.emp, self.other):
            self.assertEqual(self.updated(who), [], who.name)

    def test_the_person_hears_rejected_approved_and_cancelled(self):
        leave.reject(self.md, self.ask(days=on("2026-12-14")), "Busy")
        r = self.ask(days=on("2026-12-15"))
        leave.forward(self.md, r, [self.gm.pk, self.boss.pk])
        leave.approve(self.gm, r)
        leave.cancel(self.boss, r)
        self.assertEqual(self.updated(self.emp), [
            "Walid Hasan cancelled your annual leave, 15 Dec",
            "Rina Akter approved your annual leave, 15 Dec",
            "Kamal Uddin rejected your leave request for 14 Dec"])
        self.assertEqual(self.updated(self.other), [])

    def test_the_other_approvers_hear_when_one_settles_it(self):
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk, self.boss.pk])
        leave.approve(self.gm, r)
        self.assertIn("Rina Akter approved Farhan Ali's annual leave, 14 Dec", self.updated(self.boss))
        self.assertNotIn("Rina Akter approved Farhan Ali's annual leave, 14 Dec", self.updated(self.md))

    def test_every_step_is_in_activity(self):
        from core import scope
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk])
        leave.reject(self.gm, r, "")
        self.assertEqual([f"{a.actor.name} {a.wording(self.boss)}" for a in scope.feed(self.boss).filter(leave=r)], [
            "Rina Akter rejected Farhan Ali's leave request for 14 Dec",
            "Kamal Uddin sent Farhan Ali's leave request for 14 Dec to Rina Akter",
            "Farhan Ali asked for 1 day of annual leave, 14 Dec"])

    def test_allowance_changes_still_reach_the_person(self):
        from core import workspace
        workspace.set_allowances(self.boss, 2026, {f"a-{self.emp.pk}-annual": "6"})
        self.assertEqual(self.updated(self.emp), ["Walid Hasan set your annual allowance for 2026 to 6 days"])


class WorkspaceLeave(Base):
    def setUp(self):
        super().setUp()
        self.client.force_login(self.boss)

    def test_the_super_admin_picks_the_reviewer_and_it_is_in_activity(self):
        r = self.client.post("/workspace/leave/reviewer/", {"reviewer": self.gm.pk})
        self.assertRedirects(r, "/workspace/leave/", fetch_redirect_response=False)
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
        self.assertRedirects(self.save(annual="7.5"), "/workspace/leave/?year=2026", fetch_redirect_response=False)
        self.assertEqual(leave.allowance(self.emp, 2026)["annual"], Decimal("7.5"))
        from core.models import Activity
        a = Activity.objects.get(kind=Activity.LEAVE)
        self.assertEqual(a.wording(self.emp), "set your annual allowance for 2026 to 7½ days")
        self.save(annual="7.5")
        self.assertEqual(Activity.objects.filter(kind=Activity.LEAVE).count(), 1)  # nothing changed, nothing said

    def post_default(self, **values):
        return self.client.post("/workspace/leave/default/", {"year": "2026", "default_casual": "10",
                                                              "default_annual": "14", "default_sick": "8", **values})

    def test_the_default_days_apply_to_anyone_without_their_own(self):
        self.assertEqual(leave.allowance(self.emp, 2027)["casual"], 0)  # nothing set yet: no days, as before
        self.assertRedirects(self.post_default(default_sick="7.5"), "/workspace/leave/?year=2026",
                             fetch_redirect_response=False)
        self.assertEqual(leave.allowance(self.emp, 2027), {"casual": 10, "annual": 14, "sick": Decimal("7.5")})
        self.assertContains(self.client.get("/workspace/leave/?year=2027"), 'value="14"')  # the table starts from them

    def test_whoever_a_new_default_reaches_is_told(self):
        from core.models import Activity
        self.post_default()
        told = Activity.objects.get(kind=Activity.LEAVE, subject=self.emp)
        self.assertEqual(told.wording(self.emp),  # 2026 is their own, so only next year follows the default
                         "changed the default days, so your leave allowance for 2027 is now casual 10, annual 14, sick 8")
        self.assertEqual(list(told.notify.all()), [self.emp])
        before = Activity.objects.count()
        self.post_default()
        self.assertEqual(Activity.objects.count(), before)  # nothing changed, nothing said

    def test_a_default_never_changes_days_already_set(self):
        self.save(annual="5")
        self.post_default(default_annual="20")
        self.assertEqual(leave.allowance(self.emp, 2026)["annual"], 5)
        self.assertEqual(leave.allowance(self.emp, 2027)["annual"], 20)

    def test_the_default_is_whole_or_half_days_and_the_super_admin_only(self):
        r = self.post_default(default_casual="7.3")
        self.assertContains(r, "Allowances are whole or half days, such as 10 or 7.5.", status_code=400)
        self.assertEqual(Workspace.get().default_casual, 0)
        for who in (self.md, self.emp):
            self.client.force_login(who)
            self.assertEqual(self.post_default().status_code, 404)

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
        r = self.client.get("/workspace/leave/")
        self.assertContains(r, "Leave allowances")
        self.assertContains(r, "Farhan Ali")
        self.assertNotContains(r, "/workspace/leave/allowances/")
        self.client.force_login(self.emp)
        self.assertEqual(self.client.get("/workspace/leave/").status_code, 404)

    def test_the_super_admin_sees_the_forms(self):
        r = self.client.get("/workspace/leave/?year=2027")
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

    def test_people_who_dont_log_work_have_no_leave_page_of_their_own(self):
        self.client.force_login(self.md)
        for url in ("/leave/", "/leave/apply/"):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)
        self.assertNotContains(self.client.get("/overview/"), 'href="/leave/"')
        self.assertContains(self.client.get("/overview/"), 'href="/leave/team/"')

    def test_the_five_cards_filter_the_requests_by_type(self):
        self.ask(kind="annual", days=on("2026-12-14"))
        self.ask(kind="sick", days=on("2026-12-15"))
        page = self.client.get("/leave/").content.decode()
        for name in ("All leave", "Casual", "Sick", "Annual", "Other"):
            self.assertIn(f'<span class="rc-tn">', page)
            self.assertIn(name, page)
        self.assertEqual(page.count('class="lvr '), 2)
        sick = self.client.get("/leave/?k=sick", headers={"HX-Request": "true"}).content.decode()
        self.assertEqual(sick.count('class="lvr '), 1)
        self.assertNotIn("<html", sick)
        self.assertIn('aria-pressed="true"', sick)
        self.assertEqual(self.client.get("/leave/?k=bogus").content.decode().count('class="lvr '), 2)

    def test_picking_a_type_keeps_the_month_on_show(self):
        card = self.client.get("/leave/?k=sick&m=2027-01", headers={"HX-Request": "true", "HX-Target": "main"})
        self.assertContains(card, "January 2027")
        self.assertContains(card, "Your requests")
        arrow = self.client.get("/leave/?m=2027-01", headers={"HX-Request": "true", "HX-Target": "lvcal"})
        self.assertContains(arrow, '<input type="hidden" name="m" value="2027-01">')
        self.assertNotContains(arrow, "Your requests")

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
        self.assertIn("3½ of 5 left", html)  # the annual balance
        self.assertIn("1½ waiting", html)
        self.assertIn("Waiting for review", html)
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
        self.assertContains(r, "<small>3½ days</small>")  # the count beside Days
        self.assertContains(r, "1½ annual days left after this")  # under the leave type
        self.assertNotContains(r, "disabled")
        r = self.client.post("/leave/apply/", {"kind": "annual", "day": ["2026-12-%02d" % d for d in (7, 8, 9, 10, 13, 14)],
                                               "preview": "1"}, HTTP_HX_REQUEST="true")
        self.assertContains(r, "Ask for the rest as other leave.")
        self.assertContains(r, "disabled")

    def test_removing_a_day_swaps_the_month_not_the_whole_page(self):
        r = self.client.post("/leave/apply/", {"kind": "annual", "day": ["2026-12-14", "2026-12-15"],
                                               "drop": "2026-12-14"}, HTTP_HX_REQUEST="true")
        self.assertContains(r, 'id="lvpick"')
        self.assertContains(r, "<small>1 day</small>")
        self.assertNotContains(r, 'id="lvform"')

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


class Deciding(Base):
    """The request page through the real URLs: who sees which controls, and what each does."""

    def page(self, who, req):
        self.client.force_login(who)
        return self.client.get(f"/leave/{req.pk}/")

    def test_the_reviewer_forwards_or_rejects_from_the_request_page(self):
        r = self.ask(reason="Sister's wedding")
        page = self.page(self.md, r)
        self.assertContains(page, f'action="/leave/{r.pk}/forward/"')
        self.assertContains(page, f'action="/leave/{r.pk}/reject/"')
        self.assertNotContains(page, f'action="/leave/{r.pk}/approve/"')
        self.assertIn("Sister's wedding", text(page))
        self.assertNotContains(page, f'name="approvers" value="{self.md.pk}"')  # never themselves
        self.assertNotContains(page, f'name="approvers" value="{self.emp.pk}"')
        resp = self.client.post(f"/leave/{r.pk}/forward/", {"approvers": [self.gm.pk]})
        self.assertRedirects(resp, "/leave/team/", fetch_redirect_response=False)
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.APPROVAL)

    def test_an_approver_approves_from_the_request_page(self):
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk])
        page = self.page(self.gm, r)
        self.assertContains(page, f'action="/leave/{r.pk}/approve/"')
        self.assertContains(page, f'action="/leave/{r.pk}/reject/"')
        self.assertNotContains(page, f'action="/leave/{r.pk}/forward/"')
        self.client.post(f"/leave/{r.pk}/approve/")
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.APPROVED)

    def test_the_second_approver_gets_a_clear_message(self):
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk, self.boss.pk])
        leave.approve(self.gm, r)
        self.client.force_login(self.boss)
        resp = self.client.post(f"/leave/{r.pk}/reject/", {"reason": "No"}, follow=True)
        self.assertContains(resp, "This request was already approved by Rina Akter.")
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.APPROVED)

    def test_a_rejection_reason_is_shown_to_the_person(self):
        r = self.ask()
        self.client.force_login(self.md)
        self.client.post(f"/leave/{r.pk}/reject/", {"reason": "Audit week"})
        self.client.force_login(self.emp)
        self.assertNotContains(self.client.get("/leave/"), "Audit week")  # not in the update, only on its page
        self.assertContains(self.client.get(f"/leave/{r.pk}/"), "Audit week")

    def test_deciders_see_the_balance_and_the_persons_other_leave_in_the_month(self):
        self.ask(kind="sick", days=on("2026-12-13"))
        r = self.ask(days=on("2026-12-15"))
        page = self.page(self.md, r)
        self.assertIn("Their balance", text(page))
        self.assertIn("4 of 5 left", text(page))  # annual: this request waits on it
        self.assertContains(page, 'class="lrc other wait"')
        self.assertNotContains(self.page(self.emp, r), "lrc other")

    def test_the_request_lists_who_else_has_granted_leave_on_its_days(self):
        granted = self.ask(who=self.other, days=on("2026-12-15"))
        r = self.ask(days=on("2026-12-15"))
        away = lambda page: page.split('aria-label="Days asked"')[1].split("</ul>")[0]
        self.assertNotIn(self.other.name, away(self.page(self.md, r).content.decode()))  # waiting doesn't count
        leave.forward(self.md, granted, [self.gm.pk])
        leave.approve(self.gm, granted)
        self.assertIn(self.other.name, away(self.page(self.md, r).content.decode()))
        self.assertNotContains(self.page(self.emp, r), self.other.name)  # never to the person who asked

    def test_the_approvers_picked_last_are_picked_again(self):
        first = self.ask(days=on("2026-12-14"))
        self.assertNotContains(self.page(self.md, first), "checked>")
        leave.forward(self.md, first, [self.boss.pk])
        page = self.page(self.md, self.ask(days=on("2026-12-17")))
        self.assertContains(page, f'value="{self.boss.pk}" checked')
        self.assertNotContains(page, f'value="{self.gm.pk}" checked')

    def test_other_admins_open_the_request_without_its_reason_or_files(self):
        r = self.ask(reason="Hospital")
        page = self.page(self.gm, r)
        self.assertEqual(page.status_code, 200)
        self.assertNotContains(page, "Hospital")
        for verb in ("forward", "reject", "approve"):
            self.assertNotContains(page, f"/{verb}/")
            self.assertEqual(self.client.post(f"/leave/{r.pk}/{verb}/", {"approvers": [self.boss.pk]}).status_code, 404)
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.REVIEW)

    def test_admins_cancel_approved_leave_that_has_started(self):
        r = self.ask(days=on("2026-12-03"))
        leave.forward(self.md, r, [self.gm.pk])
        leave.approve(self.gm, r)
        page = self.page(self.boss, r)
        self.assertContains(page, f'action="/leave/{r.pk}/cancel/"')
        self.client.post(f"/leave/{r.pk}/cancel/")
        r.refresh_from_db()
        self.assertEqual(r.status, LeaveRequest.CANCELLED)

    def test_employees_get_not_found_for_review_and_approval(self):
        r = self.ask(who=self.other)
        self.client.force_login(self.emp)
        for verb in ("forward", "reject", "approve"):
            with self.subTest(verb):
                self.assertEqual(self.client.post(f"/leave/{r.pk}/{verb}/", {"approvers": [self.gm.pk]}).status_code, 404)
        mine = self.ask()
        for verb in ("forward", "reject", "approve"):
            with self.subTest(f"own {verb}"):
                self.assertEqual(self.client.post(f"/leave/{mine.pk}/{verb}/", {"approvers": [self.gm.pk]}).status_code,
                                 404)


class AdminsLeave(Base):
    """The admins' Leave page: waiting on them, everyone's month, balances, and each person's year."""

    def get(self, who, url="/leave/team/"):
        self.client.force_login(who)
        return self.client.get(url)

    def test_employees_get_not_found_for_the_calendar_and_balances(self):
        self.client.force_login(self.emp)
        for url in ("/leave/team/", "/leave/team/?m=2026-12", f"/leave/team/{self.other.pk}/"):
            with self.subTest(url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_requests_waiting_on_you_sit_above_the_month(self):
        r = self.ask()
        page = self.get(self.md).content.decode()
        self.assertIn("Waiting on you", page)
        self.assertLess(page.index("Waiting on you"), page.index("lvcal"))  # before the calendar
        self.assertIn(f'href="/leave/{r.pk}/"', page)
        self.assertNotIn(f'href="/leave/{r.pk}/"', self.get(self.gm).content.decode().split('id="lvw-list"')[1].split('id="lvcal"')[0])
        leave.forward(self.md, r, [self.gm.pk])
        self.assertIn(f'href="/leave/{r.pk}/"', self.get(self.gm).content.decode().split('id="lvw-list"')[1].split('id="lvcal"')[0])

    def test_only_the_reviewer_follows_what_is_with_the_approvers(self):
        r = self.ask()
        leave.forward(self.md, r, [self.gm.pk])
        page = self.get(self.md).content.decode()
        self.assertIn("With approvers", page)
        theirs = self.get(self.md, "/leave/team/?w=approvers").content.decode().split('id="lvw-list"')[1]
        self.assertIn(f'href="/leave/{r.pk}/"', theirs)
        self.assertIn(f"with {self.gm.name}", theirs)
        approver = self.get(self.gm, "/leave/team/?w=approvers").content.decode()
        self.assertNotIn("With approvers", approver)
        self.assertIn('id="lvw-you"', approver)

    def test_the_month_names_everyone_on_leave_with_half_days_and_waiting_marked(self):
        r = self.ask(days={"2026-12-14": "full", "2026-12-15": "first"})
        leave.forward(self.md, r, [self.gm.pk])
        leave.approve(self.gm, r)
        self.ask(who=self.other, days=on("2026-12-17"))
        page = text(self.get(self.boss, "/leave/team/?m=2026-12"))
        self.assertIn("Farhan Ali, full day, approved", page)
        self.assertIn("Farhan Ali, first half, approved", page)
        self.assertIn("Nadia Rahman, full day, waiting", page)

    def test_deactivated_people_show_in_past_months_they_had_leave(self):
        r = self.ask(days=on("2026-11-02"))
        leave.forward(self.md, r, [self.gm.pk])
        leave.approve(self.gm, r)
        User.objects.filter(pk=self.emp.pk).update(is_active=False)
        page = text(self.get(self.boss, "/leave/team/?m=2026-11"))
        self.assertIn("Farhan Ali, full day, approved", page)

    def test_balances_have_a_row_per_person_who_logs_work(self):
        r = self.ask(days=on("2026-12-14", "2026-12-15"))
        leave.forward(self.md, r, [self.gm.pk])
        leave.approve(self.gm, r)
        page = self.get(self.md, "/leave/team/?tab=balances").content.decode()
        rows = page[page.index('class="lvbrows"'):]
        for p in (self.emp, self.other, self.boss):
            self.assertIn(f'href="/leave/team/{p.pk}/"', rows)
        self.assertNotIn(f'href="/leave/team/{self.gm.pk}/"', rows)  # logs no work
        self.assertIn("2<small> / 5</small>", rows)  # Farhan's annual: used of allowance

    def test_a_row_opens_that_persons_year_read_only(self):
        r = self.ask(days=on("2026-12-14"))
        page = self.get(self.gm, f"/leave/team/{self.emp.pk}/")
        self.assertContains(page, "Farhan Ali")
        self.assertContains(page, f'href="/leave/{r.pk}/"')
        self.assertNotContains(page, "/leave/apply/")
        self.assertEqual(self.client.get(f"/leave/team/{self.gm.pk}/").status_code, 404)  # logs no work, no leave

    def test_admins_reach_it_from_the_sidebar_with_a_waiting_count(self):
        self.ask()
        page = self.get(self.md, "/overview/").content.decode()
        nav = page[page.index('class="nav"'):page.index("</nav>")]
        self.assertIn('href="/leave/team/"', nav)
        self.assertRegex(nav, r'href="/leave/team/".*?<span class="bd">1</span>')

    def test_admins_who_log_work_reach_their_own_leave(self):
        page = self.get(self.boss)
        self.assertContains(page, 'href="/leave/"')
        own = self.client.get("/leave/")
        self.assertContains(own, 'href="/leave/team/"')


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

    def test_big_pictures_are_shrunk_and_small_ones_keep_their_size(self):
        from io import BytesIO
        from PIL import Image
        for fmt, mode, size, kept in (("JPEG", "RGB", (3000, 4000), (1500, 2000)), ("WEBP", "RGBA", (4000, 3000), (2000, 1500)),
                                      ("PNG", "P", (4000, 1000), (2000, 500)), ("PNG", "RGBA", (800, 600), (800, 600))):
            with self.subTest(fmt=fmt, size=size):
                out = BytesIO()
                Image.new(mode, size).save(out, fmt)
                [(_, _, data)] = leave.read_files([upload("page." + fmt.lower(), out.getvalue())])
                self.assertEqual(Image.open(BytesIO(data)).size, kept)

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
        self.client.force_login(self.gm)  # an admin who is neither reviewer nor approver opens it, without its reason
        self.assertContains(self.client.get("/overview/?tab=all"), "asked for 1 day of annual leave")
        self.assertRedirects(self.client.get(f"/feed/{a.pk}/"), f"/leave/{req.pk}/", fetch_redirect_response=False)

    def test_the_feed_never_says_what_other_leave_is_for(self):
        from core.models import Activity
        req = self.ask(kind="other", other_what="Hospital visit")
        self.assertEqual(Activity.objects.get(leave=req).wording(self.gm), "asked for 1 day of other leave, 14 Dec")
