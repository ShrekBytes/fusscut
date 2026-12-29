"""Stationery: the office's items, their stock, and asking for them. Who may see what is decided in `scope`; each
function here checks it first, so a view can't forget.

Stock is what is free to give or use. Every change to it goes through `_move`, which writes the StockChange with it,
so the number always equals the sum of its register. Approving a request takes it out of stock; handing it over
changes no stock and makes it taken."""
from calendar import month_name as MONTHS, monthrange
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from hashlib import sha256
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F, Min, Q, Sum
from django.http import Http404
from django.utils import timezone
from PIL import Image

from . import pictures, rules, scope
from .models import COMMENT_MAX, TOO_LONG, Activity, Category, Item, ItemDone, ItemPicture, ItemRequest, StockChange, lit

MOST = 99_999  # a sane ceiling for any number typed here
OFF = "Requests open once the super admin chooses a storekeeper and an approver."
NOT_A_PICTURE = "Choose a JPG, PNG or WebP picture under 5 MB."
PICTURE_SIDE = 256
DUE_SOON = 30  # days before its date that an item is due
MOST_MONTHS = 120


# ---------- wording ----------

def units(n, unit):
    """'ream', 'reams', 'boxes'. Only plain English words take an ending; 'pcs' and other scripts stay as typed."""
    if n == 1 or not unit or not (unit.isascii() and unit.isalpha()) or unit.endswith("s"):
        return unit
    return unit + ("es" if unit.endswith(("x", "ch", "sh")) else "s")


def amount(n, unit):
    """'2 reams', or '2' for single things."""
    return f"{n} {units(n, unit)}".strip()


def what(req):
    """'2 reams of A4 paper', '2 × Ballpoint pen'."""
    n, item = req.quantity, req.item
    return f"{amount(n, item.unit)} of {item.name}" if item.unit else f"{n} × {item.name}"


# ---------- reading what was typed ----------

def _number(v, empty, least=1):
    v = str(v or "").strip()
    if not v:
        raise ValidationError(empty)
    if not (v.isascii() and v.isdigit()):
        raise ValidationError(f"Use a whole number, {least} or more.")
    if len(v) > 18:  # int() refuses thousands of digits
        raise ValidationError(f"Use a number up to {MOST:,}.")
    if int(v) < least:
        raise ValidationError(f"Use a whole number, {least} or more.")
    if int(v) > MOST:
        raise ValidationError(f"Use a number up to {MOST:,}.")
    return int(v)


def _line(v, limit=200):
    v = " ".join(str(v or "").split())
    if len(v) > limit:
        raise ValidationError(f"Keep it under {limit} characters.")
    return v


def _date(v):
    try:
        return date.fromisoformat(str(v).strip())
    except ValueError:
        raise ValidationError("Use a date, such as 16 Dec 2027.")


# ---------- roles ----------

def is_open():
    """Requests need someone to approve them and someone to hand them over."""
    return scope.storekeeper() is not None and scope.stationery_approver() is not None


def waiting_on_approver(viewer):
    """Every waiting request, oldest first. Someone deactivated since is still listed, so it can be rejected."""
    scope.require_stationery_approver(viewer)
    return (ItemRequest.objects.filter(status=ItemRequest.WAITING).select_related("user", "item")
            .order_by("created", "pk"))


def to_hand_over(viewer):
    """Approved and not given yet, oldest first. Someone deactivated since is still listed, so it can be cancelled."""
    scope.require_storekeeper(viewer)
    return (ItemRequest.objects.filter(status=ItemRequest.APPROVED).select_related("user", "item", "decided_by")
            .order_by("decided", "pk"))


def waiting_count(viewer):
    """What waits on `viewer`, for the sidebar."""
    n = waiting_on_approver(viewer).count() if scope.stationery_approver() == viewer else 0
    return n + (to_hand_over(viewer).count() + due_items(viewer).count() if scope.storekeeper() == viewer else 0)


# ---------- stock ----------

