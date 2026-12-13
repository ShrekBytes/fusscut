"""Incidents: the rules in core/incidents.py, then who sees what through the real URLs."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.http import Http404
from django.utils import timezone

from core import incidents, rules, scope, stationery
from core.models import Activity, Incident, StockChange, User, Workspace
from core.tests.test_stationery import Base


class Safety(Base):
    """Base's office, a first aider (an employee), and two first-aid items."""
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fa = User.objects.create_user(email="fa@x.example", password="pw123456", name="Mitu Das")
        cls.visitor_emp = User.objects.create_user(email="sales@x.example", password="pw123456", name="Sumon Roy")
        Workspace.objects.filter(pk=1).update(first_aider=cls.fa)
        cls.wipes = cls.item("Antiseptic wipes", 40, first_aid="1", low_at=15)
        cls.gauze = cls.item("Gauze pads", 6, first_aid="1", low_at=5, unit="pad")

    def report(self, who=None, **kw):
        now = timezone.localtime()
        data = {"kind": "injury", "day": now.date().isoformat(), "time": now.strftime("%H:%M"), "place": "Kitchen",
                "what": "Cut a finger on a broken mug", **kw}
        return incidents.report(who or self.emp, data)


class Reporting(Safety):
    def test_anyone_reports_and_numbers_are_never_reused(self):
        a = self.report()
        self.assertEqual(a.code, f"INC-{a.pk:04d}")
        self.assertEqual((a.reported_by, a.status, a.kind), (self.emp, "open", "injury"))
        first = a.pk
        incidents.delete(self.boss, a, items_back=False)
        b = self.report(who=self.visitor_emp)
        self.assertGreater(b.pk, first)

    def test_kind_place_and_what_happened_are_needed(self):
        for missing, said in (("kind", "Pick what kind"), ("place", "Say where"), ("what", "Say what happened")):
            with self.assertRaisesMessage(ValidationError, said):
                self.report(**{missing: ""})

    def test_it_cannot_have_happened_in_the_future(self):
        later = timezone.localtime() + timedelta(days=1)
        with self.assertRaisesMessage(ValidationError, "future"):
            self.report(day=later.date().isoformat())

    def test_people_with_a_sign_in_and_visitors_named_in_words(self):
        a = self.report(people=[self.other.pk], visitors=["Courier, Karim", "  "])
        self.assertEqual(list(a.people.all()), [self.other])
        self.assertEqual(a.visitor_names, ["Courier, Karim"])

    def test_only_the_first_aider_and_admins_record_first_aid(self):
        a = self.report(first_aid="Cleaned it", hospital="yes", told="no")
        self.assertEqual((a.first_aid, a.hospital, a.told), ("", None, ""))
        b = self.report(who=self.fa, first_aid="Cleaned it", hospital="yes", told="no")
        self.assertEqual((b.first_aid, b.hospital, b.told), ("Cleaned it", True, "no"))

    def test_the_first_aider_and_admins_are_told_not_the_reporter(self):
        a = self.report()
        told = set(Activity.objects.get(incident=a).notify.all())
        self.assertEqual(told, {self.fa, self.boss, self.md, self.gm})
        self.assertIn(a.code, scope.updates(self.fa).get().wording(self.fa))
        self.assertFalse(scope.updates(self.other).exists())


