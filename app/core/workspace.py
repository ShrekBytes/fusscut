"""Workspace: the super admin's people, roles and office settings.

Every action takes the person acting first and raises Http404 for anyone but the super admin, so the
Workspace is indistinguishable from a page that does not exist. Views call these and nothing else.
"""
import secrets
from datetime import date
from decimal import Decimal, InvalidOperation
from functools import cache
from hashlib import sha256
from io import BytesIO
from zoneinfo import available_timezones

from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction
from django.http import Http404
from django.shortcuts import get_object_or_404
from PIL import Image

from . import leave, pictures, rules, scope
from .leave import days_word, fmt_days
from .scope import require_admin, require_super_admin as require_super
from .models import ALLOWED_KINDS, AVATARS, Activity, Allowance, ExtraDay, Holiday, Logo, User, Workspace, lit


def people(actor):
    """The super admin: everyone, deactivated people last. Other admins: the active people, read only."""
    require_admin(actor)
    if actor.is_super_admin:
        return User.objects.order_by("-is_active", "name")
    return User.objects.filter(is_active=True).order_by("name")


def holidays(actor):
    """Every holiday, each with `worked` set when the office works it (an extra working day is on it)."""
    scope.require_calendar(actor)
    worked = set(ExtraDay.objects.values_list("day", flat=True))
    out = list(Holiday.objects.select_related("makeup").order_by("day"))
    for h in out:
        h.worked = h.day in worked
    return out


def holiday(actor, pk):
    scope.require_calendar(actor)
    return get_object_or_404(Holiday.objects.select_related("makeup"), pk=pk)


def extra_days(actor):
    """Every extra working day, with the holiday it is in place of and whether it still does anything."""
    scope.require_calendar(actor)
    return scope.extra_days()


def in_groups(days, owed=lambda x: False):
    """(heading, days) as the lists show them: those still to make up, the coming ones soonest first, then the ones
    gone by, latest first."""
    today = rules.today()
    rest = [x for x in days if not owed(x)]
    groups = [("To make up", [x for x in days if owed(x)]), ("Coming", [x for x in rest if x.day >= today]),
              ("Earlier", [x for x in rest if x.day < today][::-1])]
    return [g for g in groups if g[1]]


def is_owed(h):
    """A day off the office still has to work another day for."""
    return h.swap and (h.made_up is None or h.made_up.day >= rules.today())


def settings(actor):
    require_super(actor)
    return Workspace.get()


# ---------- people ----------

TEMP_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # no 0/o, 1/l/i: read aloud and typed by hand


def temp_password():
    """A one-time password to hand over in person, e.g. 'kq7m-x2fa-p9ht'. About 59 bits."""
    return "-".join("".join(secrets.choice(TEMP_ALPHABET) for _ in range(4)) for _ in range(3))


def issue_temp_password(person):
    """No permission check: for the actions below and the server command. Caller saves."""
    pw = temp_password()
    person.set_password(pw)  # also signs them out everywhere: the session hash changes
    person.must_change_password = True
    return pw


def clean_email(email, person=None):
    email = (email or "").strip().lower()
    validate_email(email)
    if User.objects.filter(email=email).exclude(pk=getattr(person, "pk", None)).exists():
        raise ValidationError("Someone already signs in with that email.")
    return email


def add_person(actor, *, name, email, designation="", logs_work=True):
    """Returns the new person and their temporary password, which is shown once and never stored."""
    require_super(actor)
    name = (name or "").strip()
    if not name:
        raise ValidationError("Add their name.")
    email = clean_email(email)
    person = User(email=email, name=name, designation=(designation or "").strip(), logs_work=logs_work,
                  colour=AVATARS[User.objects.count() % len(AVATARS)])
    pw = issue_temp_password(person)
    person.save()
    return person, pw


def person(actor, pk):
    require_super(actor)
    return get_object_or_404(User, pk=pk)