def _move(actor, item, delta, kind, why="", request=None, expect=None, incident=None):
    """Change an item's stock and write it in the register. Never below zero, even when two changes arrive together.
    `expect`: only if the stock is still this. Returns the stock it left, or None if it couldn't be done.
    Call inside a transaction."""
    q = Item.objects.filter(pk=item.pk, stock__gte=max(0, -delta), stock__lte=max(0, MOST * 10 - delta))
    if expect is not None:
        q = q.filter(stock=expect)
    if not q.update(stock=F("stock") + delta):
        return None
    item.refresh_from_db(fields=["stock"])
    StockChange.objects.create(item=item, by=actor, kind=kind, delta=delta, after=item.stock, why=why, request=request,
                               incident=incident, first_aid=incident is not None)
    return item.stock


def promised(item):
    """Approved and not handed over yet: out of stock, but still on the shelf."""
    return (item.requests.filter(status=ItemRequest.APPROVED).aggregate(n=Sum("quantity"))["n"]) or 0


CHANGES = ("add", "use", "correct")


@transaction.atomic
def change_stock(actor, item, how, n, why="", was=None):
    """The storekeeper's three changes: add what came in, use what was taken without a request, or correct the count
    to what is really there (`was` is the stock they saw)."""
    scope.require_storekeeper(actor)
    if how not in CHANGES or item.retired:
        raise Http404
    why = _line(why)
    if how == "correct":
        n = _number(n, "Type the number you counted.", least=0)
        if not why:
            raise ValidationError("Say why the count was wrong.")
        seen = int(was) if str(was).isdigit() else item.stock
        if n == seen == item.stock:
            raise ValidationError(f"The count is already {n}.")
        if _move(actor, item, n - seen, StockChange.CORRECT, why, expect=seen) is None:
            item.refresh_from_db(fields=["stock"])
            raise ValidationError(f"The stock changed to {item.stock} meanwhile. Check the count again.")
        Item.objects.filter(pk=item.pk).update(recount=False)  # counted
        return
    n = _number(n, "Type how many.")
    if _move(actor, item, n if how == "add" else -n, StockChange.ADD if how == "add" else StockChange.USE, why) is None:
        item.refresh_from_db(fields=["stock"])
        raise ValidationError("That is more than an item can hold." if how == "add" else f"Only {item.stock} in stock.")


# ---------- what is due ----------

def due_items(viewer):
    """Items to check, refill, service or replace within DUE_SOON days, or late; the earliest first."""
    return (scope.items(viewer).filter(retired=False, due__lte=rules.today() + timedelta(days=DUE_SOON))
            .order_by("due", *Item._meta.ordering))


def is_due(item):
    """Due within DUE_SOON days, or late."""
    return item.due is not None and item.due <= rules.today() + timedelta(days=DUE_SOON)


def next_due(item):
    """When it is due again if it is done today, or None if it doesn't repeat."""
    if not item.due_every:
        return None
    today = rules.today()
    months = today.year * 12 + today.month - 1 + item.due_every
    y, m = months // 12, months % 12 + 1
    return date(y, m, min(today.day, monthrange(y, m)[1]))


def _due(data):
    """What is due, when, and every how many months, as typed: nothing without a kind, else at least the first two."""
    kind, day, every = (str(data.get(k) or "").strip() for k in ("due_kind", "due", "due_every"))
    if not kind:
        return "", None, None  # the form hides the other two
    if kind not in dict(Item.DUE):
        raise ValidationError("Pick what is due.")
    if not day:
        raise ValidationError("Give the date it is due.")
    every = _number(every, "") if every else None
    if every and every > MOST_MONTHS:
        raise ValidationError(f"Repeat within {MOST_MONTHS} months.")
    return kind, _date(day), every