class ItemsUsed(Safety):
    def test_saving_lowers_the_stock_with_a_change_that_names_the_incident(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        self.assertEqual(self.stock(self.wipes), 38)
        c = StockChange.objects.get(incident=a)
        self.assertEqual((c.kind, c.delta), ("use", -2))
        self.assertIn(a.code, c.why)

    def test_never_refused_stock_stops_at_zero_and_asks_for_a_count(self):
        a = self.report(items=[(self.gauze.pk, 9)])
        self.assertEqual(self.stock(self.gauze), 0)
        self.gauze.refresh_from_db()
        self.assertTrue(self.gauze.recount)
        line = a.items.get()
        self.assertEqual((line.quantity, line.taken, line.name), (9, 6, "Gauze pads"))
        stationery.change_stock(self.keeper, self.gauze, "correct", 2, "Counted", was=0)
        self.gauze.refresh_from_db()
        self.assertFalse(self.gauze.recount)

    def test_only_first_aid_items(self):
        with self.assertRaises(Http404):
            self.report(items=[(self.pen.pk, 1)])

    def test_the_storekeeper_is_told_once_as_it_becomes_low(self):
        self.report(items=[(self.wipes.pk, 20)])  # 20 left, low at 15
        self.report(items=[(self.wipes.pk, 10)])  # now low
        self.report(items=[(self.wipes.pk, 1)])
        low = Activity.objects.filter(item=self.wipes)
        self.assertEqual(low.count(), 1)
        self.assertEqual(list(low.get().notify.all()), [self.keeper])

    def test_first_aider_or_admin_adds_later_and_puts_a_wrong_line_back(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        with self.assertRaises(Http404):
            incidents.add_item(self.emp, a, self.gauze.pk, 1)
        incidents.add_item(self.fa, a, self.gauze.pk, 1)
        line = a.items.get(name="Antiseptic wipes")
        with self.assertRaises(Http404):
            incidents.put_back(self.emp, line)
        incidents.put_back(self.md, line)
        self.assertEqual(self.stock(self.wipes), 40)
        self.assertEqual([c.kind for c in StockChange.objects.filter(incident=a, item=self.wipes)], ["back", "use"])
        line.refresh_from_db()
        self.assertIsNotNone(line.removed)
        with self.assertRaises(ValidationError):
            incidents.put_back(self.md, line)  # once


class Notes(Safety):
    def test_the_first_aider_admins_and_people_involved_add_notes(self):
        a = self.report(people=[self.other.pk])
        for who in (self.fa, self.md, self.other):
            incidents.add_note(who, a, f"Note from {who.name}")
        self.assertEqual(a.notes.count(), 3)

    def test_the_reporter_alone_does_not(self):
        a = self.report(people=[self.other.pk])
        with self.assertRaises(Http404):
            incidents.add_note(self.emp, a, "Later fact")

    def test_a_note_says_something(self):
        with self.assertRaises(ValidationError):
            incidents.add_note(self.fa, self.report(), "  ")


class FollowUp(Safety):
    def follow(self, a, **kw):
        data = {"follow_up": "1", "why": "Worn screws", "action": "Refix the rail", "owner": self.keeper.pk,
                "due": (rules.today() + timedelta(days=3)).isoformat(), **kw}
        incidents.set_follow_up(self.md, a, data)
        a.refresh_from_db()
        return a

    def test_admins_only(self):
        a = self.report()
        for who in (self.fa, self.emp):
            with self.assertRaises(Http404):
                incidents.set_follow_up(who, a, {"follow_up": "1"})
        a = self.follow(a)
        self.assertEqual((a.action, a.owner), ("Refix the rail", self.keeper))

    def test_what_and_by_when_are_needed(self):
        with self.assertRaisesMessage(ValidationError, "what will be done"):
            self.follow(self.report(), action="")
        with self.assertRaisesMessage(ValidationError, "by when"):
            self.follow(self.report(), due="")

    def test_overdue_once_its_date_passes_without_done(self):
        a = self.follow(self.report(), due=(rules.today() - timedelta(days=1)).isoformat())
        self.assertTrue(incidents.overdue(a))
        a = self.follow(a, done=rules.today().isoformat())
        self.assertFalse(incidents.overdue(a))
        self.assertEqual(incidents.summary(self.md), (1, 0))


class Closing(Safety):
    def test_first_aider_or_admin_closes_one_without_follow_up_and_people_are_told(self):
        a = self.report(people=[self.other.pk])
        with self.assertRaises(Http404):
            incidents.close(self.emp, a)
        incidents.close(self.fa, a)
        self.assertEqual((a.status, a.closed_by), ("closed", self.fa))
        told = Activity.objects.filter(incident=a).latest("created").notify.all()
        self.assertEqual(set(told), {self.emp, self.other})
        with self.assertRaises(ValidationError):
            incidents.close(self.md, a)  # already

    def test_with_a_follow_up_only_admins_once_it_is_done(self):
        a = self.report()
        incidents.set_follow_up(self.md, a, {"follow_up": "1", "action": "Fix", "due": rules.today().isoformat()})
        with self.assertRaisesMessage(ValidationError, "follow-up is done"):
            incidents.close(self.md, a)
        incidents.set_follow_up(self.md, a, {"follow_up": "1", "action": "Fix", "due": rules.today().isoformat(),
                                             "done": rules.today().isoformat()})
        with self.assertRaises(Http404):
            incidents.close(self.fa, a)
        incidents.close(self.gm, a)


class Deleting(Safety):
    def test_super_admin_only_and_asked_whether_to_put_items_back(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        for who in (self.md, self.fa, self.emp):
            with self.assertRaises(Http404):
                incidents.delete(who, a, items_back=True)
        code = a.code
        incidents.delete(self.boss, a, items_back=True)
        self.assertEqual(self.stock(self.wipes), 40)
        self.assertFalse(Incident.objects.exists())
        self.assertTrue(Activity.objects.filter(text__contains=f"deleted {code}").exists())

    def test_or_left_as_used(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        incidents.delete(self.boss, a, items_back=False)
        self.assertEqual(self.stock(self.wipes), 38)


class WhoSees(Safety):
    def test_reporter_people_involved_first_aider_and_admins_only(self):
        a = self.report(people=[self.other.pk])
        for who in (self.emp, self.other, self.fa, self.md, self.boss):
            self.assertEqual(self.as_(who).get(f"/safety/incidents/{a.pk}/").status_code, 200, who.name)
        for who in (self.keeper, self.visitor_emp):
            self.assertEqual(self.as_(who).get(f"/safety/incidents/{a.pk}/").status_code, 404, who.name)
            self.assertNotContains(self.as_(who).get("/safety/incidents/"), a.code)

    def test_a_former_first_aider_sees_only_their_own(self):
        a = self.report()
        Workspace.objects.filter(pk=1).update(first_aider=None)
        self.assertEqual(self.as_(self.fa).get(f"/safety/incidents/{a.pk}/").status_code, 404)

    def test_actions_by_url_are_refused_to_others(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        line = a.items.get()
        for url in ("notes/", "close/", "follow-up/", "first-aid/", "delete/", "items/", f"items/{line.pk}/put-back/"):
            r = self.as_(self.visitor_emp).post(f"/safety/incidents/{a.pk}/{url}", {"text": "x"})
            self.assertEqual(r.status_code, 404, url)
        self.assertEqual(a.notes.count(), 0)

    def test_the_list_has_everything_for_staff_and_your_own_for_others(self):
        mine, theirs = self.report(), self.report(who=self.other, what="Slipped on water")
        html = self.as_(self.emp).get("/safety/incidents/").content.decode()
        self.assertIn(mine.code, html)
        self.assertNotIn(theirs.code, html)
        html = self.as_(self.fa).get("/safety/incidents/").content.decode()
        self.assertIn(mine.code, html)
        self.assertIn(theirs.code, html)

    def test_the_first_aider_reaches_nothing_else(self):
        self.assertEqual(self.as_(self.fa).get("/stationery/stock/").status_code, 404)
        self.assertEqual(self.as_(self.fa).get("/tasks/").status_code, 404)


class Pages(Safety):
    def test_report_through_the_form(self):
        now = timezone.localtime()
        r = self.as_(self.emp).post("/safety/report/", {
            "kind": "near_miss", "day": now.date().isoformat(), "time": now.strftime("%H:%M"), "place": "Store room",
            "what": "A box slid off the shelf", "people": [self.other.pk], "visitors": "Courier",
            "item": [self.wipes.pk], "n": ["1"]})
        a = Incident.objects.get()
        self.assertRedirects(r, f"/safety/incidents/{a.pk}/")
        self.assertEqual((a.kind, a.place, list(a.people.all())), ("near_miss", "Store room", [self.other]))
        self.assertEqual(self.stock(self.wipes), 39)

    def test_a_refused_report_keeps_what_was_typed(self):
        r = self.as_(self.emp).post("/safety/report/", {"kind": "", "place": "Store room", "what": "Box fell"})
        self.assertEqual(r.status_code, 400)
        self.assertContains(r, "Store room", status_code=400)
        self.assertContains(r, "Pick what kind", status_code=400)

    def test_the_page_shows_items_but_no_stock_to_others(self):
        a = self.report(items=[(self.wipes.pk, 2)])
        html = self.as_(self.emp).get(f"/safety/incidents/{a.pk}/").content.decode()
        self.assertIn("Antiseptic wipes", html)
        self.assertNotIn("38", html)
        self.assertNotIn("Put back", html)
        self.assertIn("Put back", self.as_(self.fa).get(f"/safety/incidents/{a.pk}/").content.decode())

    def test_overview_line_for_admins(self):
        self.report()
        self.assertContains(self.as_(self.md).get("/overview/"), "1 open incident")

    def test_export_for_first_aider_and_admins(self):
        self.report()
        self.assertEqual(self.as_(self.emp).get("/export/incidents.xlsx").status_code, 404)
        for who in (self.fa, self.md):
            self.assertEqual(self.as_(who).get("/export/incidents.xlsx").status_code, 200)


class Roles(Safety):
    def test_the_super_admin_picks_any_active_person_and_they_are_told(self):
        r = self.as_(self.boss).post("/workspace/stationery/", {"storekeeper": self.keeper.pk, "approver": self.md.pk,
                                                                "first_aider": self.keeper.pk})
        self.assertRedirects(r, "/workspace/stationery/")
        self.assertEqual(scope.first_aider(), self.keeper)  # the storekeeper may be the first aider too
        self.assertTrue(scope.updates(self.keeper).filter(text__contains="first aider").exists())

    def test_nobody_leaves_it_to_the_admins(self):
        self.as_(self.boss).post("/workspace/stationery/", {"storekeeper": self.keeper.pk, "approver": self.md.pk,
                                                            "first_aider": ""})
        self.assertIsNone(scope.first_aider())
        a = self.report()
        self.assertEqual(set(Activity.objects.get(incident=a).notify.all()), {self.boss, self.md, self.gm})

    def test_a_deactivated_first_aider_is_none(self):
        User.objects.filter(pk=self.fa.pk).update(is_active=False)
        self.assertIsNone(scope.first_aider())

    def test_only_the_super_admin(self):
        self.as_(self.md).post("/workspace/stationery/", {"first_aider": self.emp.pk})
        self.assertEqual(scope.first_aider(), self.fa)


class UpdatesLead(Safety):
    def test_an_update_opens_the_incident_and_a_deleted_one_goes_nowhere(self):
        a = self.report()
        u = scope.updates(self.fa).get()
        self.assertRedirects(self.as_(self.fa).get(f"/feed/{u.pk}/"), f"/safety/incidents/{a.pk}/")
        incidents.delete(self.boss, a, items_back=False)
        self.assertEqual(self.as_(self.fa).get(f"/feed/{u.pk}/").status_code, 404)

    def test_people_told_of_closing_read_it_and_nobody_else(self):
        a = self.report(people=[self.other.pk])
        incidents.close(self.fa, a)
        self.assertTrue(scope.updates(self.other).filter(incident=a).exists())
        self.assertFalse(scope.feed(self.visitor_emp).filter(incident=a).exists())


class ExcelFile(Safety):
    def test_three_sheets_every_field_and_counts_by_kind(self):
        from core.tests.test_excel import read
        a = self.report(people=[self.other.pk], visitors=["Courier"], items=[(self.gauze.pk, 2)])
        self.report(kind="spill", what="Water on the floor")
        sheets, _ = read(self.as_(self.md).get(f"/export/incidents.xlsx?year={rules.today().year}"))
        self.assertEqual(list(sheets), ["Incidents", "By month", "First-aid box"])
        row = next(r for r in sheets["Incidents"].values() if r.get("A") == a.code)
        self.assertIn("Nadia Rahman", row["F"])
        self.assertIn("Courier (visitor)", row["F"])
        self.assertEqual(row["I"], "2 pads Gauze pads")
        by = sheets["By month"]
        injury = next(r for r in by.values() if r.get("A") == "Injury or ill health")
        self.assertEqual(injury[chr(ord("A") + rules.today().month)], 1.0)


class ReviewFixes(Safety):
    def test_a_former_first_aider_no_longer_reads_what_they_were_told(self):
        a = self.report()
        self.assertTrue(scope.feed(self.fa).filter(incident=a).exists())
        Workspace.objects.filter(pk=1).update(first_aider=None)
        self.assertFalse(scope.feed(self.fa).filter(incident=a).exists())

    def test_the_storekeeper_reads_first_aid_use_without_who_recorded_it(self):
        a = self.report(who=self.other, items=[(self.wipes.pk, 2)])
        html = self.as_(self.keeper).get(f"/stationery/stock/{self.wipes.pk}/").content.decode()
        self.assertIn(f"Used for {a.code}", html)
        self.assertNotIn("Nadia Rahman", html)
        rows = stationery.details(self.keeper, stationery.Period.of(rules.today()))
        self.assertEqual([r[1:] for r in rows], [("First aid", "Antiseptic wipes", 2, "", f"Used for {a.code}")])

    def test_nothing_in_stock_writes_no_change_but_keeps_the_line(self):
        stationery.change_stock(self.keeper, self.gauze, "use", 6)
        a = self.report(items=[(self.gauze.pk, 2)])
        self.assertFalse(StockChange.objects.filter(incident=a).exists())
        self.assertEqual((a.items.get().quantity, a.items.get().taken), (2, 0))
        incidents.put_back(self.fa, a.items.get())  # nothing came out, nothing goes back
        self.assertEqual(self.stock(self.gauze), 0)
