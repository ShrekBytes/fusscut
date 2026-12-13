"""Incidents: reporting, the first-aid items used, notes, follow-up, closing and deleting. Who may see or do what is
decided in `scope`; each function here checks it first, so a view can't forget.

Items used lower the stock through `stationery._move`, so the stock still equals the sum of its register. Using is
never refused for low stock: what was used is kept as said, the stock stops at 0 and the item asks to be counted."""
from collections import Counter
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from . import rules, scope
from .models import COMMENT_MAX, TOO_LONG, Activity, Incident, IncidentItem, IncidentNote, Item, StockChange, User, lit
from .stationery import _line, _move, _number, amount

KINDS = dict(Incident.KINDS)


def _text(v):
    """What happened, first aid given, why, what will be done, a note."""
    v = str(v or "").strip()
    if len(v) > COMMENT_MAX:
        raise ValidationError(TOO_LONG)
    return v


def _day(v, empty):
    v = str(v or "").strip()
    if not v:
        raise ValidationError(empty)
    try:
        return datetime.strptime(v, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Use a date, such as 16 Dec 2026.")


def _happened(day, at):
    """The moment it happened, in the office's time zone. Never in the future."""
    d = _day(day, "Say on which day it happened.")
    at = str(at or "").strip()
    m = rules.parse_t(at) if at else 0
    if m is None:
        raise ValidationError("Use a time, such as 2:15 pm.")
    when = datetime.combine(d, time(m // 60, m % 60), tzinfo=rules.office().tz)
    if when > timezone.now() + timedelta(minutes=5):
        raise ValidationError("It can't have happened in the future.")
    return when


def _facts(inc, data):
    """The first aid given, whether they went to hospital (None: not said) and whether it was reported to an authority
    ("" not decided yet)."""
    inc.first_aid = _text(data.get("first_aid"))
    inc.hospital = {"yes": True, "no": False}.get(str(data.get("hospital") or ""))
    inc.told = data.get("told") if data.get("told") in ("yes", "no") else ""


def overdue(inc):
    """A follow-up whose date has passed without being done."""
    return inc.is_open and inc.follow_up and inc.due is not None and inc.done is None and inc.due < rules.today()


def summary(viewer):
    """(open incidents, follow-ups overdue), for the Overview."""
    scope.require_admin(viewer)
    open_ = scope.incidents(viewer).filter(status=Incident.OPEN)
    late = open_.filter(follow_up=True, done__isnull=True, due__lt=rules.today())
    return open_.count(), late.count()


def places(viewer):
    """Places used before in incidents the viewer sees, most used first: suggested, never a default."""
    used = Counter(p.strip() for p in scope.incidents(viewer).values_list("place", flat=True))
    return [p for p, _ in used.most_common(20) if p]


def people_choices():
    """Who may be named as involved: everyone active."""
    return User.objects.filter(is_active=True).order_by("name")


def _log(actor, inc, text, notify, subject=None):
    a = Activity.objects.create(actor=actor, subject=subject or actor, kind=Activity.SAFETY, text=text[:300],
                                incident=inc)
    a.notify.set({p for p in notify if p and p.pk != actor.pk})


# ---------- items used ----------

def _use(actor, inc, item, n):
    """Take `n` of a first-aid item out of the stock for an incident. Never refused: past the stock it stops at 0 and
    the item asks the storekeeper to count it. The storekeeper hears once it becomes low."""
    while True:
        item.refresh_from_db(fields=["stock", "low_at", "retired"])
        was, take = item.stock, min(n, item.stock)
        why = f"Used for {inc.code}" + (f" ({n} used, {was} in stock)" if take < n else "")
        if not take or _move(actor, item, -take, StockChange.USE, why, expect=was, incident=inc) is not None:
            break  # else the stock changed meanwhile: read it again. Nothing in stock changes nothing
    if take < n:
        Item.objects.filter(pk=item.pk).update(recount=True)
    IncidentItem.objects.create(incident=inc, item=item, name=item.name, unit=item.unit, quantity=n, taken=take, by=actor)
    keeper = scope.storekeeper()
    if keeper and keeper != actor and item.low and was > item.low_at:
        Activity.objects.create(actor=actor, subject=keeper, kind=Activity.STATIONERY, item=item,
                                text=f"used first aid that left {lit(item.name)} low").notify.add(keeper)


def _item(pk):
    item = scope.first_aid_items().filter(pk=pk).first() if str(pk).isdigit() else None
    if item is None:
        raise Http404
    return item


def _lines(items):
    """[(item, how many)] from what was typed: an item and a number each, blanks left out."""
    out = []
    for pk, n in items:
        if not str(pk or "").strip():
            continue
        out.append((_item(pk), _number(n, "Say how many were used.")))
    return out


@transaction.atomic
def add_item(actor, inc, pk, n):
    """The first aider or an admin adds items used later."""
    scope.require_incidents(actor)
    item = _item(pk)
    _use(actor, inc, item, _number(n, "Say how many were used."))


@transaction.atomic
def put_back(actor, line):
    """A wrong line comes off, and what it took goes back in stock. Both stock changes are kept."""
    scope.require_incidents(actor)
    if not IncidentItem.objects.filter(pk=line.pk, removed__isnull=True).update(removed=timezone.now(), removed_by=actor):
        raise ValidationError("This was already put back.")
    line.refresh_from_db()
    if line.item_id and line.taken:
        _move(actor, line.item, line.taken, StockChange.BACK, f"Put back from {line.incident.code}",
              incident=line.incident)


# ---------- reporting ----------

@transaction.atomic
def report(actor, data):
    """Anyone signed in reports one, at any time after it happened. The first aider and admins also give the first aid
    given, whether they went to hospital and whether it was reported to an authority. `data`: kind, day, time, place,
    what, people (pks), visitors (names), items ([(pk, how many)]) and those three."""
    if not (actor.is_authenticated and actor.is_active):
        raise Http404
    kind = str(data.get("kind") or "")
    if kind not in KINDS:
        raise ValidationError("Pick what kind of incident it was.")
    when = _happened(data.get("day"), data.get("time"))
    place = _line(data.get("place"), 120)
    if not place:
        raise ValidationError("Say where it happened.")
    what = _text(data.get("what"))
    if not what:
        raise ValidationError("Say what happened.")
    pks = {int(p) for p in data.get("people") or () if str(p).isdigit()}
    people = list(people_choices().filter(pk__in=pks))
    if len(people) != len(pks):
        raise ValidationError("Pick people from the list.")
    visitors = [_line(v, 80) for v in data.get("visitors") or ()]
    lines = _lines(data.get("items") or ())
    inc = Incident(kind=kind, happened=when, place=place, what=what, reported_by=actor,
                   visitors="\n".join(v for v in visitors if v))
    if scope.keeps_incidents(actor):
        _facts(inc, data)
    inc.save()
    inc.people.set(people)
    for item, n in lines:
        _use(actor, inc, item, n)
    _log(actor, inc, f"reported {inc.code}, {KINDS[kind].lower()}", [scope.first_aider(), *scope.admins()])
    return inc


@transaction.atomic
def set_first_aid(actor, inc, data):
    """The first aider or an admin records the first aid given, hospital and authority, at any time."""
    scope.require_incidents(actor)
    _facts(inc, data)
    inc.save(update_fields=["first_aid", "hospital", "told"])


def add_note(actor, inc, text):
    """A later fact, by the first aider, an admin or a person involved. Never edited or deleted."""
    if not scope.may_note(actor, inc):
        raise Http404
    text = _text(text)
    if not text:
        raise ValidationError("Write the note first.")
    return IncidentNote.objects.create(incident=inc, author=actor, text=text)


# ---------- follow-up and closing ----------

@transaction.atomic
def set_follow_up(actor, inc, data):
    """Admins: whether one is needed, why it happened, what will be done, who does it, by when and when it was done."""
    scope.require_admin(actor)
    if not inc.is_open:
        raise ValidationError("This incident is closed.")
    inc.follow_up = bool(data.get("follow_up"))
    if not inc.follow_up:
        inc.why = inc.action = ""
        inc.owner = inc.due = inc.done = None
    else:
        inc.why, inc.action = _text(data.get("why")), _text(data.get("action"))
        if not inc.action:
            raise ValidationError("Say what will be done.")
        owner = str(data.get("owner") or "")
        inc.owner = people_choices().filter(pk=owner).first() if owner.isdigit() else None
        if owner and inc.owner is None:
            raise ValidationError("Pick who does it from the list.")
        inc.due = _day(data.get("due"), "Say by when it will be done.")
        done = str(data.get("done") or "").strip()
        inc.done = _day(done, "") if done else None
        if inc.done and inc.done > rules.today():
            raise ValidationError("It can't be done in the future.")
    inc.save(update_fields=["follow_up", "why", "action", "owner", "due", "done"])


@transaction.atomic
def close(actor, inc):
    """The first aider or an admin closes one that needs no follow-up; one with a follow-up is closed by an admin once
    the follow-up is done. The reporter and the people involved are told."""
    scope.require_incidents(actor)
    inc.refresh_from_db()
    if inc.follow_up:
        scope.require_admin(actor)
        if not inc.done:
            raise ValidationError("Close it once the follow-up is done.")
    if not Incident.objects.filter(pk=inc.pk, status=Incident.OPEN).update(
            status=Incident.CLOSED, closed_by=actor, closed=timezone.now()):
        raise ValidationError("This incident is already closed.")
    inc.refresh_from_db()
    _log(actor, inc, f"closed {inc.code}, which {{who}} reported", [inc.reported_by, *inc.people.all()],
         subject=inc.reported_by)


@transaction.atomic
def delete(actor, inc, items_back):
    """The super admin deletes an incident made by mistake, putting its items back in stock or not. Activity keeps who
    deleted which number; the number is never used again."""
    scope.require_super_admin(actor)
    code = inc.code
    if items_back:
        for line in inc.items.filter(removed__isnull=True, item__isnull=False, taken__gt=0).select_related("item"):
            _move(actor, line.item, line.taken, StockChange.BACK, f"Put back: {code} deleted", incident=inc)
    _log(actor, None, f"deleted {code}" + (" and put its items back" if items_back else ""), [])
    inc.delete()
    return code


# ---------- lists ----------

def used(inc):
    """The items used, each with what it says: '2 pads'."""
    lines = list(inc.items.select_related("by", "removed_by"))
    for line in lines:
        line.said = amount(line.quantity, line.unit)
    return lines


def by_month(viewer, year):
    """Incidents in each month of a year by kind: {kind: [12 counts]}."""
    scope.require_incidents(viewer)
    out = {k: [0] * 12 for k in KINDS}
    for inc in scope.incidents(viewer).filter(happened__year=year):
        out[inc.kind][rules.local(inc.happened).month - 1] += 1
    return out


def filtered(viewer, kind="", month="", status=""):
    """The Incidents list, newest first, each marked `late` when its follow-up is overdue, with the first aider's and
    admins' filters."""
    q = scope.incidents(viewer).select_related("reported_by").prefetch_related("people")
    if scope.keeps_incidents(viewer):
        if kind in KINDS:
            q = q.filter(kind=kind)
        if status in (Incident.OPEN, Incident.CLOSED):
            q = q.filter(status=status)
        try:
            m = datetime.strptime(month, "%Y-%m")
            q = q.filter(happened__year=m.year, happened__month=m.month)
        except ValueError:
            pass
    rows = list(q)
    for inc in rows:
        inc.late = overdue(inc)
    return rows


def months(viewer):
    """Months with incidents, newest first: ('2026-12', 'December 2026')."""
    seen = sorted({rules.local(h).strftime("%Y-%m") for h in scope.incidents(viewer).values_list("happened", flat=True)},
                  reverse=True)
    return [(m, datetime.strptime(m, "%Y-%m").strftime("%B %Y")) for m in seen]