@transaction.atomic
def mark_done(actor, item, after, was):
    """The storekeeper did what was due on `was` (the date they saw). `after` is the next date; with none, nothing is
    due on the item any more."""
    scope.require_storekeeper(actor)
    after = _date(after) if str(after or "").strip() else None
    if after and after <= rules.today():
        raise ValidationError("The next date must be after today.")
    kind, seen = item.due_kind, _date(was)
    new = {"due": after} if after else {"due": None, "due_kind": "", "due_every": None}
    if not Item.objects.filter(pk=item.pk, retired=False, due=seen, due_kind=kind).update(**new):
        raise ValidationError("This was changed meanwhile. Close this and look again.")
    ItemDone.objects.create(item=item, by=actor, kind=kind, due=seen)
    item.refresh_from_db()


# ---------- categories ----------

def _named(actor, name):
    """The category with this name in any capitals: a fixed one's key, a row, or None. Compared here, as SQLite only
    knows the capitals of plain English letters."""
    name = name.casefold()
    fixed = next((k for k, (n, _) in Category.FIXED.items() if name in (k, n.casefold())), None)
    return fixed or next((c for c in scope.categories(actor) if c.name.casefold() == name), None)


def _category(actor, data):
    """(category, first aid) as picked: a category, First aid, Other (nothing picked), or the name of a new one. A new
    name that is already there means that one."""
    key = str(data.get("category") or Category.OTHER)
    if key == "new":
        name = _line(data.get("new_category"), 40)
        if not name:
            raise ValidationError("Name the new category.")
        key = _named(actor, name) or Category(name=name)
        if isinstance(key, Category):
            return key, False
    if key in Category.FIXED:
        return None, key == Category.FIRST_AID
    category = next((c for c in scope.categories(actor) if str(c.pk) == key), None)
    if category is None:
        raise ValidationError("That category is gone. Pick another.")
    return category, False


def rename_category(actor, category, name):
    scope.require_storekeeper(actor)
    name = _line(name, 40)
    if not name:
        raise ValidationError("Give the category a name.")
    if _named(actor, name) not in (None, category):
        raise ValidationError(f"There is already a category called {name}.")
    category.name = name
    category.save(update_fields=["name"])


def delete_category(actor, category):
    """Its items move to Other, retired ones too."""
    scope.require_storekeeper(actor)
    category.delete()


# ---------- items ----------

def _picture(f):
    """The upload as a small WebP: its own shape and transparency kept, every tag dropped."""
    im = pictures.load(f, NOT_A_PICTURE)
    im.thumbnail((PICTURE_SIDE, PICTURE_SIDE), Image.Resampling.LANCZOS)
    im.info = {}
    out = BytesIO()
    im.save(out, "WEBP", quality=86, method=6)
    return out.getvalue()


@transaction.atomic
def save_item(actor, item, data, picture=None):
    """Add an item (`item` None, with its first count) or edit one. Stock is never edited here."""
    scope.require_storekeeper(actor)
    new = item is None
    name, unit = _line(data.get("name"), 80), _line(data.get("unit"), 20)
    if not name:
        raise ValidationError("Give the item a name.")
    same = Item.objects.filter(name__iexact=name).exclude(pk=None if new else item.pk).first()
    if same:
        raise ValidationError(f"{same.name} is retired. Bring it back instead." if same.retired
                              else f"{same.name} is already in the list.")
    low = str(data.get("low_at") or "").strip()
    low = _number(low, "", least=0) if low else None
    icon = data.get("icon") or "box"
    if icon not in dict(Item.ICONS):
        raise ValidationError("Pick one of the icons.")
    due = _due(data)
    category, first_aid = _category(actor, data)
    requestable = bool(data.get("requestable")) and not first_aid
    first = _number(data.get("stock") or "0", "", least=0) if new else 0
    shot = _picture(picture) if picture else None
    if new:
        item = Item()
    elif item.requestable and not requestable and item.requests.filter(status__in=ItemRequest.OPEN).exists():
        raise ValidationError("It has open requests. Finish them before turning requests off.")
    item.name, item.unit, item.low_at, item.icon = name, unit, low, icon
    if category and not category.pk:
        category.save()
    item.requestable, item.first_aid, item.category = requestable, first_aid, category
    item.due_kind, item.due, item.due_every = due
    if shot:
        item.picture_v = sha256(shot).hexdigest()[:12]
    elif data.get("no_picture"):
        item.picture_v = ""
    if new:
        item.save()
        if first:
            _move(actor, item, first, StockChange.FIRST)
    else:
        item.save(update_fields=["name", "unit", "low_at", "icon", "requestable", "picture_v", "due_kind", "due",
                                 "due_every", "first_aid", "category"])
    if shot:
        ItemPicture.objects.update_or_create(item=item, defaults={"data": shot})
    elif not item.picture_v:
        ItemPicture.objects.filter(item=item).delete()
    return item


