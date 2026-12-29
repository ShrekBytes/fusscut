"""Incidents: the rules in core/incidents.py, then who sees what through the real URLs."""
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.http import Http404
from django.test import TransactionTestCase
from django.utils import timezone

from core import incidents, rules, scope, stationery
from core.models import ACTION_MAX, Activity, Incident, Item, StockChange, User, Workspace
from core.tests.test_stationery import Base


class Safety(Base):
    """Base's office, a first aider (an employee), and two first-aid items."""
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.fa = User.objects.create_user(email="fa@x.example", password="pw123456", name="Mitu Das")
        cls.visitor_emp = User.objects.create_user(email="sales@x.example", password="pw123456", name="Sumon Roy")
        Workspace.objects.filter(pk=1).update(first_aider=cls.fa)
        cls.wipes = cls.item("Antiseptic wipes", 40, category="first-aid", low_at=15)
        cls.gauze = cls.item("Gauze pads", 6, category="first-aid", low_at=5, unit="pad")

    def data(self, **kw):
        now = timezone.localtime()
        return {"kind": "injury", "day": now.date().isoformat(), "time": now.strftime("%H:%M"), "place": "Kitchen",
                "what": "Cut a finger on a broken mug", **kw}

    def record(self, who=None, **kw):
        return incidents.record(who or self.emp, self.data(**kw))

    def edit(self, who, a, **kw):
        a.refresh_from_db()
        keep = {"people": [(p.user_id or "", p.name, p.result) for p in a.involved.all()],
                "items": [(f"L{l.pk}", l.quantity) for l in incidents.used(a)], "version": incidents.version(a)}
        return incidents.edit(who, a, self.data(**{**keep, **kw}))

    def who(self, a):
        return [(p.said, p.result) for p in a.involved.all()]


class Recording(Safety):
    def test_anyone_records_and_numbers_are_never_reused(self):
        a = self.record()
        self.assertEqual((a.code, a.reported_by, a.kind), (f"INC-{a.pk:04d}", self.emp, "injury"))
        first = a.pk
        incidents.delete(self.boss, a, items_back=False)
        self.assertGreater(self.record(who=self.visitor_emp).pk, first)

    def test_only_kind_day_time_and_what_happened_are_needed(self):
        for missing, said in (("kind", "Pick what kind"), ("day", "Say on which day"), ("time", "Say at what time"), ("what", "Say what happened")):
            with self.assertRaisesMessage(ValidationError, said):
                self.record(**{missing: ""})
        self.assertEqual(self.record(place="").place, "")

    def test_it_cannot_have_happened_in_the_future(self):
        later = timezone.localtime() + timedelta(days=1)
        with self.assertRaisesMessage(ValidationError, "future"):
            self.record(day=later.date().isoformat())

    def test_each_person_has_their_own_result(self):
        a = self.record(kind="fire", people=[(self.other.pk, "", "hospital"), (self.emp.pk, "", "first_aid"),
                                             ("", "Courier, Karim", "ok"), ("", "  ", "ok"), (self.emp.pk, "", "ok")])
        self.assertEqual(self.who(a), [("Nadia Rahman", "hospital"), (self.emp.name, "first_aid"),
                                       ("Courier, Karim", "ok")])
        row = incidents.filtered(self.md)[0]
        self.assertEqual((row.worst, row.visitors, len(row.faces)), ("hospital", 1, 2))

    def test_people_come_from_the_list(self):
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        for pk in (self.other.pk, 99999, "x"):
            with self.assertRaisesMessage(ValidationError, "Pick people"):
                self.record(people=[(pk, "", "ok")])

    def test_the_first_aider_admins_and_people_named_are_told_not_the_recorder(self):
        a = self.record(people=[(self.other.pk, "", "ok"), (self.emp.pk, "", "ok")])
        told = set(Activity.objects.get(incident=a).notify.all())
        self.assertEqual(told, {self.fa, self.boss, self.md, self.gm, self.other})
        for who in (self.fa, self.other):
            self.assertIn(a.code, scope.updates(who).get().wording(who))
        self.assertFalse(scope.updates(self.visitor_emp).exists())


