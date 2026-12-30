"""A day off the office makes up for on another day (PLAN.md, Holidays). Friday and Saturday weekend, today is
Sunday 13 Dec 2026: Thursday 17 Dec is given off, and Saturday 19 or 26 Dec worked instead."""
from datetime import date

from django.core.exceptions import ValidationError
from django.http import Http404

from core import leave, rules, scope, workspace
from core.models import Activity, ExtraDay, Holiday, User, Workspace
from core.tests.test_extra_days import SAT, SUN, THU, VICTORY, Base, text

LATER = date(2026, 12, 26)


class SwapBase(Base):
    def swap(self, day=THU, makeup=SAT, holiday=None, name="Office closed", swap=True):
        return workspace.save_holiday(self.boss, day.isoformat(), name, swap=swap,
                                      makeup=makeup.isoformat() if makeup else "", holiday=holiday)[0]

    def told(self):
        return [a.line(self.emp) for a in scope.updates(self.emp).order_by("pk")]


class Swaps(SwapBase):
    def test_one_entry_gives_one_day_off_and_works_another(self):
        self.swap()
        self.assertIn(THU, scope.holidays())
        self.assertFalse(rules.is_off(SAT, scope.holidays()))
        self.assertEqual(scope.extra_labels()[SAT], "Extra working day · making up for Thu 17 Dec")
        self.assertIn("Thu 17 Dec: Holiday · Office closed · made up on Sat 19 Dec.", scope.coming_days(date(2026, 12, 13)))
        self.assertEqual(self.told(), ["Thu 17 Dec is a day off. The office works Sat 19 Dec instead."])

    def test_the_make_up_day_can_wait_then_move(self):
        h = self.swap(makeup=None)
        self.assertTrue(workspace.is_owed(h))
        self.swap(holiday=h)
        h = Holiday.objects.get(pk=h.pk)
        self.swap(holiday=h, makeup=LATER)
        self.assertEqual([x.day for x in ExtraDay.objects.all()], [LATER])
        self.assertEqual(self.told(), ["Thu 17 Dec is a day off. It will be made up on a day not set yet.",
                                       "The office works Sat 19 Dec to make up for Thu 17 Dec.",
                                       "The make-up day for Thu 17 Dec moved from Sat 19 Dec to Sat 26 Dec."])

    def test_a_new_name_tells_nobody(self):
        h = self.swap()
        self.swap(holiday=h, name="Power cut")
        self.assertEqual(len(self.told()), 1)

    def test_two_entries_made_by_hand_become_a_swap(self):
        h = workspace.save_holiday(self.boss, THU.isoformat(), "Office closed")[0]
        x, _ = workspace.add_extra_day(self.boss, SAT.isoformat(), "Making up")
        self.assertEqual(self.told(), [])  # ordinary entries are not Updates
        self.swap(holiday=h)
        self.assertEqual(ExtraDay.objects.get(), x)
        self.assertEqual(Holiday.objects.get(pk=h.pk).made_up, x)

    def test_removing_both_or_only_the_make_up_day(self):
        h = self.swap()
        workspace.remove_holiday(self.boss, h.pk, only_makeup=True)
        h = Holiday.objects.get(pk=h.pk)
        self.assertTrue(h.swap and workspace.is_owed(h))
        self.assertFalse(ExtraDay.objects.exists())
        self.swap(holiday=h)
        workspace.remove_holiday(self.boss, h.pk)
        self.assertFalse(ExtraDay.objects.exists() or Holiday.objects.filter(day=THU).exists())
        self.assertEqual(self.told()[-1], "Thu 17 Dec is not a day off any more, so Sat 19 Dec is off again.")

    def test_removing_the_extra_day_leaves_the_day_off_to_make_up(self):
        h = self.swap()
        workspace.remove_extra_day(self.boss, ExtraDay.objects.get().pk)
        self.assertTrue(workspace.is_owed(Holiday.objects.get(pk=h.pk)))
        self.assertIn("The make-up day for Thu 17 Dec is not set yet.", self.told()[-1])

    def test_it_can_become_just_a_day_off(self):
        h = self.swap()
        self.swap(holiday=h, swap=False)
        self.assertFalse(ExtraDay.objects.exists())
        self.assertEqual(self.told()[-1], "Thu 17 Dec is no longer made up on another day, so Sat 19 Dec is off again.")

    def test_days_that_make_no_sense_are_refused(self):
        with self.assertRaisesMessage(ValidationError, "already a working day"):
            self.swap(makeup=SUN)
        with self.assertRaisesMessage(ValidationError, "can't be the day off itself"):
            self.swap(makeup=THU)
        with self.assertRaisesMessage(ValidationError, "weekend day already"):
            self.swap(day=SAT, makeup=LATER)
        self.assertFalse(Holiday.objects.exclude(day=VICTORY).exists())
        self.swap()
        with self.assertRaisesMessage(ValidationError, "already makes up for Thu 17 Dec"):
            self.swap(day=SUN)
        with self.assertRaisesMessage(ValidationError, "makes up for"):
            workspace.add_extra_day(self.boss, THU.isoformat(), "")

    def test_leave_on_the_day_off_comes_back_and_leave_around_the_make_up_day_is_named(self):
        self.granted("2026-12-17", "2026-12-20")
        _, around = workspace.save_holiday(self.boss, THU.isoformat(), "Office closed", swap=True, makeup=SAT.isoformat())
        self.assertEqual(leave.balances(self.emp, 2026)["annual"].taken, 1)
        self.assertIn("Farhan Ali is on leave", around)

    def test_the_old_date_of_the_holiday_being_moved_is_no_make_up_day(self):
        h = self.swap(swap=False)
        for was in (h, self.swap(holiday=h)):  # an ordinary holiday, then a swap
            with self.assertRaisesMessage(ValidationError, "already a working day"):
                self.swap(day=SUN, makeup=THU, holiday=was)
        self.assertEqual(Holiday.objects.get(pk=h.pk).day, THU)

    def test_changing_both_days_says_the_old_make_up_day_is_off_again(self):
        h = self.swap()
        self.swap(day=SUN, makeup=LATER, holiday=h)
        self.assertEqual(self.told()[-1], "The day off on Thu 17 Dec changed: Sun 20 Dec is a day off. "
                                          "The office works Sat 26 Dec instead. Sat 19 Dec is off again.")

    def test_dropping_a_make_up_still_owed_is_told_after_the_day_off(self):
        past = date(2026, 12, 3)
        h = self.swap(day=past, makeup=None)
        self.swap(day=past, holiday=h, swap=False)
        self.assertEqual(self.told()[-1], "Thu 03 Dec is no longer made up on another day.")
        self.swap(day=past, makeup=None, holiday=h)
        workspace.remove_holiday(self.boss, h.pk)
        self.assertEqual(self.told()[-1], "Thu 03 Dec is not a day off any more.")

    def test_a_holiday_that_is_a_make_up_day_stays_put(self):
        self.swap(makeup=VICTORY)
        v = Holiday.objects.get(day=VICTORY)
        with self.assertRaisesMessage(ValidationError, "Victory Day is the make-up day for Thu 17 Dec"):
            workspace.save_holiday(self.boss, "2026-12-15", "Victory Day", holiday=v)
        with self.assertRaisesMessage(ValidationError, "Change Office closed first"):
            workspace.remove_holiday(self.boss, v.pk)
        workspace.save_holiday(self.boss, VICTORY.isoformat(), "Bijoy Dibosh", holiday=v)  # a new name is fine
        self.client.force_login(self.boss)
        r = self.client.post(f"/workspace/holidays/{v.pk}/delete/", follow=True)
        self.assertContains(r, "is the make-up day for Thu 17 Dec")

    def test_a_changed_weekend_leaves_a_swap_editable(self):
        h = self.swap()
        Workspace.objects.filter(pk=1).update(weekend="3,4")  # Thursday and Friday
        self.swap(holiday=h, name="Power cut")
        self.swap(holiday=Holiday.objects.get(pk=h.pk), makeup=date(2026, 12, 25))
        self.assertEqual(ExtraDay.objects.get().day, date(2026, 12, 25))

    def test_two_past_days_tell_nobody(self):
        self.swap(day=date(2026, 12, 3), makeup=date(2026, 12, 5))
        self.assertEqual(self.told(), [])

    def test_admins_who_log_no_work_are_not_told_but_see_it_in_activity(self):
        self.swap()
        self.assertFalse(scope.updates(self.md).exists())
        self.assertTrue(scope.feed(self.md).filter(kind=Activity.LEAVE).exists())

    def test_what_a_swap_told_stays_hidden_from_those_not_told(self):
        self.swap()
        new = User.objects.create_user(email="new@x.example", password="pw123456", name="New Person")
        self.assertFalse(scope.feed(new).exists())

    def test_the_lists_group_what_is_still_to_make_up(self):
        self.swap()
        groups = workspace.in_groups(workspace.holidays(self.boss), workspace.is_owed)
        self.assertEqual([(g, [h.name for h in hs]) for g, hs in groups],
                         [("To make up", ["Office closed"]), ("Coming", ["Victory Day"])])