def reset_password(actor, person):
    require_super(actor)
    if person == actor:
        raise ValidationError("Change your own password from your profile.")
    pw = issue_temp_password(person)
    person.save(update_fields=["password", "must_change_password"])
    return pw


def set_active(actor, person, active):
    """A deactivated person can't sign in and is signed out at once. Nothing of theirs is deleted."""
    require_super(actor)
    if person == actor:
        raise ValidationError("You can't deactivate yourself. Hand over the super admin role first.")
    person.is_active = active
    person.save(update_fields=["is_active"])


def edit_details(actor, person, *, email, designation):
    require_super(actor)
    person.email = clean_email(email, person)
    person.designation = (designation or "").strip()
    person.save(update_fields=["email", "designation"])


def set_admin(actor, person, admin):
    require_super(actor)
    if person.is_super_admin:
        raise ValidationError("The super admin is always an admin. Hand the role over to change it.")
    person.role = User.ADMIN if admin else User.EMPLOYEE
    person.save(update_fields=["role"])


def set_logs_work(actor, person, on):
    require_super(actor)
    person.logs_work = on
    person.save(update_fields=["logs_work"])


def hand_over(actor, person):
    """The super admin role moves to an active admin; the giver stays an admin. Always exactly one."""
    require_super(actor)
    if person == actor or not person.is_active or not person.is_admin:
        raise ValidationError("Hand the role to an active admin. Make them an admin first.")
    try:
        with transaction.atomic():
            # the giver must still be the super admin: two handovers at once leave exactly one
            if not User.objects.filter(pk=actor.pk, role=User.SUPER).update(role=User.ADMIN, is_superuser=False):
                raise Http404
            User.objects.filter(pk=person.pk).update(role=User.SUPER, is_superuser=True)
    except IntegrityError:
        raise ValidationError("The role changed hands meanwhile. Reload the page.")
    actor.refresh_from_db()
    person.refresh_from_db()


# ---------- settings ----------

GRACES = [0, 5, 10, 15, 20, 30]


@cache
def time_zones():
    """Every named time zone, as people know them ('Asia/Dhaka', 'Europe/Berlin'), and UTC."""
    return sorted(z for z in available_timezones() if "/" in z and not z.startswith(("Etc/", "SystemV/"))) + ["UTC"]


def _office(ws, data):
    """The office's name, time zone, weekend days and first day of the week, where present in `data`."""
    if "office_name" in data:
        ws.office_name = (data["office_name"] or "").strip()[:120]
    if "time_zone" in data:
        if data["time_zone"] not in time_zones():
            raise ValidationError("Pick a time zone from the list.")
        ws.time_zone = data["time_zone"]
    if "week_start" in data:
        v = str(data["week_start"])
        if not (v.isdigit() and int(v) < 7):
            raise ValidationError("Pick the day weeks start on.")
        ws.week_start = int(v)
    if "weekend_set" in data:  # checkboxes: none ticked sends nothing, so the form says it was there
        days = data.getlist("weekend") if hasattr(data, "getlist") else data.get("weekend", [])
        if not all(str(d).isdigit() and int(d) < 7 for d in days):
            raise ValidationError("Pick the weekend days.")
        days = sorted({int(d) for d in days})
        if len(days) == 7:
            raise ValidationError("Leave at least one working day.")
        ws.weekend = ",".join(map(str, days))


def save_settings(actor, data):
    """Changes only the settings present in `data`. They apply at once: lock, late and absent read them live."""
    require_super(actor)
    ws = Workspace.get()
    _office(ws, data)
    for field, what in (("office_start", "start"), ("absent_at", "absent")):
        if field in data:  # typed or picked: any minute, as offices and shifts start at all times
            m = rules.parse_t(data[field], arrival=True)
            if m is None:
                raise ValidationError(f"Couldn't read the {what} time. Try 9:30 or 2:15 pm.")
            setattr(ws, field, m)
    pick = {"grace": GRACES, "lock_days": list(rules.LOCKS), "h12": [0, 1]}
    for field, allowed in pick.items():
        if field not in data:
            continue
        try:
            v = int(data[field])
        except (TypeError, ValueError):
            v = None
        if v not in allowed:
            raise ValidationError("Pick one of the options.")
        setattr(ws, field, bool(v) if field == "h12" else v)
    ws.save()
    return ws