class ItemsUsed(Safety):
    def test_saving_lowers_the_stock_with_a_change_that_names_the_incident(self):
        a = self.record(items=[(self.wipes.pk, 2)])
        self.assertEqual(self.stock(self.wipes), 38)
        c = StockChange.objects.get(incident=a)
        self.assertEqual((c.kind, c.delta), ("use", -2))
        self.assertIn(a.code, c.why)

    def test_never_refused_stock_stops_at_zero_and_asks_for_a_count(self):
        a = self.record(items=[(self.gauze.pk, 9)])
        self.assertEqual(self.stock(self.gauze), 0)
        self.gauze.refresh_from_db()
        self.assertTrue(self.gauze.recount)
        line = a.items.get()
        self.assertEqual((line.quantity, line.taken, line.name), (9, 6, "Gauze pads"))
        stationery.change_stock(self.keeper, self.gauze, "correct", 2, "Counted", was=0)
        self.gauze.refresh_from_db()
        self.assertFalse(self.gauze.recount)

    def test_only_first_aid_items(self):
        for pk in (self.pen.pk, 99999, "x"):
            with self.assertRaisesMessage(ValidationError, "no longer in the first-aid box"):
                self.record(items=[(pk, 1)])

    def test_the_storekeeper_is_told_once_as_it_becomes_low(self):
        self.record(items=[(self.wipes.pk, 20)])  # 20 left, low at 15
        self.record(items=[(self.wipes.pk, 10)])  # now low
        self.record(items=[(self.wipes.pk, 1)])
        low = Activity.objects.filter(item=self.wipes)
        self.assertEqual(low.count(), 1)
        self.assertEqual(list(low.get().notify.all()), [self.keeper])
        self.assertEqual(low.get().line(self.keeper), "First aid was used and left Antiseptic wipes low")


