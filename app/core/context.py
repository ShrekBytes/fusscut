from . import rules


def h12(request):
    """The Workspace time format and time zone, for the client-side time picker, and the office's name."""
    name = getattr(request, "office_name", "")
    return {"h12": rules.H12.get(), "tz": rules.office().tz.key, "office_name": name, "brand": name or "Office Portal"}