# ---------- logo ----------

LOGO_SIDE = 256  # the longer side, in pixels
NOT_A_LOGO = "Choose a JPG, PNG or WebP picture under 5 MB."


def set_logo(actor, f):
    """The office's logo as a small PNG: its own shape and transparency kept, every tag dropped."""
    require_super(actor)
    im = pictures.load(f, NOT_A_LOGO)
    im.thumbnail((LOGO_SIDE, LOGO_SIDE), Image.Resampling.LANCZOS)
    im.info = {}
    out = BytesIO()
    im.save(out, "PNG", optimize=True)
    data = out.getvalue()
    Logo.objects.update_or_create(pk=1, defaults={"data": data})
    _logo_v(sha256(data).hexdigest()[:12])


def remove_logo(actor):
    require_super(actor)
    Logo.objects.all().delete()
    _logo_v("")


def _logo_v(v):
    ws = Workspace.get()
    ws.logo_v = v
    ws.save(update_fields=["logo_v"])


# ---------- leave ----------

def reviewer_choices(actor):
    """Who can be the leave reviewer: any active admin."""
    require_super(actor)
    return scope.admins()


def set_reviewer(actor, pk):
    """Requests waiting for review are always with whoever is the reviewer now, so they move with the role."""
    require_super(actor)
    person = reviewer_choices(actor).filter(pk=pk).first() if str(pk).isdigit() else None
    if person is None:
        raise ValidationError("Pick an active admin.")
    ws = Workspace.get()
    if ws.leave_reviewer_id == person.pk:
        return person
    ws.leave_reviewer = person
    ws.save(update_fields=["leave_reviewer"])
    Activity.objects.create(actor=actor, subject=person, kind=Activity.LEAVE, text="made {who} the leave reviewer")
    return person


def allowances(actor, year):
    """Each active person who logs work with their allowance for `year` (the default days where none is set). Admins read
    them; only the super admin changes them."""
    scope.require_allowances(actor)
    have = {a.user_id: a for a in Allowance.objects.filter(year=year)}
    d = Workspace.get().default_allowance
    return [(p, have.get(p.pk) or Allowance(user=p, year=year, **d)) for p in scope.loggers()]


BAD_ALLOWANCE = "Allowances are whole or half days, such as 10 or 7.5."


def _days(v):
    try:
        d = Decimal(str(v).strip() or "0")
    except InvalidOperation:
        raise ValidationError(BAD_ALLOWANCE)
    if not d.is_finite() or d < 0 or d > 366 or d % Decimal("0.5"):
        raise ValidationError(BAD_ALLOWANCE)
    return d.quantize(Decimal("0.1"))


def set_allowances(actor, year, data):
    """Saves every allowance in the form for `year`. Each change is in Activity, for the admins and the person."""
    require_super(actor)
    rows = allowances(actor, year)
    new = {}
    for p, a in rows:  # check them all before saving any
        new[p.pk] = {k: _days(data[f"a-{p.pk}-{k}"]) if f"a-{p.pk}-{k}" in data else getattr(a, k)
                     for k in ALLOWED_KINDS}
    with transaction.atomic():
        for p, a in rows:
            changed = [k for k in ALLOWED_KINDS if new[p.pk][k] != getattr(a, k)]
            if not changed:
                continue
            for k in changed:
                setattr(a, k, new[p.pk][k])
            a.save()
            said = ", ".join(f"{k} {fmt_days(new[p.pk][k])}" for k in changed)
            text = (f"set {{whose}} {changed[0]} allowance for {year} to {days_word(new[p.pk][changed[0]])}"
                    if len(changed) == 1 else f"set {{whose}} leave allowances for {year}: {said}")
            Activity.objects.create(actor=actor, subject=p, kind=Activity.LEAVE, text=text).notify.add(p)


