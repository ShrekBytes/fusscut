from django.http import HttpResponse
from django.shortcuts import redirect

from . import rules
from .models import Workspace

OPEN = ("/set-password/", "/sign-out/", "/static/")


class FirstPassword:
    """Someone signed in with a temporary password does nothing else until they choose their own."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        u = request.user
        if u.is_authenticated and u.must_change_password and not request.path.startswith(OPEN):
            if request.headers.get("HX-Request"):
                resp = HttpResponse(status=204)
                resp["HX-Redirect"] = "/set-password/"
                return resp
            return redirect("set_password")
        return self.get_response(request)


class TimeFormat:
    """Every time on the page follows the Workspace 12/24-hour setting as it is now."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = rules.H12.set(Workspace.get().h12)
        try:
            return self.get_response(request)
        finally:
            rules.H12.reset(token)


def h12(request):
    """Template context: the time format, for the client-side time picker."""
    return {"h12": rules.H12.get()}
