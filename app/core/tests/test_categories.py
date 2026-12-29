"""Stock's categories: sorting items, First aid as one of them, and renaming and deleting. Through the real URLs."""
from importlib import import_module

from django.core.exceptions import ValidationError
from django.http import Http404

from core import stationery
from core.models import Category, Item
from core.tests.test_stationery import HX, Base

STOCK = "/stationery/stock/"


class Categories(Base):
    def cat(self, name="Kitchen"):
        return Category.objects.get(name=name)

    def save(self, item, **kw):
        return stationery.save_item(self.keeper, item, {"name": item.name, "requestable": "1", **kw})

    def names(self, who, url=STOCK):
        """The categories listed, and the items shown without a search."""
        r = self.as_(who).get(url)
        return [c["name"] for c in r.context["cats"]], [i.name for i in (r.context["cat"] or {"items": []})["items"]]

    def test_items_already_there_are_sorted_by_name_then_icon(self):
        place = import_module("core.migrations.0026_item_categories").place
        for name, icon, where in (("Hand towel tissue", "box", "Cleaning"), ("Paper cups", "box", "Kitchen"),
                                  ("Glasses", "box", "Kitchen"), ("Visiting card, sales", "box", "Cards"),
                                  ("Paper clip", "box", "Writing and desk"), ("A4 file", "box", "Paper and files"),
                                  ("Smoke detector", "box", "Fire safety"), ("Faber 1112", "pen", "Writing and desk"),
                                  ("Umbrella", "box", None)):
            with self.subTest(name):
                self.assertEqual(place(name, icon), where)

    def test_a_new_one_is_made_with_the_item_and_never_twice(self):
        a = self.item("Umbrella", 1, category="new", new_category="  Rain   gear ")
        b = self.item("Raincoat", 1, category="new", new_category="rain GEAR")
        self.assertEqual(a.category.name, "Rain gear")
        self.assertEqual(a.category, b.category)
        self.assertIsNone(self.item("Boots", 1, category="new", new_category="other").category)
        self.assertTrue(self.item("Gauze", 1, category="new", new_category="First Aid").first_aid)

    def test_capitals_beyond_english_letters_are_the_same_name(self):
        a = self.item("Umbrella", 1, category="new", new_category="Ärzte")
        self.assertEqual(self.item("Boots", 1, category="new", new_category="ärzte").category, a.category)
        with self.assertRaisesMessage(ValidationError, "already a category"):
            stationery.rename_category(self.keeper, self.cat(), "ÄRZTE")

    def test_what_is_typed(self):
        n = Category.objects.count()
        for typed, says in (({"category": "new"}, "Name the new"), ({"category": "999"}, "is gone"),
                            ({"category": "x"}, "is gone"), ({"category": "new", "new_category": "x" * 41}, "under 40"),
                            ({"category": "new", "new_category": "Kept out", "low_at": "x"}, "whole number")):
            with self.subTest(typed), self.assertRaisesMessage(ValidationError, says):
                self.item("Kettle", 1, **typed)
        self.assertEqual(Category.objects.count(), n)  # a refused item leaves no category behind

    def test_moving_an_item_into_first_aid_and_out(self):
        pen = self.save(self.pen, category="first-aid")
        self.assertEqual((pen.first_aid, pen.requestable, pen.category), (True, False, None))
        pen = self.save(pen, category=str(self.cat().pk))
        self.assertEqual((pen.first_aid, pen.requestable, pen.category), (False, True, self.cat()))

    def test_the_list_is_of_categories_then_of_one(self):
        self.save(self.pen, category=str(self.cat("Writing and desk").pk))
        self.item("Gauze", 1, category="first-aid")
        cats, items = self.names(self.md)  # admins don't see empty ones
        self.assertEqual((cats, items), (["First aid", "Writing and desk", "Other"], []))
        self.assertIn("Kitchen", self.names(self.keeper)[0])
        Item.objects.update(category=self.cat())  # nothing left in Other
        self.assertEqual(self.names(self.keeper)[0][-1], "Other")  # always there for the storekeeper
        self.assertNotIn("Other", self.names(self.md)[0])
        self.save(self.pen, category=str(self.cat("Writing and desk").pk))
        self.assertEqual(self.names(self.md, f"{STOCK}?cat=first-aid")[1], ["Gauze"])
        self.assertEqual(self.names(self.md, f"{STOCK}{self.pen.pk}/")[1], ["Ballpoint pen"])  # an item opens its own
        self.assertEqual(self.names(self.md, f"{STOCK}?cat=nonsense")[1], [])

    def test_a_search_can_find_every_item_from_any_category(self):
        r = self.as_(self.md).get(f"{STOCK}{self.pen.pk}/")
        for i in Item.objects.filter(retired=False):
            self.assertContains(r, f'href="{STOCK}{i.pk}/"')

    def test_renaming(self):
        url = f"{STOCK}category/{self.cat().pk}/"
        c = self.as_(self.keeper)
        for name, says in (("", "Give the category"), ("cards", "already a category"), ("Other", "already a category")):
            with self.subTest(name):
                self.assertContains(c.post(url, {"name": name}, **HX), says)
        pk = self.cat().pk
        self.assertRedirects(c.post(url, {"name": "Pantry"}), f"{STOCK}?cat={pk}")
        c.post(url, {"name": "PANTRY"})  # only its letters' case
        self.assertEqual(Category.objects.get(pk=pk).name, "PANTRY")

    def test_deleting_moves_its_items_to_other(self):
        cat = self.cat()
        self.save(self.pen, category=str(cat.pk))
        self.assertContains(self.as_(self.keeper).get(f"{STOCK}category/{cat.pk}/"), "Its 1 item moves to Other.")
        self.assertRedirects(self.client.post(f"{STOCK}category/{cat.pk}/delete/"), STOCK)
        self.pen.refresh_from_db()
        self.assertEqual(self.pen.category_key, "other")
        self.assertEqual(self.pen.stock, 10)

    def test_only_the_storekeeper_changes_them(self):
        cat = self.cat()
        for who in (self.emp, self.md):
            for r in (self.as_(who).get(f"{STOCK}category/{cat.pk}/"), self.client.post(f"{STOCK}category/{cat.pk}/delete/")):
                self.assertEqual(r.status_code, 404)
            with self.assertRaises(Http404):
                stationery.rename_category(who, cat, "Mine")
            with self.assertRaises(Http404):
                stationery.delete_category(who, cat)
