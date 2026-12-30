"""Sample data shaped like the prototype, dated around the real today. Dev only: wipes everything.

The sample office keeps a Friday and Saturday weekend, weeks from Sunday and Dhaka time, so the sample
also shows that none of this is the default."""
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from core import incidents, rules, stationery
from core.models import (Activity, Allowance, Attendance, Category, DayNote, Entry, EntryComment, ExtraDay, Holiday, Incident, Item, ItemDone, ItemRequest, LeaveDay,
                         LeaveRequest, StockChange, Task, TaskComment, User, Workspace)

PASSWORD = "fusscut"
SAMPLE_OFFICE = {"office_name": "Sample Office", "time_zone": "Asia/Dhaka", "weekend": "4,5", "week_start": 6}


def hm(s):
    h, m = map(int, s.split(":"))
    return h * 60 + m


class Command(BaseCommand):
    help = "Reset the database to sample data (development only)."

    def handle(self, *args, **opts):
        for M in (Activity, Incident, ItemDone, StockChange, ItemRequest, Item, Category, LeaveRequest, Allowance, TaskComment, EntryComment, DayNote, Attendance, Entry, Task, ExtraDay, Holiday,
                  Workspace, User):
            M.objects.all().delete()
        Workspace.objects.create(pk=1, **SAMPLE_OFFICE)
        today = rules.today()
        holidays = {}
        y0 = today.year
        for d, n in [(f"{y0}-02-21", "Language Martyrs' Day"), (f"{y0}-03-26", "Independence Day"),
                     (f"{y0}-04-14", "Pohela Boishakh"), (f"{y0}-05-01", "May Day"),
                     (f"{y0}-08-15", "National Mourning Day"), (f"{y0}-10-20", "Durga Puja"),
                     (f"{y0}-12-16", "Victory Day"), (f"{y0}-12-25", "Christmas Day"),
                     (f"{y0 + 1}-02-21", "Language Martyrs' Day")]:
            Holiday.objects.create(day=d, name=n)

        def back(n):  # n working days before today
            d = today
            while n:
                d -= timedelta(days=1)
                if not rules.is_weekend(d):
                    n -= 1
            return d

        def at(d, m):
            return timezone.make_aware(datetime.combine(d, time(m // 60, m % 60)), rules.office().tz)

        mk = lambda **k: User.objects.create_user(password=PASSWORD, **k)
        walid = mk(email="walid@company.example", name="Walid Hasan", designation="IT", role=User.SUPER,
                   colour="p4")
        kamal = mk(email="kamal@company.example", name="Kamal Hossain", designation="Managing director",
                   role=User.ADMIN, logs_work=False, colour="own")
        nadia = mk(email="nadia@company.example", name="Nadia Rahman", designation="Operations manager", colour="p1")
        tanvir = mk(email="tanvir@company.example", name="Tanvir Ahmed", designation="Accounts and billing", colour="p2")
        farhan = mk(email="farhan@company.example", name="Farhan Islam", designation="Sales and support", colour="p3")

        hues = iter(["teal", "plum", "ochre", "violet", "clay", "sage", "steel"] * 3)
        T = {}
        for code, title, who, st, p, due in [
            ("T-23", "Collect trade licence renewal documents", tanvir, "todo", 0, 8),
            ("T-22", "Quote for Rahim Textiles bulk order", farhan, "doing", 40, 1),
            ("T-21", "Prepare November VAT return", tanvir, "doing", 60, 15),
            ("T-19", "Follow up Apex Traders overdue invoices", tanvir, "doing", 40, 4),
            ("T-18", "Onboard new delivery partner", nadia, "blocked", 30, -1),
            ("T-17", "Update product price list for 2027", nadia, "doing", 75, 6),
            ("T-15", "Clean up customer contacts in ERPNext", farhan, "doing", 50, 5),
            ("T-20", "Reply to Chattogram distributor enquiry", farhan, "done", 100, -8),
        ]:
            T[code] = Task.objects.create(pk=int(code[2:]), title=title, assignee=who, status=st, progress=p,
                                          due=today + timedelta(days=due), hue=next(hues),
                                          created_by=who if code == "T-15" else kamal,
                                          created=at(back(12 if code < "T-20" else 2), hm("10:00")),
                                          done_on=today + timedelta(days=due) if st == "done" else None)

        pools = {
            nadia: ["Morning check-in with Farhan and Tanvir", "Reviewed warehouse stock report",
                    "Supplier call about packaging delivery dates", "Checked purchase orders in ERPNext",
                    ("Price list: competitor comparison", "T-17"), "Planned delivery routes for the week",
                    ("Call with delivery partner about contract terms", "T-18"), "Weekly report for Kamal"],
            tanvir: ["Bank reconciliation, City Bank", "Entered supplier bills in ERPNext",
                     ("Called Apex Traders about overdue invoices", "T-19"), "Prepared the payment run",
                     ("VAT workings: sales register", "T-21"), "Petty cash count and entry",
                     "Payroll inputs for November", "Sent statements to customers"],
            farhan: ["Checked emails and WhatsApp orders", "Customer calls about order status",
                     "Prepared quotation for a walk-in customer", "Showroom visit with a client",
                     ("Cleaned up duplicate contacts in ERPNext", "T-15"), "Delivery complaint follow-ups",
                     "Product demo over video call", "Sent samples by courier", "Weekly sales numbers for Nadia"],
        }
        seed = [11]

        def rnd():
            seed[0] = seed[0] * 16807 % 2147483647
            return seed[0] / 2147483647

        y = back(1)
        for i in range(40, 1, -1):
            d = today - timedelta(days=i)
            if rules.is_weekend(d) or d >= y:
                continue
            for u, pool in pools.items():
                if int(rnd() * 13) == 0:
                    continue  # day off
                pool, m, lunch = list(pool), 9 * 60 + 15 + int(rnd() * 7) * 5, False
                for _ in range(5 + int(rnd() * 4)):
                    if not pool:
                        break
                    item = pool.pop(int(rnd() * len(pool)))
                    text, code = item if isinstance(item, tuple) else (item, None)
                    dur = (4 + int(rnd() * 17)) * 5
                    if m + dur > 19 * 60 + 30:
                        break
                    Entry.objects.create(user=u, day=d, start=m, end=m + dur, text=text, task=T.get(code))
                    m += dur
                    if not lunch and m >= 12 * 60 + 40:
                        m, lunch = m + 45, True
                    elif rnd() < .3:
                        m += 5 * (1 + int(rnd() * 5))

        def P(u, d, s, e, text, code=None):
            return Entry.objects.create(user=u, day=d, start=hm(s), end=hm(e), text=text, task=T.get(code))

        P(farhan, y, "09:40", "10:10", "Checked emails and WhatsApp orders")
        apex = P(farhan, y, "10:10", "11:00", "Call with Apex Traders about their new order and the late payment")
        P(farhan, y, "11:00", "12:30", "Cleaned up duplicate contacts in ERPNext, areas A to F", "T-15")
        P(farhan, y, "13:15", "14:30", "Showroom visit: Rahim Textiles, collected bulk order specs", "T-22")
        P(farhan, y, "14:15", "15:00", "Product demo over video call for Dhaka Home Decor")
        P(farhan, y, "15:10", "16:40", "Delivery complaint follow-ups (4 orders)")
        P(farhan, y, "16:40", "17:30", "Weekly sales numbers for Nadia")
        P(farhan, today, "09:45", "10:15", "Checked overnight emails and WhatsApp orders")
        P(farhan, today, "10:15", "11:30", "Call with Rahim Textiles about bulk order sizes and packing", "T-22")
        P(farhan, today, "11:30", "12:10", "Merged 40 duplicate customer contacts in ERPNext", "T-15")
        P(farhan, today, "13:00", "14:20", "Prepared samples and price sheet for tomorrow's showroom visit")
        P(farhan, today, "13:30", "14:00", "Answered customer WhatsApp questions about delivery dates")
        P(farhan, today, "14:20", "15:05", "Drafted the quote for Rahim Textiles", "T-22")
        P(walid, y, "10:00", "12:30", "Set up Fusscut on the office server")
        P(walid, today, "09:30", "11:00", "ERPNext backup check and server updates")
        P(nadia, today, "09:20", "09:40", "Morning check-in with Farhan and Tanvir")
        P(nadia, today, "09:40", "11:10", "Price list: updated margins sheet with new carton costs", "T-17")
        P(tanvir, y, "09:30", "11:00", "VAT workings: purchase register", "T-21")
        tl = P(tanvir, y, "17:30", "19:40", "Reconciled the bKash merchant account")

        # office time: a few minutes before the first entry and after the last
        for e in Entry.objects.order_by("user", "day", "start"):
            a, new = Attendance.objects.get_or_create(user=e.user, day=e.day, defaults={"time_in": max(0, e.start - 7)})
            if e.day != today:
                a.time_out = max(a.time_out or 0, e.end + 6)
            a.save()

        EntryComment.objects.create(entry=apex, author=kamal, created=at(y, hm("20:12")),
                                    text="Good call. Copy me on the email you send them about the payment.")
        EntryComment.objects.create(entry=tl, author=kamal, created=at(y, hm("21:02")), text="Thanks for staying late on this.")
        DayNote.objects.create(user=farhan, day=y, author=kamal, created=at(y, hm("20:20")),
                               text="Busy day, well handled. Let's talk about the Rahim Textiles pricing tomorrow.")

        TaskComment.objects.create(task=T["T-22"], author=kamal, created=at(back(2), hm("11:10")),
                                   text="They want 400 units. Use the new price list and keep the margin above 18%.")
        TaskComment.objects.create(task=T["T-22"], author=farhan, created=at(y, hm("15:02")),
                                   text="Got the sizes at the showroom. Quote goes out tomorrow morning.")
        TaskComment.objects.create(task=T["T-18"], author=nadia, created=at(y, hm("16:31")),
                                   text="Waiting for their signed contract. They say next week.")

        def A(actor, subject, d, m, text, kind=Activity.TASK, **ref):
            a = Activity.objects.create(actor=actor, subject=subject, created=at(d, m), kind=kind, text=text, **ref)
            if d < y:
                a.read_by.set(User.objects.all())

        A(farhan, farhan, today, hm("11:42"), "moved T-15 Clean up customer contacts in ERPNext to 50%", task=T["T-15"])
        A(kamal, tanvir, y, hm("21:02"), "commented on {whose} entry", Activity.COMMENT, entry=tl, day=y)
        A(kamal, farhan, y, hm("20:20"), "commented on {whose} day", Activity.COMMENT, day=y)
        A(kamal, farhan, y, hm("20:12"), "commented on {whose} entry", Activity.COMMENT, entry=apex, day=y)
        A(kamal, tanvir, y, hm("10:02"), "assigned T-23 Collect trade licence renewal documents to {who}", task=T["T-23"])
        A(kamal, farhan, back(2), hm("11:05"), "assigned T-22 Quote for Rahim Textiles bulk order to {who}", task=T["T-22"])
        A(farhan, farhan, back(5), hm("15:25"), "moved T-15 Clean up customer contacts in ERPNext to 40%", task=T["T-15"])
        A(nadia, nadia, y, hm("16:30"), "marked T-18 Onboard new delivery partner as blocked", Activity.BLOCKED,
          task=T["T-18"])
        A(farhan, farhan, back(6), hm("09:50"), "added T-15 Clean up customer contacts in ERPNext", Activity.SELF_ADDED,
          task=T["T-15"])
        A(farhan, farhan, back(8), hm("17:05"), "marked T-20 Reply to Chattogram distributor enquiry as done", task=T["T-20"])
        A(kamal, nadia, back(9), hm("10:15"), "assigned T-18 Onboard new delivery partner to {who}", task=T["T-18"])

        # leave: Kamal reviews; everyone who logs work has this year's allowance and a few requests
        Workspace.objects.filter(pk=1).update(leave_reviewer=kamal)
        kamal.last_approvers.set([walid])  # picked for him on the next request
        for p in (walid, nadia, tanvir, farhan):
            Allowance.objects.create(user=p, year=today.year, casual=10, annual=14, sick=10)

        def fwd(n):  # n working days after today
            d = today
            while n:
                d += timedelta(days=1)
                if not rules.is_off(d, set(Holiday.objects.values_list("day", flat=True))):
                    n -= 1
            return d

        def ask(who, kind, days, reason, status, asked, by=None, **kw):
            r = LeaveRequest.objects.create(user=who, kind=kind, reason=reason, status=status, created=at(asked, hm("10:30")),
                                            decided_by=by, decided=at(asked, hm("16:00")) if by else None, **kw)
            for d, part in days:
                LeaveDay.objects.create(request=r, day=d, part=part)
            return r

        # Kamal reviews and forwards; Walid approves. The reviewer never approves.
        ask(farhan, "casual", [(back(9), "full")], "Family event in Cumilla.", "approved", back(14), walid
            ).approvers.set([walid])
        for M in (Entry, Attendance):  # he was away, so Attendance shows On leave
            M.objects.filter(user=farhan, day=back(9)).delete()
        ask(farhan, "annual", [(fwd(6), "full"), (fwd(7), "full")], "Trip home for my cousin's wedding.", "approved",
            back(3), walid).approvers.set([walid])
        ask(tanvir, "sick", [(back(2), "second")], "Fever in the afternoon.", "approved", back(2), walid
            ).approvers.set([walid])
        ask(farhan, "sick", [(fwd(2), "first")], "Dentist appointment in the morning.", "review", y)
        ask(farhan, "other", [(back(4), "full")], "Course exam at the university.", "rejected", back(6), kamal,
            other_what="Exam", reject_reason="Month-end close that day. Please pick another date.")
        ask(nadia, "annual", [(fwd(4), "full"), (fwd(5), "full"), (fwd(6), "full")], "Visiting family in Sylhet.",
            "approval", back(2)).approvers.set([walid])

        # stationery: Tanvir keeps it, Kamal approves
        Workspace.objects.filter(pk=1).update(storekeeper=tanvir, stationery_approver=kamal)
        cats = {name: str(Category.objects.create(name=name, icon=icon).pk) for name, icon in (
            ("Writing and desk", "pen"), ("Paper and files", "folder"), ("Cards", "card"), ("Kitchen", "cup"),
            ("Cleaning", "tissue"), ("Fire safety", "fire"))}
        sorts = {"pen": "Writing and desk", "calculator": "Writing and desk", "tissue": "Cleaning"}
        items = {}
        for name, unit, stock, low, asked, icon in (
                ("Ballpoint pen", "", 20, 5, "1", "pen"), ("Notebook", "", 16, 4, "1", "notebook"),
                ("A4 paper", "ream", 5, 3, "1", "paper"), ("Envelope", "", 40, 10, "1", "envelope"),
                ("File folder", "", 12, 5, "1", "folder"), ("Sticky notes", "pad", 9, 3, "1", "sticky"),
                ("Tissue box", "box", 5, 2, "", "tissue"), ("Calculator", "", 2, "", "", "calculator")):
            items[name] = stationery.save_item(tanvir, None, {"name": name, "unit": unit, "stock": stock, "low_at": low,
                                                              "requestable": asked, "icon": icon,
                                                              "category": cats[sorts.get(icon, "Paper and files")]})
        items["Fire extinguisher"] = stationery.save_item(tanvir, None, {
            "name": "Fire extinguisher", "icon": "fire", "category": cats["Fire safety"], "stock": 4, "due_kind": "refill", "due": rules.today() + timedelta(days=12),
            "due_every": 12})
        # the first-aid box (Safety): its items, the box among them, checked every 3 months
        for name, unit, stock, low, kind, days, every in (
                ("First-aid box", "", 1, "", "check", 61, 3), ("Adhesive bandages", "strip", 34, 20, "expires", 820, ""),
                ("Antiseptic wipes", "", 40, 15, "expires", 17, ""), ("Burn gel", "sachet", 2, 3, "expires", -11, ""),
                ("Crepe bandage", "roll", 3, 2, "expires", 1270, ""), ("Disposable gloves", "pair", 18, 10, "", 0, ""),
                ("Eye wash", "bottle", 1, 1, "expires", 40, ""), ("Gauze pads", "pad", 6, 10, "expires", 700, ""),
                ("Paracetamol", "tablet", 24, 10, "expires", 410, "")):
            items[name] = stationery.save_item(tanvir, None, {
                "name": name, "unit": unit, "stock": stock, "low_at": low, "icon": "firstaid", "category": "first-aid",
                "due_kind": kind, "due": rules.today() + timedelta(days=days) if kind else "", "due_every": every})
        ItemDone.objects.create(item=items["First-aid box"], by=tanvir, kind="check", created=at(back(20), hm("10:05")),
                                due=rules.today() - timedelta(days=29))
        StockChange.objects.update(created=at(back(20), hm("09:40")))

        def want(who, name, n, d, upto, note="", reason=""):
            r = stationery.ask(who, items[name].pk, n, note)
            if upto == "rejected":
                stationery.reject(kamal, r, reason)
            elif upto != "waiting":
                stationery.approve(kamal, r)
                if upto == "handed":
                    stationery.hand_over(tanvir, r)
            when = at(d, hm("11:15"))
            ItemRequest.objects.filter(pk=r.pk).update(created=when, decided=when if r.decided else None,
                                                       closed=when if r.closed else None)
            StockChange.objects.filter(request=r).update(created=when)
            Activity.objects.filter(item_request=r).update(created=when)
            Activity.objects.filter(item=r.item).update(created=when)  # the item it left low

        def use(name, n, d, why=""):
            stationery.change_stock(tanvir, items[name], "use", n, why)
            StockChange.objects.filter(pk=items[name].changes.latest("pk").pk).update(created=at(d, hm("10:20")))

        want(farhan, "A4 paper", 1, back(19), "handed")
        want(walid, "Notebook", 2, back(18), "handed")
        want(nadia, "Envelope", 4, back(17), "handed")
        use("Tissue box", 2, back(16), "Meeting room")
        want(farhan, "Ballpoint pen", 2, back(12), "handed")
        want(nadia, "Ballpoint pen", 3, back(11), "handed")
        want(nadia, "Notebook", 1, back(11), "handed")
        want(farhan, "Ballpoint pen", 5, back(8), "rejected", reason="Please ask for two at a time.")
        want(farhan, "Notebook", 1, back(6), "handed")
        want(walid, "Sticky notes", 1, back(5), "handed")
        want(walid, "Envelope", 3, back(2), "handed")
        want(nadia, "Ballpoint pen", 2, back(2), "handed")
        use("Tissue box", 1, y, "Reception")
        want(farhan, "A4 paper", 1, y, "approved", note="For the showroom printer")
        want(nadia, "File folder", 2, y, "approved")
        want(farhan, "Ballpoint pen", 2, today, "waiting", note="For the site visit")
        want(nadia, "A4 paper", 4, today, "waiting")
        for a in Activity.objects.filter(kind=Activity.STATIONERY, created__lt=at(y, 0)):
            a.read_by.set(User.objects.all())

        # incidents (Safety): Nadia is the first aider
        Workspace.objects.filter(pk=1).update(first_aider=nadia)

        def incident(who, d, t, data, items=()):
            i = incidents.record(who, {"day": d.isoformat(), "time": t, "items": items, **data})
            moment = at(d, hm(t) + 20)
            Incident.objects.filter(pk=i.pk).update(created=moment)
            StockChange.objects.filter(incident=i).update(created=moment)
            i.items.update(created=moment)
            Activity.objects.filter(incident=i).update(created=moment)
            return i

        incident(walid, back(4), "09:50", {"kind": "near_miss", "place": "Back stairs",
                 "what": "The handrail on the back stairs came loose at the top bracket when a cleaner held it. Nobody fell.",
                 "action": "Put a sign at the top of the stairs. The building office refixed the rail with new screws.",
                 "people": [(walid.pk, "", "ok"), ("", "Rina (cleaner)", "ok")]})
        incident(farhan, back(2), "14:15", {"kind": "injury", "place": "Kitchen",
                 "what": "A mug broke in the sink while Nadia was washing it and cut the side of her finger.",
                 "action": "Cleaned the cut with a wipe and put on a bandage.", "people": [(nadia.pk, "", "first_aid")]},
                 items=[(items["Antiseptic wipes"].pk, 2), (items["Adhesive bandages"].pk, 1)])
        incident(tanvir, back(9), "10:10", {"kind": "spill", "place": "Reception",
                 "what": "The water dispenser leaked across the floor by the front door.", "action": "Mopped up."})
        incident(farhan, back(1), "11:20", {"kind": "illness", "what": "Had a fever since the morning.",
                 "people": [(farhan.pk, "", "first_aid")]}, items=[(items["Paracetamol"].pk, 1)])
        for a in Activity.objects.filter(kind=Activity.SAFETY, created__lt=at(y, 0)):
            a.read_by.set(User.objects.all())

        self.stdout.write(f"Seeded. Sign in as farhan@ (employee), walid@ (super admin) or kamal@ (admin) company.example / {PASSWORD}")
