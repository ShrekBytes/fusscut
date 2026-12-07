"""Profile changes. Each person changes their own name, phone, photo and password; only the
super admin changes email (the sign-in) and designation, anyone's including their own.

Every action takes the person acting first; core/scope.py raises Http404 for a change they may not make.
"""
import re
from io import BytesIO

from django.core.exceptions import ValidationError
from django.db.models import F
from PIL import Image, ImageOps

from . import pictures, scope, workspace
from .models import ACCENTS, PALETTES, SKINS, Photo

PHONE = re.compile(r"^\+?[\d\s().-]{4,30}$")  # any country: digits, spaces, ( ) . - and a leading +


def clean_phone(v):
    v = (v or "").strip()
    if v and (not PHONE.match(v) or not 4 <= len(re.sub(r"\D", "", v)) <= 20):
        raise ValidationError("Couldn't read that phone number. Use digits, with + and the country code if needed.")
    return v


def edit(actor, person, field, v):
    """Saves one field."""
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
    elif field == "email":
        workspace.edit_details(actor, person, email=v, designation=person.designation)
    else:
        workspace.edit_details(actor, person, email=person.email, designation=v[:120])


def set_accent(actor, person, v):
    """The colour of buttons, links and selections, on their own screens and in the skin they use now."""
    scope.require_own_profile(actor, person)
    if v not in dict(ACCENTS):
        raise ValidationError("Pick one of the colours.")
    setattr(person, person.accent_field, v)
    person.save(update_fields=[person.accent_field])


def set_skin(actor, person, v):
    """The look of the whole app, on their own screens."""
    scope.require_own_profile(actor, person)
    if v not in dict(SKINS):
        raise ValidationError("Pick one of the looks.")
    person.skin = v
    person.save(update_fields=["skin"])


def set_palette(actor, person, v):
    """The Colourful skin's colours, on their own screens."""
    scope.require_own_profile(actor, person)
    if v not in dict(PALETTES):
        raise ValidationError("Pick one of the colour sets.")
    person.palette = v
    person.save(update_fields=["palette"])


# ---------- photo ----------

PHOTO_SIDE = 256
NOT_A_PHOTO = "Choose a JPG, PNG or WebP picture under 5 MB."


def reencode(f):
    """The upload as a small square JPEG."""
    im = pictures.load(f, NOT_A_PHOTO)
    flat = Image.new("RGB", im.size, (255, 255, 255))
    flat.paste(im, mask=im.getchannel("A"))
    side = min(PHOTO_SIDE, *flat.size)
    square = ImageOps.fit(flat, (side, side), Image.Resampling.LANCZOS)
    out = BytesIO()
    square.save(out, "JPEG", quality=85, optimize=True)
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
