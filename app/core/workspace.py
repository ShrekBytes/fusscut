"""Workspace: the super admin's people, roles and office settings.

Every action takes the person acting first and raises Http404 for anyone but the super admin, so the
Workspace is indistinguishable from a page that does not exist. Views call these and nothing else.
"""
import secrets
from datetime import date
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

from . import pictures, rules
from .scope import require_admin, require_super_admin as require_super
from .models import AVATARS, Holiday, Logo, User, Workspace


def people(actor):
    """The super admin: everyone, deactivated people last. Other admins: the active people, read only."""
    require_admin(actor)
    if actor.is_super_admin:
        return User.objects.order_by("-is_active", "name")
    return User.objects.filter(is_active=True).order_by("name")


def holidays(actor):
    require_super(actor)
    return Holiday.objects.order_by("day")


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
    if "office_start" in data:  # typed or picked: any minute, as offices and shifts start at all times
        start = rules.parse_t(data["office_start"], arrival=True)
        if start is None:
            raise ValidationError("Couldn't read the start time. Try 9:30 or 2:15 pm.")
        ws.office_start = start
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


def add_holiday(actor, day, name):
    require_super(actor)
    name = (name or "").strip()
    try:
        d = date.fromisoformat(day or "")
    except ValueError:
        raise ValidationError("Pick a date.")
    if not name:
        raise ValidationError("Give the holiday a name.")
    if h := Holiday.objects.filter(day=d).first():
        raise ValidationError(f"{h.name} is already on that date.")
    return Holiday.objects.create(day=d, name=name[:120])


def remove_holiday(actor, pk):
    require_super(actor)
    h = get_object_or_404(Holiday, pk=pk)
    h.delete()
    return h