def set_retired(actor, item, retired):
    """Retired items leave the lists and stay in past records."""
    scope.require_storekeeper(actor)
    q = Item.objects.filter(pk=item.pk)
    if retired:
        q = q.exclude(requests__status__in=ItemRequest.OPEN)
    if not q.update(retired=retired):
        raise ValidationError("It has open requests. Finish them before retiring it.")
    item.refresh_from_db()


@transaction.atomic
def delete_item(actor, item):
    """A retired item and every record of it: stock changes, what was done on it, requests, what was taken and used,
    and the Activity about them. It can't be undone. Retiring first means it has no open requests."""
    scope.require_storekeeper(actor)
    if not Item.objects.filter(pk=item.pk, retired=True).exists():
        raise ValidationError("Retire it before deleting it.")
    Activity.objects.filter(Q(item=item) | Q(item_request__item=item)).delete()
    ItemDone.objects.filter(item=item).delete()
    StockChange.objects.filter(item=item).delete()  # before the requests they point to
    ItemRequest.objects.filter(item=item).delete()
    item.delete()


# ---------- requests ----------

def _log(actor, req, text, notify=()):
    """Every step is in Activity; it is an Update only for `notify` (never the actor). What was written with the
    request or its rejection is never copied here."""
    a = Activity.objects.create(actor=actor, subject=req.user, kind=Activity.STATIONERY, text=text[:300],
                                item_request=req)
    a.notify.set([p for p in notify if p and p.pk != actor.pk])


@transaction.atomic
def ask(actor, pk, quantity, note=""):
    """Anyone active asks for some of a requestable item. Stock is not looked at: they don't see it."""
    item = scope.requestable_items().filter(pk=pk).first()
    if item is None:
        raise Http404
    if not is_open():
        raise ValidationError(OFF)
    req = ItemRequest.objects.create(user=actor, item=item, quantity=_number(quantity, "Type how many you need."),
                                     note=_line(note))
    _log(actor, req, f"asked for {lit(what(req))}", notify=[scope.stationery_approver()])
    return req


def settled(req, actor):
    """Why a request can't be changed any more, in a sentence."""
    req.refresh_from_db()
    by = req.closed_by or req.decided_by
    who = "you" if by == actor else by.name if by else "someone"
    said = {ItemRequest.WAITING: "This request is still waiting for approval.",
            ItemRequest.HANDED: f"This was already handed over by {who}."}
    return said.get(req.status, f"This request was already {req.get_status_display().lower()} by {who}.")


def _step(actor, req, frm, to, **fields):
    """Move a request on only if it is still `frm`: the first one wins, a late one is told."""
    if not ItemRequest.objects.filter(pk=req.pk, status=frm).update(status=to, **fields):
        raise ValidationError(settled(req, actor))
    req.refresh_from_db()


@transaction.atomic
def approve(actor, req):
    """All of it or none. The stock goes down now, so it can't be promised twice; the storekeeper gives it."""
    scope.require_stationery_approver(actor)
    _step(actor, req, ItemRequest.WAITING, ItemRequest.APPROVED, decided_by=actor, decided=timezone.now())
    item = req.item
    if _move(actor, item, -req.quantity, StockChange.OUT, request=req) is None:
        item.refresh_from_db(fields=["stock"])
        raise ValidationError(f"Only {item.stock} in stock. Reject it, or wait until there is more.")
    keeper = scope.storekeeper()
    _log(actor, req, f"approved {{whose}} request for {lit(what(req))}", notify=[req.user, keeper])
    if keeper and keeper != actor and item.low and item.stock + req.quantity > item.low_at:  # only as it becomes low
        Activity.objects.create(actor=actor, subject=keeper, kind=Activity.STATIONERY, item=item,
                                text=f"approved a request that left {lit(item.name)} low").notify.add(keeper)