def set_default_allowance(actor, data):
    """The days a year starts with for anyone whose own allowance isn't set. Their own, once set, stay. Whoever a
    change reaches this year or next (leave can be asked for both) is told, and it is in Activity."""
    require_super(actor)
    new = {k: _days(data.get(f"default_{k}", "")) for k in ALLOWED_KINDS}
    ws = Workspace.get()
    if new == ws.default_allowance:
        return
    for k, v in new.items():
        setattr(ws, f"default_{k}", v)
    years = (rules.today().year, rules.today().year + 1)
    own = set(Allowance.objects.filter(year__in=years).values_list("user_id", "year"))
    said = ", ".join(f"{k} {fmt_days(v)}" for k, v in new.items())
    with transaction.atomic():
        ws.save(update_fields=[f"default_{k}" for k in ALLOWED_KINDS])
        for p in scope.loggers():
            reached = " and ".join(str(y) for y in years if (p.pk, y) not in own)
            if reached:
                text = f"changed the default days, so {{whose}} leave allowance for {reached} is now {said}"
                Activity.objects.create(actor=actor, subject=p, kind=Activity.LEAVE, text=text).notify.add(p)


def year_of(v):
    """The allowance year asked for: this year unless a sensible one is given."""
    today = rules.today().year
    return int(v) if str(v).isdigit() and today - 5 <= int(v) <= today + 5 else today


# ---------- stationery ----------

def storekeeper_choices(actor):
    """Who can keep the stationery: anyone active."""
    require_super(actor)
    return User.objects.filter(is_active=True).order_by("name")


def set_stationery_roles(actor, storekeeper, approver):
    """Both roles at once, as they are never the same person. "" leaves a role empty, which turns requests off. Open
    work is always with whoever holds the role now, so it moves with it."""
    require_super(actor)

    def pick(choices, pk, error):
        if not pk:
            return None
        p = choices.filter(pk=pk).first() if str(pk).isdigit() else None
        if p is None:
            raise ValidationError(error)
        return p
    new = {"storekeeper": pick(storekeeper_choices(actor), storekeeper, "Pick an active person as the storekeeper."),
           "stationery_approver": pick(scope.admins(), approver, "Pick an active admin as the approver.")}
    if new["storekeeper"] and new["storekeeper"] == new["stationery_approver"]:
        raise ValidationError("The storekeeper and the approver must be two people.")
    ws = Workspace.get()
    said = {"storekeeper": "the storekeeper", "stationery_approver": "the stationery approver"}
    with transaction.atomic():
        for field, p in new.items():
            was = getattr(ws, f"{field}_id")
            setattr(ws, field, p)
            if p and p.pk != was:
                Activity.objects.create(actor=actor, subject=p, kind=Activity.STATIONERY,
                                        text=f"made {{who}} {said[field]}").notify.set([p] if p != actor else [])
        ws.save(update_fields=list(new))


def set_first_aider(actor, pk):
    """The one person who records incidents and first aid and sees every incident: anyone active, the storekeeper
    included. "" leaves it to the admins."""
    require_super(actor)
    p = None
    if pk:
        p = storekeeper_choices(actor).filter(pk=pk).first() if str(pk).isdigit() else None
        if p is None:
            raise ValidationError("Pick an active person as the first aider.")
    ws = Workspace.get()
    if ws.first_aider_id == getattr(p, "pk", None):
        return p
    ws.first_aider = p
    ws.save(update_fields=["first_aider"])
    if p:
        Activity.objects.create(actor=actor, subject=p, kind=Activity.SAFETY,
                                text="made {who} the first aider").notify.set([p] if p != actor else [])
    return p


