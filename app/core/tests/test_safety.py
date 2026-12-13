"""Safety's First-aid box: first-aid items are stationery items everyone may see, through the real URLs."""
from django.core.exceptions import ValidationError
from django.http import Http404

from core import stationery
from core.tests.test_excel import read, row
from core.tests.test_stationery import Base, png


class FirstAidItem(Base):
    def test_first_aid_turns_requests_off_and_it_cannot_be_asked_for(self):
        gauze = self.item("Gauze pads", 6, first_aid="1")  # the switch wins over "Can be requested"
        self.assertTrue(gauze.first_aid)
        self.assertFalse(gauze.requestable)
        with self.assertRaises(Http404):
            self.ask(1, item=gauze)
        self.assertNotContains(self.as_(self.emp).get("/stationery/mine/"), "Gauze pads")

    def test_an_item_with_open_requests_cannot_become_first_aid(self):
        self.ask()
        with self.assertRaisesMessage(ValidationError, "open requests"):
            stationery.save_item(self.keeper, self.pen, {"name": "Ballpoint pen", "requestable": "1", "first_aid": "1"})


class Box(Base):
    """Three first-aid items, the box's own check, and one retired."""
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.gauze = cls.item("Gauze pads", 6, first_aid="1", low_at=10, unit="pad")
        cls.gel = cls.item("Burn gel", 3, first_aid="1", due_kind="expires", due="2030-03-01")
        cls.box = cls.item("First-aid box", 1, first_aid="1", box="1", due_kind="check", due="2030-02-12", due_every=3)
        cls.old = cls.item("Eye wash", 9, first_aid="1")
        stationery.set_retired(cls.keeper, cls.old, True)



class FirstAidBox(Box):
    def page(self, who):
        return self.as_(who).get("/safety/").content.decode()

    def test_everyone_sees_each_first_aid_item_and_how_many(self):
        html = self.page(self.emp)
        for text in ("Gauze pads", "6 pads", "Burn gel", "01 Mar 2030", "Tanvir Ahmed"):
            self.assertIn(text, html)
        self.assertNotIn("Eye wash", html)  # retired

    def test_other_items_stay_hidden(self):
        html = self.page(self.emp)
        self.assertNotIn("Ballpoint pen", html)
        self.assertNotIn("Calculator", html)

    def test_only_the_storekeeper_and_admins_see_what_needs_attention(self):
        for who in (self.emp, self.other):
            html = self.page(who)
            self.assertNotIn("Low at", html)
            self.assertNotIn(">Low<", html)
            self.assertNotIn("/stationery/stock/", html)
            self.assertNotIn("Export", html)
        for who in (self.keeper, self.md):
            html = self.page(who)
            self.assertIn("Low at", html)
            self.assertIn(">Low<", html)
            self.assertIn(f"/stationery/stock/{self.gauze.pk}/", html)

    def test_the_box_check_is_beside_the_items_not_one_of_them(self):
        stationery.mark_done(self.keeper, self.box, "2030-05-12", "2030-02-12")
        html = self.page(self.emp)
        self.assertIn("Last checked", html)
        self.assertNotIn("Next check", html)
        self.assertNotIn(f'"/stationery/stock/{self.box.pk}/done/"', html)
        self.assertIn("Next check", self.page(self.keeper))
        self.assertIn(f"/stationery/stock/{self.box.pk}/done/", self.page(self.keeper))

    def test_the_box_stays_beside_the_items_once_checked_with_no_next_date(self):
        stationery.mark_done(self.keeper, self.box, "", "2030-02-12")
        for who in (self.emp, self.keeper):
            html = self.page(who)
            self.assertIn("Last checked", html)
            self.assertIn("2 items", html)  # gauze and gel; the box is not one of them

    def test_other_checked_items_are_in_the_list(self):
        self.item("Defibrillator", 1, first_aid="1", due_kind="check", due="2030-01-05", due_every=1)
        html = self.page(self.emp)
        self.assertIn("Check 05 Jan 2030", html)
        self.assertIn("3 items", html)
        self.assertNotIn("Defibrillator checked", html)

    def test_one_item_is_the_box(self):
        other = self.item("Spare box", 1, first_aid="1", box="1")
        self.box.refresh_from_db()
        self.assertTrue(other.box)
        self.assertFalse(self.box.box)  # the new one took it
        self.assertFalse(self.item("Torch", 1, box="1").box)  # only a first-aid item can be the box

    def test_a_first_aid_items_picture_is_open_to_everyone(self):
        stationery.save_item(self.keeper, self.gauze, {"name": "Gauze pads", "first_aid": "1"}, png())
        self.assertEqual(self.as_(self.emp).get(f"/stationery/items/{self.gauze.pk}/picture/").status_code, 200)
        self.assertEqual(self.as_(self.emp).get(f"/stationery/items/{self.calc.pk}/picture/").status_code, 404)

    def test_signed_out_people_see_nothing(self):
        self.assertEqual(self.client.get("/safety/").status_code, 302)


class Export(Box):
    def test_only_the_storekeeper_and_admins_have_it(self):
        self.assertEqual(self.as_(self.emp).get("/export/first-aid.xlsx").status_code, 404)
        for who in (self.keeper, self.md):
            self.assertEqual(self.as_(who).get("/export/first-aid.xlsx").status_code, 200)

    def test_one_sheet_of_every_first_aid_item_and_what_was_last_done(self):
        stationery.mark_done(self.keeper, self.box, "2030-05-12", "2030-02-12")
        sheets, _ = read(self.as_(self.md).get("/export/first-aid.xlsx"))
        box = sheets["First-aid box"]
        self.assertEqual(list(box[4].values()), ["Item", "In stock", "Low at", "What is due", "Date", "Low", "Due",
                                                 "Last done", "Done by"])
        self.assertEqual(row(box, "Gauze pads"), ["Gauze pads", 6.0, 10.0, "Yes"])  # blanks are left out
        checked = next(list(r.values()) for n, r in box.items() if n > 4 and r["A"] == "First-aid box")  # not the title
        self.assertEqual(checked[0:3], ["First-aid box", 1.0, "Check"])
        self.assertEqual(checked[-1], "Tanvir Ahmed")
        names = [r.get("A") for r in box.values()]
        self.assertNotIn("Eye wash", names)  # retired
        self.assertNotIn("Ballpoint pen", names)