@transaction.atomic
def reject(actor, req, reason=""):
    """With an optional reason that only the person and the approver read."""
    scope.require_stationery_approver(actor)
    reason = (reason or "").strip()
    if len(reason) > COMMENT_MAX:
        raise ValidationError(TOO_LONG)
    _step(actor, req, ItemRequest.WAITING, ItemRequest.REJECTED, decided_by=actor, decided=timezone.now(),
          reject_reason=reason)
    _log(actor, req, f"rejected {{whose}} request for {lit(what(req))}", notify=[req.user])


@transaction.atomic
def withdraw(actor, req):
    """The person takes back a request still waiting."""
    if req.user_id != actor.pk:
        raise Http404
    _step(actor, req, ItemRequest.WAITING, ItemRequest.WITHDRAWN, closed_by=actor, closed=timezone.now())
    _log(actor, req, f"withdrew {{whose}} request for {lit(what(req))}")


@transaction.atomic
def cancel(actor, req):
    """The person or the storekeeper calls off an approved request before it is handed over: its stock goes back."""
    keeper = scope.storekeeper()
    if actor.pk != req.user_id and actor != keeper:
        raise Http404
    _step(actor, req, ItemRequest.APPROVED, ItemRequest.CANCELLED, closed_by=actor, closed=timezone.now())
    _move(actor, req.item, req.quantity, StockChange.BACK, request=req)
    _log(actor, req, f"cancelled {{whose}} request for {lit(what(req))}", notify=[req.user, keeper])


@transaction.atomic
def hand_over(actor, req):
    """The storekeeper has given it. Now it is taken, and final."""
    scope.require_storekeeper(actor)
    _step(actor, req, ItemRequest.APPROVED, ItemRequest.HANDED, closed_by=actor, closed=timezone.now())
    _log(actor, req, f"handed {lit(what(req))} to {{who}}")


# ---------- what was taken ----------