def save_holiday(actor, day, name, *, swap=False, makeup="", holiday=None):
    """Adds a day off, or changes `holiday`. With `swap` the office works another day instead, the extra working day
    `makeup`, which may be set later (""). Returns it and a sentence naming the people on leave right around a newly
    set make-up day. Everyone who logs work is told about a swap, never about an ordinary holiday."""
    scope.require_calendar(actor)
    name = (name or "").strip()[:120]
    d = _date(day)
    if not name:
        raise ValidationError("Give the holiday a name.")
    if h := Holiday.objects.filter(day=d).exclude(pk=getattr(holiday, "pk", None)).first():
        raise ValidationError(f"{h.name} is already on that date.")
    moved = holiday is None or holiday.day != d
    if holiday and moved:
        _require_no_makeup(holiday)
    if (moved or swap) and ExtraDay.objects.filter(day=d).exists():
        raise ValidationError(f"{rules.long(d)} is an extra working day. Remove it first.")
    x, old = None, holiday.made_up if holiday else None
    if swap:
        # one already a swap stays editable when the office's weekend has changed since
        if (moved or not holiday.swap) and d.weekday() in Workspace.get().weekend_days:
            raise ValidationError(f"{rules.long(d)} is a weekend day already, so there is nothing to make up.")
        if (makeup or "").strip():
            m = _date(makeup)
            if m == d:
                raise ValidationError("The make-up day can't be the day off itself.")
            x = ExtraDay.objects.select_related("makes_up").filter(day=m).first()  # one entered on its own joins the swap
            if x and x.makes_up and x.makes_up != holiday:
                raise ValidationError(f"{rules.long(m)} already makes up for {rules.brief(x.makes_up.day)}.")
            if not (old and old == x):
                _require_off(m, holiday)
            x = x or ExtraDay(day=m, added_by=actor)
    before = _swap(holiday)
    with transaction.atomic():
        h = holiday or Holiday()
        h.day, h.name, h.swap = d, name, swap
        h.save()
        if old and old != x:
            old.delete()
        if x:
            x.makes_up = h
            x.save()
        h = Holiday.objects.get(pk=h.pk)
        after = _swap(h)
        _tell_swap(actor, before, after)
    return h, leave.around(x.day) if x and after[1] != (before and before[1]) else ""


def remove_holiday(actor, pk, only_makeup=False):
    """The day is a working day again, and the day worked instead of it, if any, is off again. With `only_makeup` the
    day off stays, with its make-up day to be set again."""
    scope.require_calendar(actor)
    h = get_object_or_404(Holiday, pk=pk)
    if not only_makeup:
        _require_no_makeup(h)
    x, before = h.made_up, _swap(h)
    with transaction.atomic():
        if x:
            x.delete()
        if only_makeup:
            h = Holiday.objects.get(pk=pk)
            _tell_swap(actor, before, _swap(h))
        else:
            h.delete()
            _tell_swap(actor, before, None)
    return h


def _swap(h):
    """(day off, make-up day or None) of a holiday the office works another day for, else None."""
    return (h.day, h.made_up.day if h.made_up else None) if h and h.swap else None


