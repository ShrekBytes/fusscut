"""Uploaded pictures (profile photos, the office logo). Only pixels survive: the caller re-encodes what comes
back, so camera, location and every other tag are dropped."""
from base64 import b64encode
from io import BytesIO

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse anything bigger before decoding it


def load(f, error):
    """A JPEG, PNG or WebP upload as an upright RGBA image, or ValidationError(error)."""
    if f is None or f.size > MAX_BYTES:
        raise ValidationError(error)
    try:
        with Image.open(f) as im:
            if im.format not in ("JPEG", "PNG", "WEBP") or im.width * im.height > MAX_PIXELS:
                raise ValidationError(error)
            im.load()
            im = ImageOps.exif_transpose(im)  # keep the way the phone held it
            return im.convert("RGBA")
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError(error)


def too_big(request):
    """A body far over the limit is refused before it is read into memory or a temporary file."""
    return int(request.META.get("CONTENT_LENGTH") or 0) > MAX_BYTES + 64 * 1024


def data_uri(png, box):
    """A PNG shrunk to fit `box`, as an address that holds the picture itself."""
    with Image.open(BytesIO(png)) as im:
        im.thumbnail(box, Image.Resampling.LANCZOS)
        out = BytesIO()
        im.save(out, "PNG", optimize=True)
    return "data:image/png;base64," + b64encode(out.getvalue()).decode()
