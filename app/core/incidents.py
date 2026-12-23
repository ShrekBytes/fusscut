"""Incidents: recording, editing and deleting, and the first-aid items used. Who may see or do what is decided in
`scope`; each function here checks it first, so a view can't forget.

Items used lower the stock through `stationery._move`, so the stock still equals the sum of its register. Using is
never refused for low stock: what was used is kept as said, the stock stops at 0 and the item asks to be counted."""
from collections import Counter
from datetime import datetime, time, timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.utils import timezone

from . import rules, scope
from .models import (ACTION_MAX, COMMENT_MAX, Activity, Incident, IncidentItem, IncidentPerson, Item, StockChange, User,
                     lit)
from .stationery import _line, _move, _number, amount

KINDS = dict(Incident.KINDS)
RESULTS = dict(IncidentPerson.RESULTS)


EARLIEST = 2000  # a year before it is a slip of the keyboard


def _text(v, field, limit):
    """What happened, or what was done about it. Browsers send a line break as two characters; it counts as one."""
    v = str(v or "").replace("\r\n", "\n").strip()
    if len(v) > limit:
        raise ValidationError(f"{field}: keep it under {limit:,} characters.")
    return v


def _happened(day, at):
    """The moment it happened, in the office's time zone. Never in the future."""
    day, at = str(day or "").strip(), str(at or "").strip()
    if not day:
        raise ValidationError("Say on which day it happened.")
    try:
        d = datetime.strptime(day, "%Y-%m-%d").date()
    except ValueError:
        raise ValidationError("Use a date, such as 16 Dec 2026.")
    if d.year < EARLIEST:
        raise ValidationError("Check the year of the date.")
    if not at:
        raise ValidationError("Say at what time it happened, roughly if need be.")
    m = rules.parse_t(at)
    if m is None:
        raise ValidationError("Use a time, such as 2:15 pm.")
    when = datetime.combine(d, time(m // 60, m % 60), tzinfo=rules.office().tz)
    if when > timezone.now() + timedelta(minutes=5):
        raise ValidationError("It can't have happened in the future.")
    return when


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

def _take(actor, inc, item, n):
    """Take `n` of a first-aid item out of the stock for an incident, and say how many really came out. Never refused:
    past the stock it stops at 0 and the item asks the storekeeper to count it. They hear once it becomes low, but not who used it."""
    while True:
        item.refresh_from_db(fields=["stock", "low_at", "retired"])
        was, take = item.stock, min(n, item.stock)
        why = f"Used for {inc.code}" + (f" ({n} used, {was} in stock)" if take < n else "")
        if not take or _move(actor, item, -take, StockChange.USE, why, expect=was, incident=inc) is not None:
            break  # else the stock changed meanwhile: read it again. Nothing in stock changes nothing
    if take < n:
        Item.objects.filter(pk=item.pk).update(recount=True)
    keeper = scope.storekeeper()
    if keeper and keeper != actor and item.low and was > item.low_at:
        Activity.objects.create(actor=actor, subject=keeper, kind=Activity.STATIONERY, item=item,
                                nameless=True, text=f"First aid was used and left {lit(item.name)} low").notify.add(keeper)
    return take


def _use(actor, inc, item, n):
    IncidentItem.objects.create(incident=inc, item=item, name=item.name, unit=item.unit, quantity=n,
                                taken=_take(actor, inc, item, n), by=actor)


def _correct(actor, inc, line, n):
    """An edit says a line's number is now `n` (0: it was wrong). Only the difference moves the stock."""
    if n == line.quantity:
        return
    if n > line.quantity:
        line.taken += _take(actor, inc, line.item, n - line.quantity) if line.item else 0
    else:
        back = line.taken - min(line.taken, n)
        if back and line.item:
            _move(actor, line.item, back, StockChange.BACK, f"Put back: {inc.code} corrected", incident=inc)
        line.taken -= back
    if n:
        line.quantity = n
    else:
        line.removed, line.removed_by = timezone.now(), actor
    line.save()


def _items(inc, typed):
    """What the form's items mean: ({line already there: how many now}, [(item, how many)] to add). `typed` pairs a
    number with 'L<pk>' for a line already there or an item's pk; blanks are left out."""
    lines = {f"L{l.pk}": l for l in inc.items.filter(removed__isnull=True).select_related("item")} if inc else {}
    now, new = dict.fromkeys(lines.values(), 0), []
    for key, n in typed:
        key = str(key or "").strip()
        if not key:
            continue
        n = _number(n, "Say how many were used.")
        if key in lines:
            now[lines[key]] += n
            continue
        item = scope.first_aid_items().filter(pk=rules.whole(key)).first()
        if item is None:  # retired, or no longer first aid, since the form was opened
            raise ValidationError("An item you picked is no longer in the first-aid box, so it was taken off this "
                                  "form. Save again if the rest is right.")
        same = next((l for l in now if l.item_id == item.pk), None)
        if same:  # the item picked again: more of the same
            now[same] += n
        else:
            new.append((item, n))
    return now, new


# ---------- recording and editing ----------

def _people(inc, typed):
    """The people involved, from (a sign-in's pk or '', a visitor's name, their result). Someone deactivated since
    may stay on an incident that already names them."""
    may = set(people_choices().values_list("pk", flat=True))
    if inc:
        may |= set(inc.involved.exclude(user=None).values_list("user", flat=True))
    out, seen = [], set()
    for pk, name, result in typed:
        pk, name = str(pk or "").strip(), _line(name, 80)
        user = rules.whole(pk)
        result = result if result in RESULTS else ""
        if pk:
            if user not in may:
                raise ValidationError("Pick people from the list.")
            if user not in seen:
                seen.add(user)
                out.append(IncidentPerson(user_id=user, result=result))
        elif name:
            out.append(IncidentPerson(name=name, result=result))
    return out


def _fill(actor, inc, data):
    """Check and save everything the form says, on a new incident or an existing one."""
    old = inc if inc.pk else None
    what = _text(data.get("what"), "What happened", COMMENT_MAX)
    if not what:
        raise ValidationError("Say what happened.")
    kind = str(data.get("kind") or "")
    if kind not in KINDS:
        raise ValidationError("Pick what kind of incident it was.")
    people = _people(old, data.get("people") or ())
    now, new = _items(old, data.get("items") or ())
    inc.kind, inc.what, inc.happened = kind, what, _happened(data.get("day"), data.get("time"))
    inc.place, inc.action = _line(data.get("place"), 120), _text(data.get("action"), "What was done about it", ACTION_MAX)
    inc.save()
    inc.involved.all().delete()
    for p in people:
        p.incident = inc
    IncidentPerson.objects.bulk_create(people)
    for line, n in now.items():
        _correct(actor, inc, line, n)
    for item, n in new:
        _use(actor, inc, item, n)


@transaction.atomic
def record(actor, data):
    """Anyone signed in records one, at any time after it happened, all with the same form. The first aider, admins and
    the people named in it are told. `data`: what, kind, day, time, place, action, people ([(pk, name, result)]) and
    items ([(pk, how many)])."""
    if not (actor.is_authenticated and actor.is_active):
        raise Http404
    inc = Incident(reported_by=actor)
    _fill(actor, inc, data)
    _log(actor, inc, f"recorded {inc.code}, {KINDS[inc.kind].lower()}",
         [scope.first_aider(), *scope.admins(), *(p.user for p in inc.involved.select_related("user"))])
    return inc


def version(inc):
    """Changes with every edit: a form opened before someone else's edit can't undo it."""
    return inc.edited.isoformat() if inc.edited else ""


@transaction.atomic
def edit(actor, inc, data):
    """Whoever recorded it, the first aider or an admin corrects anything on it, at any time. It says who did last and
    when; nobody is told."""
    scope.require_edit_incident(actor, inc)
    inc = Incident.objects.select_related("edited_by").get(pk=inc.pk)
    if str(data.get("version") or "") != version(inc):
        raise ValidationError(f"{inc.edited_by.name if inc.edited_by else 'Someone'} changed this incident while you "
                              "were editing. Open it again to see it as it is now.")
    inc.edited_by, inc.edited = actor, timezone.now()
    _fill(actor, inc, data)
    _log(actor, inc, f"edited {inc.code}", [])
    return inc


@transaction.atomic
def delete(actor, inc, items_back):
    """The super admin deletes an incident made by mistake, putting its items back in stock or not. Activity keeps who
    deleted which number; the number is never used again. Nobody keeps an Update about it: some who were told may have
    been taken off it since."""
    scope.require_super_admin(actor)
    code = inc.code
    if items_back:
        for line in inc.items.filter(removed__isnull=True, item__isnull=False, taken__gt=0).select_related("item"):
            _move(actor, line.item, line.taken, StockChange.BACK, f"Put back: {code} deleted", incident=inc)
    _log(actor, None, f"deleted {code}" + (" and put its items back" if items_back else ""), [])
    Activity.notify.through.objects.filter(activity__incident=inc).delete()
    inc.delete()
    return code


# ---------- lists ----------

def used(inc):
    """The items used, each with what it says: '2 pads'."""
    lines = list(inc.items.filter(removed__isnull=True).select_related("by", "item"))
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


def filtered(viewer, kind="", month=""):
    """The Incidents list, newest first, with the first aider's and admins' filters. Each has its people and visitors
    apart and `worst`, the most serious result."""
    q = scope.incidents(viewer).select_related("reported_by").prefetch_related("involved__user")
    if scope.keeps_incidents(viewer):
        if kind in KINDS:
            q = q.filter(kind=kind)
        try:
            m = datetime.strptime(month, "%Y-%m")
            if m.year >= EARLIEST:
                q = q.filter(happened__year=m.year, happened__month=m.month)
        except ValueError:
            pass
    rows, order = list(q), list(RESULTS)
    for inc in rows:
        who = list(inc.involved.all())
        inc.faces = [p.user for p in who if p.user]
        inc.visitors = len(who) - len(inc.faces)
        said = [p.result for p in who if p.result]
        inc.worst = max(said, key=order.index) if said else ""
        inc.worst_said = RESULTS.get(inc.worst, "")
    return rows


def months(viewer):
    """Months with incidents, newest first: ('2026-12', 'December 2026')."""
    seen = sorted({rules.local(h).strftime("%Y-%m") for h in scope.incidents(viewer).values_list("happened", flat=True)},
                  reverse=True)
    return [(m, datetime.strptime(m, "%Y-%m").strftime("%B %Y")) for m in seen]