def _tell_swap(actor, before, after):
    """One Update to everyone who logs work saying what changed between two `_swap`s; none if nothing did, or if
    every day it is about has gone by and nobody was left waiting for a make-up day."""
    if before == after:
        return
    b, today = rules.brief, rules.today()
    works = lambda d: "worked" if d < today else "works"
    (was, wm), (off, m) = before or (None, None), after or (None, None)
    if after is None:
        text = (f"{b(was)} is no longer made up on another day" if Holiday.objects.filter(day=was).exists()
                else f"{b(was)} is not a day off any more")
        text += f", so {b(wm)} is off again." if wm else "."
    elif was == off and wm and m:
        text = f"The make-up day for {b(off)} moved from {b(wm)} to {b(m)}."
    elif was == off and wm:
        text = f"The office no longer works {b(wm)}. The make-up day for {b(off)} is not set yet."
    elif was == off:
        text = f"The office {works(m)} {b(m)} to make up for {b(off)}."
    else:
        text = f"{b(off)} is a day off. " + (f"The office {works(m)} {b(m)} instead." if m else "It will be made up on a day not set yet.")
        if was:
            text = f"The day off on {b(was)} changed: {text}" + (f" {b(wm)} is off again." if wm and wm != m else "")
    days = [d for d in (was, wm, off, m) if d]
    owed = any(s and s[1] is None for s in (before, after))
    if max(days) < today and not owed:
        return
    Activity.objects.create(actor=actor, subject=actor, kind=Activity.LEAVE, nameless=True, text=lit(text)
                            ).notify.set(scope.loggers().exclude(pk=actor.pk))


def _date(day):
    try:
        return date.fromisoformat(day or "")
    except ValueError:
        raise ValidationError("Pick a date.")


def _require_off(d, changing=None):
    """Only a weekend day or a holiday can be worked as an extra day. `changing`: the holiday being changed, whose
    old date no longer counts as one."""
    hs = Holiday.objects.filter(day=d).exclude(pk=getattr(changing, "pk", None))
    if d.weekday() not in Workspace.get().weekend_days and not hs.exists():
        raise ValidationError(f"{rules.long(d)} is already a working day.")
    if h := hs.filter(swap=True).first():
        raise ValidationError(f"{rules.long(d)} is a day off the office makes up for. Change {h.name} in Holidays instead.")


def _require_no_makeup(h):
    """A holiday worked to make up for another day off can't be moved or removed under it: its date would become an
    ordinary working day, and the other day off would no longer be made up."""
    x = ExtraDay.objects.select_related("makes_up").filter(day=h.day, makes_up__isnull=False).first()
    if x and h.day.weekday() not in Workspace.get().weekend_days:
        raise ValidationError(f"{h.name} is the make-up day for {rules.brief(x.makes_up.day)}. "
                              f"Change {x.makes_up.name} first.")


def add_extra_day(actor, day, note):
    """An extra working day on a weekend day or holiday. Returns it and a sentence naming the people on leave right
    around it ("" if nobody), as their leave is never stretched over it on its own."""
    scope.require_calendar(actor)
    d = _date(day)
    if ExtraDay.objects.filter(day=d).exists():
        raise ValidationError(f"{rules.long(d)} is already an extra working day.")
    _require_off(d)
    x = ExtraDay.objects.create(day=d, note=(note or "").strip()[:120], added_by=actor)
    return x, leave.around(d)


def remove_extra_day(actor, pk):
    """The day is off again. Entries and office times on it stay; nobody is absent on a day off. The day off it made
    up for, if any, needs a make-up day again."""
    scope.require_calendar(actor)
    x = get_object_or_404(ExtraDay.objects.select_related("makes_up"), pk=pk)
    if x.makes_up:
        remove_holiday(actor, x.makes_up.pk, only_makeup=True)
    else:
        x.delete()
    return x


def set_calendar_admin(actor, pk):
    """The one admin who may also set holidays and extra working days. "" leaves it to the super admin alone."""
    require_super(actor)
    p = None
    if pk:
        p = scope.admins().exclude(pk=actor.pk).filter(pk=pk).first() if str(pk).isdigit() else None
        if p is None:
            raise ValidationError("Pick an active admin.")
    ws = Workspace.get()
    if ws.calendar_admin_id == getattr(p, "pk", None):
        return p
    ws.calendar_admin = p
    ws.save(update_fields=["calendar_admin"])
    if p:
        Activity.objects.create(actor=actor, subject=p, kind=Activity.LEAVE,
                                text="let {who} set holidays and extra working days").notify.set([p])
    return p