class Pages(SwapBase):
    def test_add_change_and_remove_through_the_pages(self):
        self.client.force_login(self.boss)
        form = {"day": THU.isoformat(), "name": "Office closed", "swap": "1", "makeup": ""}
        self.assertRedirects(self.client.post("/workspace/holidays/", form), "/workspace/leave/")
        h = Holiday.objects.get(day=THU)
        self.assertIn("No make-up day yet", text(self.client.get("/workspace/leave/")))
        r = self.client.post(f"/workspace/holidays/{h.pk}/", {**form, "makeup": SAT.isoformat()}, headers={"HX-Request": "true"})
        self.assertEqual(r["HX-Redirect"], "/workspace/leave/")
        self.assertIn("Made up on Sat 19 Dec", text(self.client.get("/workspace/leave/")))
        self.assertIn("Making up for Thu 17 Dec", text(self.client.get("/workspace/leave/?days=extra")))
        self.assertContains(self.client.get(f"/workspace/holidays/{h.pk}/"), 'data-was="2026-12-19"')
        self.assertContains(self.client.get(f"/workspace/holidays/{h.pk}/delete/"), "Only Sat 19 Dec")
        self.client.post(f"/workspace/holidays/{h.pk}/delete/", {"only": "makeup"})
        self.assertFalse(ExtraDay.objects.exists())
        self.client.post(f"/workspace/holidays/{h.pk}/delete/")
        self.assertFalse(Holiday.objects.filter(day=THU).exists())

    def test_the_extra_days_list_also_asks_which_day_to_remove(self):
        h = self.swap()
        self.client.force_login(self.boss)
        url = f"/workspace/holidays/{h.pk}/delete/"
        self.assertContains(self.client.get("/workspace/leave/?days=extra"), f"{url}?year=2026&amp;days=extra")
        self.assertContains(self.client.get(url + "?days=extra"), "Remove both")
        self.assertRedirects(self.client.post(url, {"days": "extra"}), "/workspace/leave/?days=extra")
        self.assertFalse(ExtraDay.objects.exists())

    def test_a_mistake_keeps_what_was_typed(self):
        self.client.force_login(self.boss)
        r = self.client.post("/workspace/holidays/", {"day": THU.isoformat(), "name": "Office closed", "swap": "1",
                                                      "makeup": SUN.isoformat()})
        self.assertContains(r, "already a working day", status_code=400)
        self.assertContains(r, "Office closed", status_code=400)

    def test_nobody_else_opens_the_forms(self):
        h = self.swap()
        for who in (self.md, self.emp):
            self.client.force_login(who)
            for url in ("/workspace/holidays/", f"/workspace/holidays/{h.pk}/", f"/workspace/holidays/{h.pk}/delete/"):
                self.assertEqual(self.client.get(url).status_code, 404)
                self.assertEqual(self.client.post(url).status_code, 404)
        with self.assertRaises(Http404):
            workspace.save_holiday(self.md, THU.isoformat(), "Off")

    def test_everyone_sees_it_on_their_pages(self):
        self.swap()
        a = scope.updates(self.emp).get()
        self.client.force_login(self.emp)
        self.assertRedirects(self.client.get(f"/feed/{a.pk}/"), "/leave/")
        self.assertIn("made up on Sat 19 Dec", text(self.client.get("/leave/")))
        self.assertIn("The office works Sat 19 Dec instead", text(self.client.get("/updates/")))

    def test_a_past_day_off_says_when_it_is_made_up(self):
        self.swap(day=date(2026, 12, 10))
        self.client.force_login(self.gm)
        self.assertIn("Office closed, made up on Sat 19 Dec", text(self.client.get("/overview/2026-12-10/")))
        self.client.force_login(self.emp)
        self.assertIn("made up on Sat 19 Dec", text(self.client.get("/attendance/?f=all")))