class Editing(Safety):
    def test_the_recorder_first_aider_and_admins_not_the_others(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        for who in (self.other, self.visitor_emp, self.keeper):
            with self.assertRaises(Http404):
                self.edit(who, a, what="Changed")
        for who in (self.emp, self.fa, self.md):
            self.edit(who, a, what=f"By {who.name}")
            a.refresh_from_db()
            self.assertEqual((a.what, a.edited_by), (f"By {who.name}", who))
        self.assertEqual(a.reported_by, self.emp)

    def test_everything_can_be_corrected_and_nobody_is_told(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        self.edit(self.emp, a, kind="illness", place="", action="Went home", people=[(self.emp.pk, "", "first_aid")])
        a.refresh_from_db()
        self.assertEqual((a.kind, a.place, a.action, self.who(a)),
                         ("illness", "", "Went home", [(self.emp.name, "first_aid")]))
        self.assertFalse(Activity.objects.get(text__contains="edited").notify.exists())
        self.assertFalse(scope.may_open_incident(self.other, a))

    def test_only_the_difference_moves_the_stock(self):
        a = self.record(items=[(self.wipes.pk, 5)])
        line = f"L{a.items.get().pk}"
        for n, stock in ((5, 35), (7, 33), (2, 38)):
            self.edit(self.emp, a, items=[(line, n)])
            self.assertEqual(self.stock(self.wipes), stock)
        self.assertEqual([c.delta for c in StockChange.objects.filter(incident=a).order_by("pk")], [-5, -2, 5])
        self.edit(self.emp, a, items=[(line, 2), (self.wipes.pk, 1), (self.gauze.pk, 1)])  # picked again, and a new one
        self.assertEqual([(l.name, l.quantity) for l in incidents.used(a)], [("Antiseptic wipes", 3), ("Gauze pads", 1)])
        self.edit(self.emp, a, items=[])
        self.assertEqual((self.stock(self.wipes), self.stock(self.gauze), incidents.used(a)), (40, 6, []))

    def test_what_never_left_the_stock_does_not_come_back(self):
        a = self.record(items=[(self.gauze.pk, 9)])  # 6 in stock
        self.edit(self.emp, a, items=[(f"L{a.items.get().pk}", 7)])
        self.assertEqual(self.stock(self.gauze), 0)
        self.edit(self.emp, a, items=[(f"L{a.items.get().pk}", 4)])
        self.assertEqual((self.stock(self.gauze), a.items.get().taken), (2, 4))

    def test_another_incidents_line_is_refused(self):
        a, b = self.record(), self.record(items=[(self.wipes.pk, 1)])
        with self.assertRaises(ValidationError):
            self.edit(self.emp, a, items=[(f"L{b.items.get().pk}", 1)])

    def test_a_deleted_item_stays_on_the_record(self):
        a = self.record(items=[(self.gauze.pk, 1)])
        a.items.update(item=None)
        self.edit(self.emp, a, items=[(f"L{a.items.get().pk}", 3)])
        self.assertEqual((a.items.get().quantity, self.stock(self.gauze)), (3, 5))

    def test_someone_deactivated_since_stays(self):
        a = self.record(people=[(self.other.pk, "", "hospital")])
        User.objects.filter(pk=self.other.pk).update(is_active=False)
        self.edit(self.emp, a, what="Changed")
        self.assertEqual(self.who(a), [("Nadia Rahman", "hospital")])
        self.assertContains(self.as_(self.emp).get(f"/safety/incidents/{a.pk}/edit/"), "Nadia Rahman")

    def test_an_edit_never_undoes_one_made_meanwhile(self):
        a = self.record()
        old = incidents.version(a)
        self.edit(self.md, a, what="Corrected")
        with self.assertRaisesMessage(ValidationError, f"{self.md.name} changed this incident"):
            self.edit(self.emp, a, version=old, what="Mine")
        a.refresh_from_db()
        self.assertEqual(a.what, "Corrected")

    def test_a_refused_edit_changes_nothing(self):
        a = self.record(items=[(self.wipes.pk, 2)])
        with self.assertRaises(ValidationError):
            self.edit(self.emp, a, what="Changed", items=[(self.gauze.pk, "x")])
        a.refresh_from_db()
        self.assertEqual((a.what, a.edited, self.stock(self.wipes)), ("Cut a finger on a broken mug", None, 38))


class Deleting(Safety):
    def test_super_admin_only_and_asked_whether_to_put_items_back(self):
        a = self.record(items=[(self.wipes.pk, 2)])
        for who in (self.md, self.fa, self.emp):
            with self.assertRaises(Http404):
                incidents.delete(who, a, items_back=True)
        code = a.code
        incidents.delete(self.boss, a, items_back=True)
        self.assertEqual(self.stock(self.wipes), 40)
        self.assertFalse(Incident.objects.exists())
        self.assertTrue(Activity.objects.filter(text__contains=f"deleted {code}").exists())

    def test_or_left_as_used(self):
        a = self.record(items=[(self.wipes.pk, 2)])
        incidents.delete(self.boss, a, items_back=False)
        self.assertEqual(self.stock(self.wipes), 38)


class WhoSees(Safety):
    def test_recorder_people_involved_first_aider_and_admins_only(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        for who in (self.emp, self.other, self.fa, self.md, self.boss):
            self.assertEqual(self.as_(who).get(f"/safety/incidents/{a.pk}/").status_code, 200, who.name)
        for who in (self.keeper, self.visitor_emp):
            self.assertEqual(self.as_(who).get(f"/safety/incidents/{a.pk}/").status_code, 404, who.name)
            self.assertNotContains(self.as_(who).get("/safety/incidents/"), a.code)

    def test_a_former_first_aider_sees_only_their_own(self):
        a = self.record()
        Workspace.objects.filter(pk=1).update(first_aider=None)
        self.assertEqual(self.as_(self.fa).get(f"/safety/incidents/{a.pk}/").status_code, 404)

    def test_actions_by_url_are_refused_to_others(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        for who in (self.visitor_emp, self.other):  # the second may open it, not change it
            for url in ("edit/", "delete/"):
                r = self.as_(who).post(f"/safety/incidents/{a.pk}/{url}", {"what": "x", "items": "keep"})
                self.assertEqual(r.status_code, 404, url)
        self.assertEqual(self.as_(self.other).get(f"/safety/incidents/{a.pk}/edit/").status_code, 404)
        self.assertNotContains(self.as_(self.other).get(f"/safety/incidents/{a.pk}/"), "/edit/")

    def test_the_list_has_everything_for_staff_and_your_own_for_others(self):
        mine, theirs = self.record(), self.record(who=self.other, what="Slipped on water")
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
    def post(self, url, **kw):
        now = timezone.localtime()
        return self.as_(self.emp).post(url, {
            "kind": "near_miss", "day": now.date().isoformat(), "time": now.strftime("%H:%M"), "place": "Store room",
            "what": "A box slid off the shelf", **kw})

    def test_record_then_edit_through_the_form(self):
        r = self.post("/safety/record/", row=["0", "3"], **{"who-0": self.other.pk, "result-0": "hospital", "who-3": "",
                      "name-3": "Courier", "result-3": "ok"}, item=[self.wipes.pk], n=["1"])
        a = Incident.objects.get()
        self.assertRedirects(r, f"/safety/incidents/{a.pk}/")
        self.assertEqual((a.kind, a.place, self.who(a)),
                         ("near_miss", "Store room", [("Nadia Rahman", "hospital"), ("Courier", "ok")]))
        self.assertEqual(self.stock(self.wipes), 39)
        html = self.as_(self.emp).get(f"/safety/incidents/{a.pk}/edit/").content.decode()
        for part in ("A box slid off the shelf", "Courier", f'value="L{a.items.get().pk}"', 'value="hospital" checked'):
            self.assertIn(part, html)
        self.post(f"/safety/incidents/{a.pk}/edit/", what="A crate slid off", version="")
        a.refresh_from_db()
        self.assertEqual((a.what, self.who(a), self.stock(self.wipes)), ("A crate slid off", [], 40))
        self.assertContains(self.as_(self.md).get(f"/safety/incidents/{a.pk}/"), f"by {self.emp.name}")

    def test_without_script_the_pickers_send_a_person_and_a_visitor(self):
        self.post("/safety/record/", people=[self.other.pk], visitors="Courier", item="", n="1")
        self.assertEqual(self.who(Incident.objects.get()), [("Nadia Rahman", ""), ("Courier", "")])

    def test_a_refused_record_keeps_what_was_typed(self):
        r = self.post("/safety/record/", kind="", row="0", item=[self.wipes.pk], n=["4"],
                      **{"who-0": self.other.pk, "result-0": "first_aid"})
        for part in ("Store room", "Pick what kind", 'value="first_aid" checked', 'value="4"'):
            self.assertContains(r, part, status_code=400)

    def test_an_item_retired_meanwhile_loses_nothing_else(self):
        Item.objects.filter(pk=self.gauze.pk).update(retired=True)
        r = self.post("/safety/record/", item=[self.gauze.pk, self.wipes.pk], n=["1", "2"])
        self.assertContains(r, "no longer in the first-aid box", status_code=400)
        self.assertContains(r, "A box slid off the shelf", status_code=400)
        self.assertFalse(Incident.objects.exists())

    def test_nonsense_is_refused_not_an_error(self):
        long = "9" * 5000
        for bad in ({"row": "0", "who-0": "²"}, {"row": "0", "who-0": long}, {"item": ["²"], "n": ["1"]},
                    {"item": [long], "n": ["1"]}, {"item": [self.wipes.pk], "n": [long]}, {"day": "0001-01-01"},
                    {"day": "0026-12-20"}):
            self.assertEqual(self.post("/safety/record/", **bad).status_code, 400, str(bad)[:60])
        for url in ("/safety/incidents/?month=0001-01", "/safety/incidents/?month=²²²²-01",
                    "/export/incidents.xlsx?year=²", f"/export/incidents.xlsx?year={long}"):
            self.assertEqual(self.as_(self.md).get(url).status_code, 200, url[:60])

    def test_everyone_gets_the_same_form(self):
        import re

        def fields(who):
            html = self.as_(who).get("/safety/record/").content.decode()
            return re.findall(r'<(?:input|textarea|select)[^>]*name="([^"]+)"', html[html.index('class="irep"'):])
        once = ("kind", "day", "time", "place", "what", "action", "visitors")
        self.assertEqual([fields(self.emp).count(n) for n in once], [6, 1, 1, 1, 1, 1, 1])
        self.assertEqual(fields(self.emp), fields(self.boss))
        self.assertEqual(fields(self.emp), fields(self.fa))

    def test_the_page_shows_items_but_no_stock_to_others(self):
        a = self.record(items=[(self.wipes.pk, 2)])
        html = self.as_(self.emp).get(f"/safety/incidents/{a.pk}/").content.decode()
        items = html[html.index('id="iu-h"'):html.index("</article>")]
        self.assertIn("Antiseptic wipes", items)
        self.assertNotIn(">38", items)
        self.assertNotIn("out of stock", items)

    def test_the_overview_says_nothing_of_incidents(self):
        self.record()
        self.assertNotContains(self.as_(self.md).get("/overview/"), "incident")

    def test_export_writes_the_year_of_the_picked_month(self):
        r = self.as_(self.md).get("/safety/incidents/?month=2025-03")
        self.assertContains(r, "/export/incidents.xlsx?year=2025")

    def test_export_for_first_aider_and_admins(self):
        self.record()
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
        a = self.record()
        self.assertEqual(set(Activity.objects.get(incident=a).notify.all()), {self.boss, self.md, self.gm})

    def test_a_deactivated_first_aider_is_none(self):
        User.objects.filter(pk=self.fa.pk).update(is_active=False)
        self.assertIsNone(scope.first_aider())

    def test_only_the_super_admin(self):
        self.as_(self.md).post("/workspace/stationery/", {"first_aider": self.emp.pk})
        self.assertEqual(scope.first_aider(), self.fa)


class UpdatesLead(Safety):
    def test_an_update_opens_the_incident_and_a_deleted_one_goes_nowhere(self):
        a = self.record()
        u = scope.updates(self.fa).get()
        self.assertRedirects(self.as_(self.fa).get(f"/feed/{u.pk}/"), f"/safety/incidents/{a.pk}/")
        incidents.delete(self.boss, a, items_back=False)
        self.assertEqual(self.as_(self.fa).get(f"/feed/{u.pk}/").status_code, 404)

    def test_people_named_read_it_and_nobody_else(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        self.assertTrue(scope.updates(self.other).filter(incident=a).exists())
        self.assertFalse(scope.feed(self.visitor_emp).filter(incident=a).exists())


    def test_deleting_brings_no_update_back_to_someone_taken_off_it(self):
        a = self.record(people=[(self.other.pk, "", "ok")])
        self.edit(self.emp, a, people=[])
        self.assertFalse(scope.updates(self.other).exists())
        incidents.delete(self.boss, a, items_back=False)
        self.assertFalse(scope.updates(self.other).exists())


class Moving(TransactionTestCase):
    """Migration 0024 on incidents as they were before it."""
    def migrate(self, name):
        ex = MigrationExecutor(connection)
        ex.migrate([("core", name)])
        return MigrationExecutor(connection).loader.project_state([("core", name)]).apps

    def tearDown(self):
        ex = MigrationExecutor(connection)
        ex.migrate(ex.loader.graph.leaf_nodes())

    def test_nothing_written_is_lost_and_numbers_are_not_reused(self):
        # 0024 can't be undone, so start from an empty database
        with connection.cursor() as c:
            c.execute("PRAGMA foreign_keys = OFF")
            for t in connection.introspection.table_names():
                c.execute(f'DROP TABLE "{t}"')
        old = self.migrate("0023_incidents")
        U, I = old.get_model("core", "User"), old.get_model("core", "Incident")
        ann, bob = U.objects.create(email="a@x.example", name="Ann"), U.objects.create(email="b@x.example", name="Bob")
        mk = lambda **k: I.objects.create(**{"kind": "injury", "happened": timezone.now(), "place": "Hall",
                                             "what": "Fell", "reported_by": ann, **k})
        one, two, big = (mk(hospital=True), mk(kind="unsafe", hospital=True, told="yes", visitors="Rina\nKarim"),
                         mk(first_aid="f" * 2000, follow_up=True, why="w" * 2000, action="a" * 2000, owner=bob))
        one.people.add(bob)
        none = mk(first_aid="None needed", hospital=False)
        none.people.add(ann)
        last = mk()
        last_pk = last.pk
        last.delete()
        new = self.migrate("0024_simpler_incidents")
        I = new.get_model("core", "Incident")
        said = lambda pk: [(p.user and p.user.name or p.name, p.result) for p in I.objects.get(pk=pk).involved.all()]
        self.assertEqual(said(one.pk), [("Bob", "hospital")])
        self.assertEqual((said(two.pk), I.objects.get(pk=two.pk).kind), ([("Rina", ""), ("Karim", "")], "near_miss"))
        self.assertEqual(I.objects.get(pk=two.pk).action, "Someone went to hospital.\nAn authority was told.")
        self.assertEqual(said(none.pk), [("Ann", "")])
        self.assertEqual(I.objects.get(pk=none.pk).action, "None needed\nNobody went to hospital.")
        action = I.objects.get(pk=big.pk).action
        for part in ("f" * 2000, "w" * 2000, "a" * 2000, "by Bob"):
            self.assertIn(part, action)
        self.assertLess(len(action), ACTION_MAX)
        fresh = I.objects.create(kind="other", happened=timezone.now(), what="x", reported_by_id=ann.pk)
        self.assertGreater(fresh.pk, last_pk)


class ExcelFile(Safety):
    def test_three_sheets_every_field_and_counts_by_kind(self):
        from core.tests.test_excel import read
        a = self.record(people=[(self.other.pk, "", "hospital"), ("", "Courier", "ok")],
                        items=[(self.gauze.pk, 2)])
        self.record(kind="spill", what="Water on the floor")
        sheets, _ = read(self.as_(self.md).get(f"/export/incidents.xlsx?year={rules.today().year}"))
        self.assertEqual(list(sheets), ["Incidents", "By month", "First-aid box"])
        row = next(r for r in sheets["Incidents"].values() if r.get("A") == a.code)
        self.assertIn("Nadia Rahman: Hospital", row["F"])
        self.assertIn("Courier (visitor): Not hurt", row["F"])
        self.assertEqual(row["I"], "2 pads Gauze pads")
        by = sheets["By month"]
        injury = next(r for r in by.values() if r.get("A") == "Injury")
        self.assertEqual(injury[chr(ord("A") + rules.today().month)], 1.0)


class ReviewFixes(Safety):
    def test_a_former_first_aider_no_longer_reads_what_they_were_told(self):
        a = self.record()
        self.assertTrue(scope.feed(self.fa).filter(incident=a).exists())
        Workspace.objects.filter(pk=1).update(first_aider=None)
        self.assertFalse(scope.feed(self.fa).filter(incident=a).exists())

    def test_the_storekeeper_reads_first_aid_use_without_who_recorded_it(self):
        a = self.record(who=self.other, items=[(self.wipes.pk, 2)])
        html = self.as_(self.keeper).get(f"/stationery/stock/{self.wipes.pk}/").content.decode()
        self.assertIn(f"Used for {a.code}", html)
        self.assertNotIn("Nadia Rahman", html)
        rows = stationery.details(self.keeper, stationery.Period.of(rules.today()))
        self.assertEqual([r[1:] for r in rows], [("First aid", "Antiseptic wipes", 2, "", f"Used for {a.code}")])

    def test_nothing_in_stock_writes_no_change_but_keeps_the_line(self):
        stationery.change_stock(self.keeper, self.gauze, "use", 6)
        a = self.record(items=[(self.gauze.pk, 2)])
        self.assertFalse(StockChange.objects.filter(incident=a).exists())
        self.assertEqual((a.items.get().quantity, a.items.get().taken), (2, 0))
        self.edit(self.fa, a, items=[])  # nothing came out, nothing goes back
        self.assertEqual(self.stock(self.gauze), 0)
