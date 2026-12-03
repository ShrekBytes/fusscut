from urllib.parse import urlencode, urlsplit

from django.contrib.auth.middleware import LoginRequiredMiddleware
from django.http import HttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from django.utils.cache import add_never_cache_headers

from . import rules
from .models import Workspace

OPEN = ("/set-password/", "/sign-out/", "/static/", "/logo/")


class SignInRequired(LoginRequiredMiddleware):
    """Signed out in the middle of a page (the session ran out, or they signed out in another tab): an in-page
    request moves the whole page to sign-in, never putting the sign-in page inside the app."""

    def handle_no_permission(self, request, view_func):
        h = request.headers
        # Back and forward (history restore) takes the ordinary redirect: htmx ignores HX-Redirect there
        if not h.get("HX-Request") or h.get("HX-History-Restore-Request"):
            return super().handle_no_permission(request, view_func)
        page = urlsplit(h.get("HX-Current-URL", ""))
        back = page.path + (f"?{page.query}" if page.query else "")
        resp = HttpResponse(status=204)
        resp["HX-Redirect"] = reverse("login") + (f"?{urlencode({'next': back}, safe='/')}" if back else "")
        return resp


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


class OfficeSettings:
    """Every page follows the office's Workspace settings as they are now: its time zone, weekend, first day
    of the week and 12/24-hour time."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        ws = Workspace.get()
        office = ws.office()
        h12, cal = rules.H12.set(ws.h12), rules.OFFICE.set(office)
        request.office_name, request.office_logo = ws.office_name, ws.logo_v
        timezone.activate(office.tz)
        try:
            return self.get_response(request)
        finally:
            timezone.deactivate()
            rules.OFFICE.reset(cal)
            rules.H12.reset(h12)



class NoStore:
    """Pages for a signed-in person are never stored by the browser or anything between: after signing out,
    Back can't bring back what the last person saw. A response that sets its own Cache-Control keeps it."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        signed_in = request.user.is_authenticated  # before the view: signing out ends it
        resp = self.get_response(request)
        if signed_in and not resp.has_header("Cache-Control"):
            add_never_cache_headers(resp)
        return resp
