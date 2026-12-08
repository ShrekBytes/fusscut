"""Stationery: the rules in core/stationery.py, then who sees what through the real URLs."""
from datetime import date, datetime, timedelta, timezone as tz
from io import BytesIO
from unittest import mock

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.http import Http404
from django.test import TestCase
from django.utils import timezone
from PIL import Image

from core import rules, scope, stationery, workspace
from core.models import Activity, Item, ItemDone, ItemPicture, ItemRequest, StockChange, User, Workspace
from core.stationery import Period
from core.tests.office import set_up_office

HX = {"HTTP_HX_REQUEST": "true"}


def png(size=(600, 300)):
    out = BytesIO()
    Image.new("RGBA", size, (80, 90, 120, 120)).save(out, "PNG")
    return SimpleUploadedFile("pen.png", out.getvalue(), "image/png")


class Base(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        mk = lambda n, name, **k: User.objects.create_user(email=f"{n}@x.example", password="pw123456", name=name, **k)
        cls.boss = mk("it", "Walid Hasan", role=User.SUPER)
        cls.md = mk("md", "Kamal Uddin", role=User.ADMIN, logs_work=False)
        cls.gm = mk("gm", "Rina Akter", role=User.ADMIN, logs_work=False)
        cls.keeper = mk("keeper", "Tanvir Ahmed")
        cls.emp = mk("emp", "Farhan Ali")
        cls.other = mk("nadia", "Nadia Rahman")
        Workspace.objects.filter(pk=1).update(storekeeper=cls.keeper, stationery_approver=cls.md)
        cls.pen = cls.item("Ballpoint pen", 10, low_at=5)
        cls.calc = cls.item("Calculator", 2, requestable="")

    @classmethod
    def item(cls, name, stock, requestable="1", **kw):
        return stationery.save_item(cls.keeper, None, {"name": name, "stock": stock, "requestable": requestable, **kw})

    def ask(self, n=2, who=None, item=None, **kw):
        return stationery.ask(who or self.emp, (item or self.pen).pk, n, **kw)

    def given(self, n=2, who=None, item=None):
        r = self.ask(n, who, item)
        stationery.approve(self.md, r)
        stationery.hand_over(self.keeper, r)
        return r

    def stock(self, item=None):
        item = item or self.pen
        item.refresh_from_db()
        return item.stock

    def as_(self, who):
        self.client.force_login(who)
        return self.client

    def tearDown(self):
        for i in Item.objects.all():  # whatever a test did, the number is the sum of its register
            self.assertEqual(i.stock, sum(c.delta for c in i.changes.all()), i.name)


class Deleting(Base):
    def test_a_retired_item_goes_with_all_its_records_and_nothing_else(self):
        self.given()
        stationery.change_stock(self.keeper, self.pen, "use", 4)  # low, with history of every kind
        stationery.reject(self.md, self.ask())
        stationery.approve(self.md, self.ask(1))
        stationery.cancel(self.emp, ItemRequest.objects.get(status=ItemRequest.APPROVED))
        kept = StockChange.objects.filter(item=self.calc).count()
        stationery.set_retired(self.keeper, self.pen, True)
        pk = self.pen.pk
        r = self.as_(self.keeper).post(f"/stationery/stock/{pk}/delete/")
        self.assertRedirects(r, "/stationery/stock/?show=retired")
        self.assertEqual(list(Item.objects.all()), [self.calc])
        self.assertFalse(ItemRequest.objects.exists())
        self.assertEqual(StockChange.objects.count(), kept)
        self.assertFalse(Activity.objects.filter(kind=Activity.STATIONERY).exists())

    def test_only_the_storekeeper_and_only_once_retired(self):
        with self.assertRaises(ValidationError):
            stationery.delete_item(self.keeper, self.pen)
        stationery.set_retired(self.keeper, self.pen, True)
        for who in (self.boss, self.md, self.emp):
            with self.assertRaises(Http404):
                stationery.delete_item(who, self.pen)
        self.assertTrue(Item.objects.filter(pk=self.pen.pk).exists())


class Requests(Base):
    def test_approving_lowers_stock_and_only_handing_over_makes_it_taken(self):
        r = self.ask(3)
        self.assertEqual(self.stock(), 10)
        stationery.approve(self.md, r)
        self.assertEqual(self.stock(), 7)
        year = timezone.localtime().year
        self.assertEqual(stationery.taken(self.emp, Period(year)), [])
        stationery.hand_over(self.keeper, r)
        self.assertEqual(self.stock(), 7)
        self.assertEqual(stationery.taken(self.emp, Period(year)), [(self.pen, 3)])

    def test_more_than_is_in_stock_can_be_asked_for_but_not_approved(self):
        r = self.ask(11)
        with self.assertRaisesMessage(ValidationError, "Only 10 in stock"):
            stationery.approve(self.md, r)
        r.refresh_from_db()
        self.assertEqual((r.status, r.decided_by), ("waiting", None))
        self.assertEqual(self.stock(), 10)

    def test_two_requests_never_take_stock_below_zero(self):
        a, b = self.ask(6), self.ask(6, self.other)
        stationery.approve(self.md, a)
        with self.assertRaises(ValidationError):
            stationery.approve(self.md, b)
        self.assertEqual(self.stock(), 4)

    def test_a_request_is_settled_once_even_from_a_stale_page(self):
        r = self.ask(2)
        stale = ItemRequest.objects.get(pk=r.pk)
        stationery.approve(self.md, r)
        for late in (stationery.approve, stationery.reject):
            with self.assertRaisesMessage(ValidationError, "already approved by you"):
                late(self.md, stale)
        self.assertEqual(self.stock(), 8)

    def test_cancelling_puts_exactly_its_quantity_back_once(self):
        for who in (self.emp, self.keeper):
            r = self.ask(4)
            stationery.approve(self.md, r)
            stationery.cancel(who, r)
            self.assertEqual(self.stock(), 10)
            with self.assertRaises(ValidationError):
                stationery.cancel(who, r)
            self.assertEqual(self.stock(), 10)

    def test_after_handover_it_is_final(self):
        r = self.given()
        for fn in (stationery.cancel, stationery.hand_over):
            with self.assertRaisesMessage(ValidationError, "already handed over"):
                fn(self.keeper, r)

    def test_withdrawn_and_rejected_change_no_stock(self):
        stationery.withdraw(self.emp, self.ask())
        stationery.reject(self.md, self.ask(), "Too many")
        self.assertEqual(self.stock(), 10)
        self.assertFalse(StockChange.objects.filter(request__isnull=False).exists())

    def test_only_the_right_person_takes_each_step(self):
        r = self.ask()
        for fn, people in ((stationery.approve, (self.boss, self.gm, self.keeper, self.emp)),
                           (stationery.reject, (self.boss, self.gm, self.keeper, self.emp)),
                           (stationery.withdraw, (self.md, self.keeper, self.other))):
            for p in people:
                with self.subTest(fn.__name__, who=p.name), self.assertRaises(Http404):
                    fn(p, r)
        stationery.approve(self.md, r)
        for fn, people in ((stationery.hand_over, (self.md, self.boss, self.emp)),
                           (stationery.cancel, (self.md, self.boss, self.other))):
            for p in people:
                with self.subTest(fn.__name__, who=p.name), self.assertRaises(Http404):
                    fn(p, r)

    def test_the_approver_may_decide_on_their_own(self):
        r = self.ask(who=self.md)
        stationery.approve(self.md, r)
        self.assertEqual(r.status, "approved")

    def test_quantities_are_whole_and_positive(self):
        for bad in ("", "0", "-1", "1.5", "two", "100000", "²"):
            with self.subTest(bad), self.assertRaises(ValidationError):
                self.ask(bad)

    def test_only_requestable_live_items(self):
        with self.assertRaises(Http404):
            self.ask(item=self.calc)
        stationery.set_retired(self.keeper, self.pen, True)
        with self.assertRaises(Http404):
            self.ask()


class Roles(Base):
    def test_requests_are_off_while_either_role_is_empty(self):
        for who in (self.keeper, self.md):
            User.objects.filter(pk=who.pk).update(is_active=False)
            self.assertFalse(stationery.is_open())
            with self.assertRaisesMessage(ValidationError, "Requests open once"):
                self.ask()
            self.assertContains(self.as_(self.emp).get("/stationery/mine/"), "Requests open once")
            User.objects.filter(pk=who.pk).update(is_active=True)
        User.objects.filter(pk=self.md.pk).update(role=User.EMPLOYEE)
        self.assertIsNone(scope.stationery_approver())

    def test_open_work_moves_to_whoever_holds_the_role_now(self):
        waiting, owed = self.ask(1), self.ask(2)
        stationery.approve(self.md, owed)
        workspace.set_stationery_roles(self.boss, str(self.other.pk), str(self.gm.pk))
        self.assertEqual(list(stationery.waiting_on_approver(self.gm)), [waiting])
        self.assertEqual(list(stationery.to_hand_over(self.other)), [owed])
        for url, who in (("/stationery/requests/", self.md), ("/stationery/hand-over/", self.keeper),
                         ("/stationery/stock/", self.keeper)):
            self.assertEqual(self.as_(who).get(url).status_code, 404)

    def test_workspace_refuses_the_same_person_and_the_wrong_people(self):
        c = self.as_(self.boss)
        for keeper, approver, says in ((self.md, self.md, "must be two people"), (self.emp, self.other, "active admin")):
            r = c.post("/workspace/stationery/", {"storekeeper": keeper.pk, "approver": approver.pk})
            self.assertContains(r, says, status_code=400)
        self.assertEqual(scope.storekeeper(), self.keeper)
        c.post("/workspace/stationery/", {"storekeeper": self.emp.pk, "approver": self.gm.pk})
        self.assertEqual((scope.storekeeper(), scope.stationery_approver()), (self.emp, self.gm))
        c.post("/workspace/stationery/", {"storekeeper": "", "approver": self.gm.pk})
        self.assertIsNone(scope.storekeeper())

    def test_only_the_super_admin_sets_them(self):
        for who in (self.md, self.keeper, self.emp):
            r = self.as_(who).post("/workspace/stationery/", {"storekeeper": self.emp.pk, "approver": self.gm.pk})
            self.assertEqual(r.status_code, 404)


class Stock(Base):
    def change(self, how, n, why="", was=None):
        stationery.change_stock(self.keeper, self.pen, how, n, why, was)
        return self.stock()

    def test_add_use_and_correct(self):
        self.assertEqual(self.change("add", "20", "Bought"), 30)
        self.assertEqual(self.change("use", "1"), 29)
        self.assertEqual(self.change("correct", "25", "Four were dry"), 25)
        self.assertEqual([(c.kind, c.delta, c.after) for c in self.pen.changes.all()][:3],
                         [("correct", -4, 25), ("use", -1, 29), ("add", 20, 30)])

    def test_refusals(self):
        for how, n, why, says in (("use", "11", "", "Only 10 in stock"), ("correct", "8", "", "Say why"),
                                  ("correct", "10", "Checked", "already 10"), ("add", "0", "", "whole number")):
            with self.subTest(how, n=n), self.assertRaisesMessage(ValidationError, says):
                self.change(how, n, why)
        self.assertEqual(self.stock(), 10)

    def test_a_count_made_before_the_stock_moved_is_refused(self):
        stationery.approve(self.md, self.ask(1))
        with self.assertRaisesMessage(ValidationError, "changed to 9 meanwhile"):
            self.change("correct", "8", "Counted", was="10")
        self.assertEqual(self.stock(), 9)

    def test_only_the_storekeeper_changes_anything(self):
        for who in (self.boss, self.md, self.emp):
            c = self.as_(who)
            for url in (f"/stationery/stock/{self.pen.pk}/add/", f"/stationery/stock/{self.pen.pk}/edit/",
                        "/stationery/stock/new/", f"/stationery/stock/{self.pen.pk}/retire/"):
                with self.subTest(url, who=who.name):
                    self.assertEqual(c.post(url, {"n": 5, "name": "X", "stock": 1}).status_code, 404)
        self.assertEqual((self.stock(), Item.objects.count(), self.pen.retired), (10, 2, False))

    def test_open_requests_hold_an_item(self):
        r = self.ask()
        with self.assertRaisesMessage(ValidationError, "open requests"):
            stationery.set_retired(self.keeper, self.pen, True)
        with self.assertRaisesMessage(ValidationError, "open requests"):
            stationery.save_item(self.keeper, self.pen, {"name": "Ballpoint pen"})
        stationery.withdraw(self.emp, r)
        stationery.set_retired(self.keeper, self.pen, True)
        self.assertTrue(self.pen.retired)
        stationery.set_retired(self.keeper, self.pen, False)
        self.assertFalse(self.pen.retired)

    def test_names_are_not_repeated(self):
        with self.assertRaisesMessage(ValidationError, "already in the list"):
            self.item("ballpoint PEN", 1)

    def test_editing_never_changes_stock(self):
        self.as_(self.keeper).post(f"/stationery/stock/{self.pen.pk}/edit/", {"name": "Gel pen", "stock": 99, "requestable": 1})
        self.assertEqual((self.stock(), self.pen.name), (10, "Gel pen"))

    def test_units(self):
        self.assertEqual([stationery.amount(n, u) for n, u in ((1, "ream"), (2, "ream"), (2, "box"), (2, "pcs"), (2, ""), (2, "প্যাকেট"))],
                         ["1 ream", "2 reams", "2 boxes", "2 pcs", "2", "2 প্যাকেট"])


class Due(Base):
    def setUp(self):
        self.today = rules.today()

    def ext(self, days=10, kind="refill", every="12", name="Fire extinguisher"):
        return self.item(name, 4, requestable="", due_kind=kind, due=self.today + timedelta(days=days), due_every=every)

    def due(self):
        return [i.name for i in stationery.due_items(self.keeper)]

    def test_due_is_thirty_days_before_or_late_the_earliest_first(self):
        for name, days in (("Later", 31), ("Soon", 30), ("Late", -3)):
            self.ext(days, name=name)
        self.assertEqual(self.due(), ["Late", "Soon"])
        stationery.set_retired(self.keeper, Item.objects.get(name="Late"), True)
        self.assertEqual(self.due(), ["Soon"])

    def test_the_pages_say_when(self):
        c = self.as_(self.keeper)
        for kind, days, says in (("refill", -3, "Refill overdue since"), ("refill", 0, "Refill due today"),
                                 ("check", 9, "Check due"), ("expires", -1, "Expired"), ("expires", 0, "Expires today"),
                                 ("expires", 400, "Expires")):
            e = self.ext(days, kind, name=f"{kind} {days}")
            with self.subTest(e.name):
                self.assertContains(c.get(f"/stationery/stock/{e.pk}/?show=due"), says)
        self.assertContains(c.get("/stationery/stock/?show=due"), '<span class="sr"> overdue</span>', count=2)

    def test_what_is_typed(self):
        for typed, says in (({"due_kind": "refill"}, "Give the date"), ({"due": "2027-03-14"}, "Pick what is due"),
                            ({"due_every": "12"}, "Pick what is due"), ({"due_kind": "x", "due": "2027-03-14"}, "Pick what is due"),
                            ({"due_kind": "check", "due": "soon"}, "Use a date"),
                            ({"due_kind": "check", "due": "2027-03-14", "due_every": "0"}, "whole number"),
                            ({"due_kind": "check", "due": "2027-03-14", "due_every": "121"}, "within 120")):
            with self.subTest(typed), self.assertRaisesMessage(ValidationError, says):
                self.item("Extinguisher", 1, **typed)
        self.assertEqual((self.pen.due_kind, self.pen.due, self.pen.due_every), ("", None, None))

    def test_the_next_one_counts_from_the_day_it_was_done(self):
        e = self.ext(-40, every="1")
        with mock.patch("core.rules.today", return_value=date(2027, 1, 31)):
            self.assertEqual(stationery.next_due(e), date(2027, 2, 28))
        e.due_every = 11
        with mock.patch("core.rules.today", return_value=date(2027, 1, 31)):
            self.assertEqual(stationery.next_due(e), date(2027, 12, 31))

    def test_done_is_recorded_and_moves_the_date(self):
        e = self.ext()
        c, url, was = self.as_(self.keeper), f"/stationery/stock/{e.pk}/done/", e.due
        after = stationery.next_due(e)
        self.assertContains(c.get(url, **HX), f'value="{after.isoformat()}"')
        c.post(url, {"was": was.isoformat(), "next": after.isoformat()})
        e.refresh_from_db()
        self.assertEqual((e.due, e.due_every, e.stock), (after, 12, 4))
        self.assertEqual([(d.kind, d.due, d.by) for d in e.done.all()], [("refill", was, self.keeper)])
        self.assertContains(c.get(f"/stationery/stock/{e.pk}/"), "Refilled")
        r = c.post(url, {"was": was.isoformat(), "next": after.isoformat()})  # sent twice
        self.assertContains(r, "changed meanwhile", status_code=400)
        self.assertEqual(e.done.count(), 1)

    def test_with_no_next_date_nothing_is_due(self):
        e = self.ext(kind="expires", every="")
        with self.assertRaisesMessage(ValidationError, "after today"):
            stationery.mark_done(self.keeper, e, self.today.isoformat(), e.due)
        stationery.mark_done(self.keeper, e, "", e.due)
        self.assertEqual((e.due_kind, e.due, e.due_every, self.due()), ("", None, None, []))
        self.assertEqual(self.as_(self.keeper).get(f"/stationery/stock/{e.pk}/done/").status_code, 404)

    def test_it_waits_on_the_storekeeper_alone(self):
        e = self.ext()
        self.assertEqual([stationery.waiting_count(p) for p in (self.keeper, self.md, self.emp)], [1, 0, 0])
        self.assertRedirects(self.as_(self.keeper).get("/stationery/"), "/stationery/stock/?show=due")
        url = f"/stationery/stock/{e.pk}/"
        self.assertContains(self.as_(self.md).get(url), "Refill due")
        self.assertNotContains(self.as_(self.md).get(url), f"{url}done/")
        for who in (self.boss, self.md, self.emp):
            with self.subTest(who.name):
                self.assertEqual(self.as_(who).post(f"{url}done/", {"was": e.due.isoformat()}).status_code, 404)
        self.assertEqual(ItemDone.objects.count(), 0)

    def test_deleting_an_item_takes_its_record(self):
        e = self.ext()
        stationery.mark_done(self.keeper, e, "", e.due)
        stationery.set_retired(self.keeper, e, True)
        stationery.delete_item(self.keeper, e)
        self.assertEqual(ItemDone.objects.count(), 0)


class Pictures(Base):
    def setUp(self):
        c = self.as_(self.keeper)
        for i in (self.pen, self.calc):
            c.post(f"/stationery/stock/{i.pk}/edit/", {"name": i.name, "requestable": "1" if i.requestable else "", "picture": png()})
            i.refresh_from_db()

    def test_it_is_reencoded_small_in_its_own_shape(self):
        with Image.open(BytesIO(ItemPicture.objects.get(pk=self.pen.pk).data)) as im:
            self.assertEqual((im.format, im.size), ("WEBP", (256, 128)))

    def test_employees_get_only_what_they_may_ask_for_or_once_asked_for(self):
        at = lambda who, i: self.as_(who).get(f"/stationery/items/{i.pk}/picture/").status_code
        self.assertEqual([at(self.emp, self.pen), at(self.emp, self.calc)], [200, 404])
        self.assertEqual([at(p, self.calc) for p in (self.keeper, self.md)], [200, 200])
        self.given()
        stationery.set_retired(self.keeper, self.pen, True)
        self.assertEqual([at(self.emp, self.pen), at(self.other, self.pen)], [200, 404])
        self.client.logout()
        self.assertEqual(self.client.get(f"/stationery/items/{self.pen.pk}/picture/").status_code, 302)

    def test_something_else_is_refused_and_removing_works(self):
        url, c = f"/stationery/stock/{self.pen.pk}/edit/", self.as_(self.keeper)
        r = c.post(url, {"name": "Ballpoint pen", "requestable": 1, "picture": SimpleUploadedFile("a.png", b"<svg/>")})
        self.assertContains(r, "JPG, PNG or WebP", status_code=400)
        c.post(url, {"name": "Ballpoint pen", "requestable": 1, "no_picture": 1})
        self.pen.refresh_from_db()
        self.assertEqual((self.pen.picture_v, ItemPicture.objects.filter(pk=self.pen.pk).exists()), ("", False))


class Privacy(Base):
    def test_employees_have_no_stock_people_or_queues(self):
        r = self.ask()
        c = self.as_(self.other)
        for url in ("stock/", f"stock/{self.pen.pk}/", "usage/", f"usage/{self.emp.pk}/", "requests/", "hand-over/",
                    f"requests/{r.pk}/reject/", f"items/{self.calc.pk}/request/"):
            with self.subTest(url):
                self.assertEqual(c.get(f"/stationery/{url}").status_code, 404)
        for step in ("approve", "reject", "withdraw", "cancel", "handed"):
            with self.subTest(step):
                self.assertEqual(c.post(f"/stationery/requests/{r.pk}/{step}/").status_code, 404)
        self.assertEqual(c.post(f"/stationery/items/{self.calc.pk}/request/", {"quantity": 1}).status_code, 404)

    def test_my_items_shows_no_stock_nor_what_is_only_counted_nor_others(self):
        Item.objects.filter(pk=self.pen.pk).update(stock=7310)
        StockChange.objects.create(item=self.pen, by=self.keeper, kind="add", delta=7300, after=7310)
        self.given(who=self.other)
        self.ask(note="For the site visit")
        c = self.as_(self.emp)
        for url in ("/stationery/mine/", f"/stationery/items/{self.pen.pk}/request/"):
            html = c.get(url).content.decode()
            self.assertIn("Ballpoint pen", html)
            for hidden in ("7310", "7308", "Calculator", "Nadia", "In stock", "/stationery/stock/"):
                with self.subTest(url, hidden=hidden):
                    self.assertNotIn(hidden, html)

    def test_the_storekeeper_sees_requests_only_once_approved_and_never_a_reason(self):
        waiting, no = self.ask(note="secret note"), self.ask(who=self.other)
        stationery.reject(self.md, no, "secret reason")
        c = self.as_(self.keeper)
        for url in ("/stationery/hand-over/", "/stationery/usage/", f"/stationery/usage/{self.emp.pk}/",
                    f"/stationery/usage/{self.other.pk}/", f"/stationery/stock/{self.pen.pk}/", "/feed/?tab=all"):
            html = c.get(url).content.decode()
            self.assertNotIn("secret", html, url)
            self.assertNotIn("asked for", html, url)
            self.assertNotIn("rejected", html, url)
        for r in (waiting, no):
            self.assertEqual(c.post(f"/stationery/requests/{r.pk}/cancel/").status_code, 404)
        stationery.approve(self.md, waiting)
        self.assertContains(c.get("/stationery/hand-over/"), "secret note")

    def test_the_storekeeper_gains_nothing_outside_stationery(self):
        c = self.as_(self.keeper)
        for url in ("/overview/", "/team-log/", "/tasks/", "/leave/team/", "/workspace/", f"/profile/{self.emp.pk}/"):
            self.assertEqual(c.get(url).status_code, 404, url)

    def test_the_reason_is_read_by_the_person_and_not_put_in_activity(self):
        stationery.reject(self.md, self.ask(), "Please ask for two")
        self.assertContains(self.as_(self.emp).get("/stationery/mine/"), "Please ask for two")
        self.assertFalse(Activity.objects.filter(text__contains="Please ask").exists())

    def test_admins_read_stock_and_people(self):
        self.given()
        c = self.as_(self.gm)
        self.assertNotContains(c.get(f"/stationery/stock/{self.pen.pk}/"), "Add stock")
        self.assertContains(c.get("/stationery/usage/"), "Farhan Ali")
        self.assertContains(c.get(f"/stationery/usage/{self.emp.pk}/"), "Ballpoint pen")
        self.assertEqual(c.get("/stationery/requests/").status_code, 404)


class Updates(Base):
    def told(self, who):
        return [a.wording(who) for a in scope.updates(who).filter(kind=Activity.STATIONERY).order_by("pk")]

    def test_each_step_tells_the_right_people(self):
        r = self.ask(2)
        self.assertEqual(self.told(self.md), ["asked for 2 × Ballpoint pen"])
        self.assertEqual(self.told(self.keeper), [])
        stationery.approve(self.md, r)
        self.assertEqual(self.told(self.emp), ["approved your request for 2 × Ballpoint pen"])
        self.assertEqual(self.told(self.keeper), ["approved Farhan Ali's request for 2 × Ballpoint pen"])
        stationery.cancel(self.keeper, r)
        self.assertEqual(self.told(self.emp)[-1], "cancelled your request for 2 × Ballpoint pen")
        r = self.ask(1)
        stationery.approve(self.md, r)
        stationery.cancel(self.emp, r)
        self.assertEqual(self.told(self.keeper)[-1], "cancelled their own request for 1 × Ballpoint pen")
        n = len(self.told(self.emp))
        self.given(1)
        self.assertEqual(len(self.told(self.emp)), n + 1)  # approved, not handed over
        self.assertEqual(self.told(self.other) + self.told(self.gm), [])

    def test_low_is_told_once_as_it_happens(self):
        for n in (4, 1, 1):
            stationery.approve(self.md, self.ask(n))
        self.assertEqual([t for t in self.told(self.keeper) if "low" in t], ["approved a request that left Ballpoint pen low"])

    def test_a_former_storekeeper_no_longer_reads_what_they_were_told(self):
        stationery.approve(self.md, self.ask())
        workspace.set_stationery_roles(self.boss, str(self.other.pk), str(self.md.pk))
        self.assertFalse(any("Farhan" in t for t in self.told(self.keeper)))
        self.assertNotIn("Farhan", self.as_(self.keeper).get("/feed/?tab=all").content.decode())

    def test_an_update_leads_to_where_it_is_acted_on(self):
        def opens(who, kind):
            a = scope.updates(who).filter(text__startswith=kind).latest("pk")
            r = self.as_(who).get(f"/feed/{a.pk}/")
            self.assertEqual(self.client.get(r.url, follow=True).status_code, 200)
            return r.url
        r = self.ask(6)
        self.assertEqual(opens(self.md, "asked"), "/stationery/requests/")
        stationery.approve(self.md, r)
        self.assertEqual(opens(self.emp, "approved"), "/stationery/mine/")
        self.assertEqual(opens(self.keeper, "approved {whose}"), "/stationery/hand-over/")
        self.assertEqual(opens(self.keeper, "approved a"), f"/stationery/stock/{self.pen.pk}/")


class Pages(Base):
    def test_the_link_opens_where_something_waits_on_you(self):
        goes = lambda who: self.as_(who).get("/stationery/").url
        self.assertEqual([goes(p) for p in (self.emp, self.md, self.keeper)], ["/stationery/mine/"] * 3)
        r = self.ask()
        self.assertEqual(goes(self.md), "/stationery/requests/")
        self.assertContains(self.client.get("/stationery/mine/"), 'aria-label="Stationery, 1 waiting on you"')
        stationery.approve(self.md, r)
        self.assertEqual(goes(self.keeper), "/stationery/hand-over/")

    def test_the_whole_way_through_the_pages(self):
        c = self.as_(self.emp)
        r = c.post(f"/stationery/items/{self.pen.pk}/request/", {"quantity": "x"}, **HX)
        self.assertContains(r, "whole number")  # the form again, for the dialog
        self.assertNotContains(r, "<html")
        r = c.post(f"/stationery/items/{self.pen.pk}/request/", {"quantity": 3}, **HX)
        self.assertEqual(r["HX-Redirect"], "/stationery/mine/")
        req = ItemRequest.objects.get()
        self.assertRedirects(self.as_(self.md).post(f"/stationery/requests/{req.pk}/approve/"), "/stationery/requests/")
        self.assertRedirects(self.as_(self.keeper).post(f"/stationery/requests/{req.pk}/handed/"), "/stationery/hand-over/")
        self.assertContains(self.as_(self.emp).get("/stationery/mine/"), "Handed over")

    def test_every_form_is_also_a_page_without_script(self):
        req, p = self.ask(), self.pen.pk
        for who, url in ((self.emp, f"items/{p}/request/"), (self.md, f"requests/{req.pk}/reject/"),
                         *((self.keeper, f"stock/{x}/") for x in ("new", f"{p}/edit", f"{p}/add", f"{p}/use", f"{p}/correct"))):
            with self.subTest(url):
                self.assertContains(self.as_(who).get(f"/stationery/{url}"), "Back to Stationery")

    def test_correcting_says_to_leave_out_what_is_promised(self):
        stationery.approve(self.md, self.ask(3))
        self.assertContains(self.as_(self.keeper).get(f"/stationery/stock/{self.pen.pk}/correct/"), "Leave out 3 approved")

    def test_someone_who_does_not_log_work_starts_here(self):
        User.objects.filter(pk=self.emp.pk).update(logs_work=False)
        self.assertRedirects(self.as_(self.emp).get("/", follow=True), "/stationery/mine/")

    def test_earlier_years(self):
        r = self.given(4)
        last = timezone.now().replace(year=timezone.now().year - 1, month=6, day=1)
        ItemRequest.objects.filter(pk=r.pk).update(created=last, decided=last, closed=last)
        c = self.as_(self.emp)
        self.assertContains(c.get("/stationery/mine/"), f"Nothing taken in {last.year + 1}.")
        self.assertContains(c.get(f"/stationery/mine/?year={last.year}"), "<b>4</b>")
        self.assertContains(self.as_(self.gm).get(f"/stationery/usage/{self.emp.pk}/?year={last.year}"), "<b>4</b>")


class Usage(Base):
    """On 7 December 2026 in Dhaka (UTC+6)."""
    def setUp(self):
        p = mock.patch("core.rules.today", return_value=date(2026, 12, 7))
        p.start()
        self.addCleanup(p.stop)

    def took(self, n, when, who=None, item=None):
        r = self.given(n, who, item)
        ItemRequest.objects.filter(pk=r.pk).update(closed=when)

    def used(self, how, n, when, item=None, **kw):
        item = item or self.pen
        stationery.change_stock(self.keeper, Item.objects.get(pk=item.pk), how, n, **kw)
        StockChange.objects.filter(pk=item.changes.latest("pk").pk).update(created=when)

    def at(self, month, day, hour=6, year=2026):
        return datetime(year, month, day, hour, tzinfo=tz.utc)

    def get(self, url, who=None):
        return self.as_(who or self.gm).get(f"/stationery/usage/{url}")

    def test_rows_add_up_to_the_total_and_only_usage_counts(self):
        self.took(2, self.at(12, 2))
        self.took(1, self.at(12, 3), self.other)
        self.used("use", 1, self.at(12, 4))
        self.used("use", 1, self.at(12, 4), self.calc)
        self.used("add", 9, self.at(12, 4))
        self.used("correct", 3, self.at(12, 5), why="Miscounted")
        stationery.approve(self.md, self.ask(1))  # still on the shelf
        u = self.get("").context["u"]
        self.assertEqual(u["total"], [(self.pen, 4), (self.calc, 1)])
        self.assertEqual(u["people"], [(self.emp, [2, 0]), (self.other, [1, 0])])
        self.assertEqual(u["office"], [1, 1])

    def test_a_month_is_the_offices_own_and_is_when_it_was_handed_over(self):
        self.took(2, self.at(11, 30, 17))  # 23:00 on the 30th
        self.took(3, self.at(11, 30, 19))  # 01:00 on the 1st
        self.assertEqual(self.get("?month=2026-11").context["u"]["total"], [(self.pen, 2)])
        self.assertEqual(self.get("").context["u"]["total"], [(self.pen, 3)])
        self.assertEqual(self.get("?year=2026").context["u"]["total"], [(self.pen, 5)])

    def test_a_month_lists_who_took_something_and_a_year_everyone(self):
        self.took(2, self.at(12, 2))
        self.assertNotContains(self.get(""), "Nadia Rahman")
        self.assertContains(self.get("?year=2026"), "Nadia Rahman")

    def test_the_graph_compares_with_the_period_before(self):
        self.took(4, self.at(12, 20, year=2025))
        self.took(2, self.at(1, 5))
        self.used("use", 1, self.at(1, 6), self.calc)
        r = self.get("?month=2026-01")
        self.assertContains(r, "Compared with December 2025")
        self.assertNotContains(r, "so far")
        self.assertEqual([(c["item"], c["before"], c["now"]) for c in r.context["u"]["graph"]["cols"]],
                         [(self.pen, 4, 2), (self.calc, 0, 1)])
        self.assertContains(self.get("?year=2026"), "2026 so far")
        self.assertNotContains(self.get("?month=2025-12"), "Compared with")  # nothing before it
        r = self.get("?month=2026-02")  # nothing used, something before
        self.assertContains(r, "Nothing used in February 2026.")
        self.assertContains(r, "Compared with January")

    def test_the_axis_ends_on_a_round_number_above_everything(self):
        for top, end in ((1, 1), (5, 5), (6, 6), (7, 8), (11, 15), (99, 100), (101, 150), (499_995, 500_000)):
            with self.subTest(top):
                ticks = stationery._graph([(self.pen, 0, top)])["ticks"]
                self.assertEqual(ticks[-1], (end, "100.00"))
                self.assertLessEqual(len(ticks), 6)

    def test_only_months_from_the_first_to_now(self):
        self.took(1, self.at(11, 3))
        for asked in ("month=2026-10", "month=2027-01", "month=2026-13", "month=x", "year=1", "year=x", "year=99999999999",
                      "month=0000-00"):
            with self.subTest(asked):
                p = self.get(f"?{asked}").context["period"]
                self.assertEqual(p, Period(2026, 0 if "year" in asked else 12))
        c = self.get("?month=2026-11").context
        self.assertEqual((c["prev"], c["next"]), (None, Period(2026, 12)))

    def test_a_person_keeps_the_period_and_leads_back_to_it(self):
        self.took(3, self.at(11, 3))
        self.assertContains(self.get("?month=2026-11"), f"/stationery/usage/{self.emp.pk}/?month=2026-11")
        r = self.get(f"{self.emp.pk}/?month=2026-11")
        self.assertContains(r, "Ballpoint pen")
        self.assertContains(r, 'href="/stationery/usage/?month=2026-11"')
        self.assertContains(self.get(f"{self.emp.pk}/"), "Nothing taken in December 2026.")
        self.assertEqual(self.get(f"{self.other.pk}/?month=2026-11").context["period"], Period(2026, 11))

    def test_the_storekeeper_reads_it_and_other_employees_do_not(self):
        self.assertContains(self.get("", self.keeper), "Nothing used in December 2026.")
        self.assertEqual(self.get("", self.emp).status_code, 404)
