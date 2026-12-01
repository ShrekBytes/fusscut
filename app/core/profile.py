"""Profile changes. Each person changes their own name, phone, emergency contact, photo and password; only the
super admin changes email (the sign-in) and designation, anyone's including their own.

Every action takes the person acting first; core/scope.py raises Http404 for a change they may not make.
"""
import re
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db.models import F
from PIL import Image, ImageOps

from . import scope, workspace
from .models import Photo

PHONE = re.compile(r"^\+?[\d\s().-]{4,30}$")  # any country: digits, spaces, ( ) . - and a leading +


def clean_phone(v):
    v = (v or "").strip()
    if v and (not PHONE.match(v) or not 4 <= len(re.sub(r"\D", "", v)) <= 20):
        raise ValidationError("Couldn't read that phone number. Use digits, with + and the country code if needed.")
    return v


def edit(actor, person, field, v, v2=""):
    """Saves one field. `v2` is the emergency contact's phone."""
    scope.require_profile_field(actor, person, field)
    v = (v or "").strip()
    if field == "name":
        if not v:
            raise ValidationError("Add your name.")
        person.name = v[:120]
        person.save(update_fields=["name"])
    elif field == "phone":
        person.phone = clean_phone(v)
        person.save(update_fields=["phone"])
    elif field == "emergency":
        phone = clean_phone(v2)
        if bool(v) != bool(phone):
            raise ValidationError("Add both a name and a phone number, or clear both to remove the contact.")
        person.emergency_name, person.emergency_phone = v[:120], phone
        person.save(update_fields=["emergency_name", "emergency_phone"])
    elif field == "email":
        workspace.edit_details(actor, person, email=v, designation=person.designation)
    else:
        workspace.edit_details(actor, person, email=person.email, designation=v[:120])


# ---------- photo ----------

PHOTO_MAX = 5 * 1024 * 1024
PHOTO_SIDE = 256
PHOTO_PIXELS = 40_000_000  # refuse anything bigger before decoding it
NOT_A_PHOTO = "Choose a JPG, PNG or WebP picture under 5 MB."


def reencode(f):
    """The upload as a small square JPEG. Only pixels survive: camera, location and every other tag are dropped."""
    if f is None or f.size > PHOTO_MAX:
        raise ValidationError(NOT_A_PHOTO)
    try:
        with Image.open(f) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > PHOTO_PIXELS:
                raise ValidationError(NOT_A_PHOTO)
            im.load()
            im = ImageOps.exif_transpose(im)  # keep the way the phone held it, then forget the tags
            im = im.convert("RGBA")
            flat = Image.new("RGB", im.size, (255, 255, 255))
            flat.paste(im, mask=im.getchannel("A"))
            side = min(PHOTO_SIDE, *flat.size)
            square = ImageOps.fit(flat, (side, side), Image.Resampling.LANCZOS)
            out = BytesIO()
            square.save(out, "JPEG", quality=85, optimize=True)
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError(NOT_A_PHOTO)
    return out.getvalue()


def set_photo(actor, person, f):
    scope.require_own_profile(actor, person)
    data = reencode(f)
    Photo.objects.update_or_create(user=person, defaults={"data": data})
    person.photo_v = F("photo_v") + 1
    person.save(update_fields=["photo_v"])
    person.refresh_from_db(fields=["photo_v"])


def remove_photo(actor, person):
    scope.require_own_profile(actor, person)
    Photo.objects.filter(user=person).delete()
    person.photo_v = 0
    person.save(update_fields=["photo_v"])
