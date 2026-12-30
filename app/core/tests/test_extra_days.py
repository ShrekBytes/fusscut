"""Extra working days: a weekend day or holiday the whole office works, for once (PLAN.md, Extra working days).

The test office (core/tests/office.py) has a Friday and Saturday weekend, so Saturday 19 Dec 2026 is a weekend day,
Wednesday 16 Dec is Victory Day below, and Sunday 20 Dec is an ordinary working day."""
from datetime import date
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.http import Http404
from django.test import TestCase

from core import leave, rules, scope, workspace
from core.models import Activity, Allowance, Attendance, ExtraDay, Holiday, User, Workspace
from core.tests.office import set_up_office

PW = "pw123456"
TODAY = date(2026, 12, 13)  # a Sunday
SAT, VICTORY, SUN, THU = date(2026, 12, 19), date(2026, 12, 16), date(2026, 12, 20), date(2026, 12, 17)


def text(r):
    import html
    import re
    return html.unescape(re.sub(r"<[^>]+>", "", r.content.decode()))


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
        Workspace.objects.filter(pk=1).update(leave_reviewer=cls.md)
        Holiday.objects.create(day=VICTORY, name="Victory Day")
        Allowance.objects.create(user=cls.emp, year=2026, casual=10, annual=Decimal("5"), sick=7)

    def setUp(self):
        patcher = mock.patch("core.rules.today", return_value=TODAY)
        patcher.start()
        self.addCleanup(patcher.stop)

    def granted(self, *isos):
        r = leave.apply(self.emp, kind="annual", days={d: "full" for d in isos}, reason="Family")
        leave.forward(self.md, r, [self.gm.pk])
        leave.approve(self.gm, r)
        return r


class TheCalendar(Base):
    def test_a_weekend_day_becomes_a_working_day(self):
        self.assertTrue(rules.is_off(SAT, scope.holidays()))
        workspace.add_extra_day(self.boss, SAT.isoformat(), "Annual function")
        self.assertFalse(rules.is_weekend(SAT))
        self.assertFalse(rules.is_off(SAT, scope.holidays()))
        self.assertEqual(rules.step(THU, 1, scope.holidays()), SAT)  # Friday is still skipped

    def test_people_are_expected_late_and_absent_on_it(self):
        workspace.add_extra_day(self.boss, SAT.isoformat(), "")
        ws, hol = Workspace.get(), scope.holidays()
        self.assertEqual(rules.day_status(SAT, False, None, ws.office_start, ws.grace, hol)[0], "absent")
        self.assertEqual(rules.day_status(SAT, True, ws.office_start + 60, ws.office_start, ws.grace, hol),
                         ("in", 60))

    def test_on_a_holiday_the_holiday_stays_but_is_worked(self):
        workspace.add_extra_day(self.boss, VICTORY.isoformat(), "Year-end close")
        self.assertNotIn(VICTORY, scope.holidays())
        self.assertEqual(scope.worked_holidays(), {VICTORY: "Victory Day"})
        self.assertTrue(Holiday.objects.filter(day=VICTORY).exists())
        self.assertEqual(scope.extra_labels()[VICTORY], "Extra working day · in place of Victory Day")
        self.assertEqual([h.worked for h in workspace.holidays(self.boss)], [True])

    def test_removing_it_makes_the_day_off_again_and_keeps_office_time(self):
        x, _ = workspace.add_extra_day(self.boss, VICTORY.isoformat(), "")
        Attendance.objects.create(user=self.emp, day=VICTORY, time_in=540)
        workspace.remove_extra_day(self.boss, x.pk)
        self.assertIn(VICTORY, scope.holidays())
        self.assertTrue(Attendance.objects.filter(user=self.emp, day=VICTORY).exists())

    def test_only_a_day_off_can_be_one_once(self):
        with self.assertRaisesMessage(ValidationError, "already a working day"):
            workspace.add_extra_day(self.boss, SUN.isoformat(), "")
        workspace.add_extra_day(self.boss, SAT.isoformat(), "")
        with self.assertRaisesMessage(ValidationError, "already an extra working day"):
            workspace.add_extra_day(self.boss, SAT.isoformat(), "")
        with self.assertRaisesMessage(ValidationError, "is an extra working day"):
            workspace.save_holiday(self.boss, SAT.isoformat(), "Off")
        with self.assertRaisesMessage(ValidationError, "Pick a date"):
            workspace.add_extra_day(self.boss, "", "")

    def test_a_changed_weekend_leaves_it_doing_nothing(self):
        workspace.add_extra_day(self.boss, SAT.isoformat(), "")
        Workspace.objects.filter(pk=1).update(weekend="4")  # Friday only
        self.assertEqual([x.needed for x in workspace.extra_days(self.boss)], [False])
        self.assertEqual(scope.extra_labels(), {})  # labelled nowhere, as it changes nothing

    def test_the_coming_week_is_told(self):
        workspace.add_extra_day(self.boss, SAT.isoformat(), "Annual function")
        Holiday.objects.create(day=date(2026, 12, 15), name="Off in place of Sat 19 Dec")
        self.assertEqual(scope.coming_days(TODAY), ["Tue 15 Dec: Holiday · Off in place of Sat 19 Dec.",
                                                    "Wed 16 Dec: Holiday · Victory Day.",
                                                    "Sat 19 Dec: Extra working day · Annual function."])
        self.assertEqual(scope.coming_days(SAT), [])


