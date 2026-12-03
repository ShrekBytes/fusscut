"""What a form inside a dialog needs from the server when htmx sends it: a mistake comes back as the form
alone, so the dialog stays open, and success moves the whole page on."""
from django.http import HttpResponse
from django.shortcuts import redirect, render


def sent_by_htmx(request):
    return request.headers.get("HX-Request") == "true"


def form_again(request, template, ctx):
    return render(request, template, {**ctx, "dialog": True, "bare": True})


def go(request, url):
    if not sent_by_htmx(request):
        return redirect(url)
    resp = HttpResponse(status=204)
    resp["HX-Redirect"] = url
    return resp
