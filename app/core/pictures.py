"""Uploaded pictures (profile photos, the office logo, pictures sent with a leave request). Only pixels survive: the caller re-encodes what comes
back, so camera, location and every other tag are dropped."""
from base64 import b64encode
from io import BytesIO

from django.core.exceptions import ValidationError
from PIL import Image, ImageOps

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse anything bigger before decoding it
FILE_SIDE = 2000  # the longer side of a picture sent as a file: a photographed page stays readable


def _open(f, error):
    """A JPEG, PNG or WebP upload as an upright image and its format, or ValidationError(error)."""
    if f is None or f.size > MAX_BYTES:
        raise ValidationError(error)
    try:
        with Image.open(f) as im:
            fmt = im.format
            if fmt not in ("JPEG", "PNG", "WEBP") or im.width * im.height > MAX_PIXELS:
                raise ValidationError(error)
            im.load()
            return ImageOps.exif_transpose(im), fmt  # keep the way the phone held it
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError(error)


def load(f, error):
    """A JPEG, PNG or WebP upload as an upright RGBA image, or ValidationError(error)."""
    return _open(f, error)[0].convert("RGBA")


def reencode(f, error):
    """A picture sent as a file (a leave request's), shrunk to FILE_SIDE if larger, with only its pixels kept:
    (bytes, content type, extension). PNGs stay PNG (screenshots, transparency); JPEG and WebP become JPEG."""
    im, fmt = _open(f, error)
    out = BytesIO()
    if fmt == "PNG":
        im = im.convert("RGBA" if "A" in im.getbands() or "transparency" in im.info else "RGB")
        im.thumbnail((FILE_SIDE, FILE_SIDE), Image.Resampling.LANCZOS)
        im.info = {}
        im.save(out, "PNG", optimize=True)
        return out.getvalue(), "image/png", ".png"
    if "A" in im.getbands():
        flat = Image.new("RGB", im.size, "white")
        flat.paste(im, mask=im.getchannel("A"))
        im = flat
    im = im.convert("RGB")
    im.thumbnail((FILE_SIDE, FILE_SIDE), Image.Resampling.LANCZOS)
    im.info = {}
    im.save(out, "JPEG", quality=88, optimize=True)
    return out.getvalue(), "image/jpeg", ".jpg"


def too_big(request, files=1):
    """A body far over the limit (`files` uploads of at most MAX_BYTES) is refused before it is read into memory or
    a temporary file."""
    return int(request.META.get("CONTENT_LENGTH") or 0) > files * MAX_BYTES + 64 * 1024


def data_uri(picture, box, fmt="PNG"):
    """A stored picture shrunk to fit `box`, as an address that holds the picture itself."""
    with Image.open(BytesIO(picture)) as im:
        im.thumbnail(box, Image.Resampling.LANCZOS)
        out = BytesIO()
        im.save(out, fmt, optimize=True, **({"quality": 88} if fmt == "JPEG" else {}))
    return f"data:image/{fmt.lower()};base64," + b64encode(out.getvalue()).decode()