@dataclass(frozen=True, order=True)
class Period:
    """A month of a year, or with no month the whole year."""
    year: int
    month: int = 0

    @classmethod
    def of(cls, day, monthly=True):
        return cls(day.year, day.month if monthly else 0)

    def step(self, n):
        if not self.month:
            return Period(self.year + n)
        months = self.year * 12 + self.month - 1 + n
        return Period(months // 12, months % 12 + 1)

    def within(self, field):
        """The filter for a moment in this period."""
        return {f"{field}__year": self.year, **({f"{field}__month": self.month} if self.month else {})}

    @property
    def query(self):
        return f"?month={self.year}-{self.month:02d}" if self.month else f"?year={self.year}"

    def __str__(self):
        return f"{MONTHS[self.month]} {self.year}" if self.month else str(self.year)

    def beside(self, other):
        """Its name next to another period: the year only where it differs."""
        return MONTHS[self.month] if self.month and self.year == other.year else str(self)


def first_day(viewer):
    """The day something was first handed over or used, or today."""
    found = (scope.given_requests(viewer).filter(status=ItemRequest.HANDED).aggregate(m=Min("closed"))["m"],
             scope.office_use(viewer).aggregate(m=Min("created"))["m"])
    return min((rules.local(m).date() for m in found if m), default=rules.today())


def taken(person, period):
    """What was handed over to them then: [(item, how many)], most first. For their own page or `stationery_person`."""
    sums = dict(ItemRequest.objects.filter(user=person, status=ItemRequest.HANDED, **period.within("closed"))
                .order_by().values_list("item").annotate(n=Sum("quantity")))
    return sorted(((i, sums[i.pk]) for i in Item.objects.filter(pk__in=sums)), key=lambda t: (-t[1], t[0].name.lower()))


def taken_by(viewer, item, year):
    """Who took this item that year: [(person, how many)], most first."""
    sums = dict(scope.given_requests(viewer).filter(item=item, status=ItemRequest.HANDED, closed__year=year)
                .order_by().values_list("user").annotate(n=Sum("quantity")))
    return sorted(((p, sums[p.pk]) for p in scope.stationery_people(viewer, year) if p.pk in sums),
                  key=lambda t: (-t[1], t[0].name))


# ---------- usage ----------

def _used(viewer, period):
    """{person's pk: {item's pk: how many}}; what the office used without a request is under None."""
    out = defaultdict(dict)
    handed = scope.given_requests(viewer).filter(status=ItemRequest.HANDED, **period.within("closed"))
    for who, item, n in handed.order_by().values_list("user", "item").annotate(n=Sum("quantity")):
        out[who][item] = n
    uses = scope.office_use(viewer).filter(**period.within("created"))
    for item, n in uses.order_by().values_list("item").annotate(n=Sum("delta")):
        out[None][item] = -n
    return out


def _totals(used):
    out = Counter()
    for counts in used.values():
        out.update(counts)
    return out


def usage(viewer, period):
    """Everything used in a period, by person and in total, beside the period before it. `items` has what was used in
    either, most used first; each row's numbers are in that order. A month has only those who took something."""
    used = _used(viewer, period)
    now, before = _totals(used), _totals(_used(viewer, period.step(-1)))
    items = sorted(scope.items(viewer).filter(pk__in={*now, *before}),
                   key=lambda i: (-now[i.pk], -before[i.pk], i.name.lower()))
    row = lambda who: [used.get(who, {}).get(i.pk, 0) for i in items]
    people = [p for p in scope.stationery_people(viewer, period.year) if not period.month or p.pk in used]
    return {"items": items, "people": [(p, row(p.pk)) for p in people], "office": row(None) if None in used else None,
            "any": bool(now), "total": [(i, now[i.pk]) for i in items], "before": [before[i.pk] for i in items],
            "graph": _graph([(i, before[i.pk], now[i.pk]) for i in items]) if before else None}


def by_month(viewer, year):
    """What was used in each month of a year, January first: {item's pk: how many}."""
    return [_totals(_used(viewer, Period(year, m))) for m in range(1, 13)]


def details(viewer, period):
    """Each thing used in a period, oldest first: (day, who took it, item, how many, who recorded it, note or reason)."""
    handed = scope.given_requests(viewer).filter(status=ItemRequest.HANDED, **period.within("closed"))
    rows = [(r.closed, r.user.name, r.item.name, r.quantity, r.closed_by.name if r.closed_by else "", r.note)
            for r in handed.select_related("user", "item", "closed_by")]
    uses = scope.office_use(viewer).filter(**period.within("created"))
    rows += [(c.created, "First aid" if c.first_aid else "Office use", c.item.name, -c.delta,
              "" if c.first_aid else c.by.name, c.why) for c in uses.select_related("item", "by")]  # an incident's people stay private
    return [(rules.local(at).date(), *rest) for at, *rest in sorted(rows, key=lambda r: r[0])]


def _graph(pairs):
    """Columns as a share of the axis, which ends on a round number with at most five steps."""
    top = max(max(b, n) for _, b, n in pairs)
    step = next(s for p in range(8) for s in (10 ** p, 2 * 10 ** p, 5 * 10 ** p) if top <= 5 * s)
    end = -(-top // step) * step
    share = lambda n: f"{n / end * 100:.2f}"
    return {"ticks": [(n, share(n)) for n in range(0, end + 1, step)],
            "cols": [{"item": i, "before": b, "now": n, "before_h": share(b), "now_h": share(n), "top": share(max(b, n))}
                     for i, b, n in pairs]}