class Leave(Base):
    def test_a_holiday_added_on_approved_leave_gives_the_day_back(self):
        r = self.granted("2026-12-14", "2026-12-15")
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].taken, 2)
        workspace.save_holiday(self.boss, "2026-12-15", "Off in place of Sat 19 Dec")
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].taken, 1)
        self.assertEqual(leave.cost(r), 1)

    def test_a_new_extra_working_day_never_stretches_leave_but_warns(self):
        self.granted("2026-12-17", "2026-12-20")  # Thursday and Sunday, around the weekend
        _, around = workspace.add_extra_day(self.boss, SAT.isoformat(), "")
        self.assertEqual(around, "Farhan Ali is on leave the days before and after.")
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].taken, 2)

    def test_leave_on_a_holiday_the_office_will_now_work_is_named(self):
        self.granted("2026-12-15")
        workspace.save_holiday(self.boss, "2026-12-15", "Off")
        _, around = workspace.add_extra_day(self.boss, "2026-12-15", "")
        self.assertEqual(around, "Farhan Ali is on leave that day.")

    def test_the_request_page_says_which_day_is_now_a_holiday(self):
        r = self.granted("2026-12-14", "2026-12-15")
        workspace.save_holiday(self.boss, "2026-12-15", "Off in place of Sat 19 Dec")
        self.client.force_login(self.emp)
        page = text(self.client.get(f"/leave/{r.pk}/"))
        self.assertIn("Now a holiday, not counted", page)


class WhoSetsIt(Base):
    def test_only_the_super_admin_and_the_chosen_admin(self):
        for who in (self.md, self.emp):
            with self.assertRaises(Http404):
                workspace.add_extra_day(who, SAT.isoformat(), "")
        workspace.set_calendar_admin(self.boss, self.md.pk)
        workspace.add_extra_day(self.md, SAT.isoformat(), "")
        workspace.save_holiday(self.md, "2026-12-15", "Off")
        with self.assertRaises(Http404):
            workspace.add_extra_day(self.gm, "2026-12-26", "")
        with self.assertRaises(Http404):
            workspace.set_calendar_admin(self.md, self.gm.pk)

    def test_choosing_them_is_recorded_and_tells_them(self):
        workspace.set_calendar_admin(self.boss, self.md.pk)
        a = Activity.objects.get(subject=self.md)
        self.assertEqual((a.actor, list(a.notify.all())), (self.boss, [self.md]))

    def test_only_an_admin_can_be_chosen(self):
        with self.assertRaisesMessage(ValidationError, "Pick an active admin"):
            workspace.set_calendar_admin(self.boss, self.emp.pk)

    def test_the_choice_lapses_when_they_stop_being_an_admin(self):
        workspace.set_calendar_admin(self.boss, self.md.pk)
        User.objects.filter(pk=self.md.pk).update(role=User.EMPLOYEE)
        self.md.refresh_from_db()
        with self.assertRaises(Http404):
            workspace.add_extra_day(self.md, SAT.isoformat(), "")
        self.assertIsNone(scope.calendar_admin())

    def test_the_chosen_admin_edits_the_lists_through_workspace(self):
        workspace.set_calendar_admin(self.boss, self.md.pk)
        self.client.force_login(self.md)
        r = self.client.post("/workspace/extra-days/", {"day": SAT.isoformat(), "note": "Annual function"})
        self.assertRedirects(r, "/workspace/leave/?days=extra", fetch_redirect_response=False)
        self.assertEqual(ExtraDay.objects.get().added_by, self.md)
        page = text(self.client.get("/workspace/leave/?days=extra"))
        self.assertIn("Annual function", page)
        self.assertNotIn("Default days a year What everyone", page)  # the rest stays read only

    def test_other_admins_see_no_lists(self):
        self.client.force_login(self.gm)
        page = self.client.get("/workspace/leave/").content.decode()
        self.assertNotIn("/workspace/extra-days/", page)
        self.assertEqual(self.client.post("/workspace/extra-days/", {"day": SAT.isoformat()}).status_code, 404)
