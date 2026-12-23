"""Desktop notifications: what /feed/new/ tells a page to announce. The same people and words as Updates."""
from unittest import mock

from django.db.models import QuerySet
from django.test import TestCase

from core.models import Activity, User
from core.tests.office import set_up_office

PW = "pw123456"


class FeedNew(TestCase):
    @classmethod
    def setUpTestData(cls):
        set_up_office()
        cls.boss = User.objects.create_user(email="it@x.example", password=PW, name="Walid Hasan", role=User.SUPER)
        cls.emp = User.objects.create_user(email="emp@x.example", password=PW, name="Farhan Ali")
        cls.other = User.objects.create_user(email="nadia@x.example", password=PW, name="Nadia Rahman")

    def setUp(self):
        self.client.force_login(self.emp)

    def did(self, actor, subject, text="commented on {whose} day", kind=Activity.COMMENT, notify=()):
        a = Activity.objects.create(actor=actor, subject=subject, kind=kind, text=text)
        a.notify.set(notify)
        return a

    def new(self, after=0):
        return self.client.get("/feed/new/", {} if after is None else {"after": after}).json()

    def test_says_it_as_updates_does_oldest_first(self):
        a, b = self.did(self.boss, self.emp), self.did(self.boss, self.emp, "unlocked {whose} day")
        d = self.new()
        self.assertEqual((d["uid"], d["latest"], d["count"]), (self.emp.pk, b.pk, 2))
        self.assertEqual([i["text"] for i in d["items"]],
                         ["Walid Hasan commented on your day", "Walid Hasan unlocked your day"])
        self.assertEqual(self.new(a.pk)["count"], 1)
        self.assertEqual(self.new(b.pk)["count"], 0)

    def test_just_switched_on_gets_only_where_to_start(self):
        a = self.did(self.boss, self.emp)
        for after in (None, "", "x", "-1", "²", "9" * 40):
            with self.subTest(after=after):
                d = self.new(after)
                self.assertEqual((d["latest"], d["count"], d["items"]), (a.pk, 0, []))

    def test_nothing_about_other_people_or_your_own_actions(self):
        self.did(self.boss, self.other)
        self.did(self.emp, self.emp)
        self.did(self.boss, self.other, "rejected {whose} leave", Activity.LEAVE, [self.other])
        self.assertEqual(self.new(), {"uid": self.emp.pk, "latest": 0, "count": 0, "items": []})

    def test_read_ones_are_left_out_and_asking_reads_nothing(self):
        a, b = self.did(self.boss, self.emp), self.did(self.boss, self.emp)
        a.read_by.add(self.emp)
        for _ in range(2):
            self.assertEqual([i["id"] for i in self.new()["items"]], [b.pk])

    def test_many_are_counted_but_not_all_sent(self):
        for _ in range(5):
            self.did(self.boss, self.emp)
        d = self.new()
        self.assertEqual((d["count"], len(d["items"])), (5, 3))

    def test_one_made_while_answering_waits_for_the_next_time(self):
        first, second = self.did(self.boss, self.emp), self.did(self.boss, self.emp)
        real = QuerySet.first  # the latest is read just before the second is saved
        with mock.patch.object(QuerySet, "first", lambda q: first.pk if q.model is Activity else real(q)):
            d = self.new()
        self.assertEqual((d["latest"], [i["id"] for i in d["items"]]), (first.pk, [first.pk]))
        self.assertEqual([i["id"] for i in self.new(d["latest"])["items"]], [second.pk])

    def test_first_aid_that_left_an_item_low_names_nobody(self):
        a = self.did(self.boss, self.emp, "First aid was used and left Bandages low", Activity.STATIONERY, [self.emp])
        Activity.objects.filter(pk=a.pk).update(nameless=True)
        self.assertEqual(self.new()["items"][0]["text"], "First aid was used and left Bandages low")
        html = self.client.get("/feed/").content.decode()
        self.assertIn("First aid was used", html)
        self.assertNotIn("Walid Hasan", html)

    def test_signed_out_goes_to_sign_in_and_pages_do_not_ask(self):
        self.assertContains(self.client.get("/profile/"), f'data-uid="{self.emp.pk}"')
        self.client.logout()
        self.assertEqual(self.client.get("/feed/new/").status_code, 302)
        self.assertNotContains(self.client.get("/sign-in/", follow=True), "data-uid")

    def test_the_switch_is_only_on_your_own_profile(self):
        self.assertContains(self.client.get("/profile/"), 'id="desk"')
        self.client.force_login(self.boss)
        self.assertNotContains(self.client.get(f"/profile/{self.emp.pk}/"), 'id="desk"')
