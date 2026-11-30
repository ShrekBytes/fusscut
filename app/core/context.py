from . import rules


def h12(request):
    """The Workspace time format, for the client-side time picker."""
    return {"h12": rules.H12.get()}
