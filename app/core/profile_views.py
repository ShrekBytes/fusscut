"""Profile pages. Who may see or change what lives in core/scope.py and core/profile.py; these read forms and render."""
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.core.exceptions import ValidationError
import json

from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import pictures, profile, scope
from .htmx import form_again, go, sent_by_htmx
from .models import ACCENTS, PALETTES, SKINS
from .views import is_htmx, side_ctx

LABELS = {"name": "Name", "designation": "Designation", "email": "Email", "phone": "Phone"}


def rows(p, editing, typed):
    """One row per field: its value, and the inputs to show when it is the one being edited."""
    t = typed or {}
    vals = {"name": [("v", "Full name", p.name, "text", "name")],
            "designation": [("v", "Designation", p.designation, "text", "off")],
            "email": [("v", "Email", p.email, "email", "off")],
            "phone": [("v", "Phone number", p.phone, "tel", "tel")]}
    # inputs: (form name, label, value, input type, autocomplete)
    shown = {"name": p.name, "designation": p.designation, "email": p.email, "phone": p.phone}
    out = {}
    for f, inputs in vals.items():
        if f == editing:
            inputs = [(n, label, t.get(n, v), typ, ac) for n, label, v, typ, ac in inputs]
        out[f] = {"f": f, "label": LABELS[f], "shown": shown[f], "inputs": inputs, "editing": f == editing}
    return out


def page(request, person, status=200, editing=None, typed=None, err=None, photo_err=None):
    me = request.user
    can = scope.profile_fields(me, person)
    if editing not in can:
        editing = None
    r = rows(person, editing, typed)
    ctx = {"nav": "profile" if person == me else None, "p": person, "self": person == me, "can": can,
           "details": [r["name"], r["designation"], r["email"], r["phone"]],
           "err": err, "photo_err": photo_err, "accents": ACCENTS, "skins": SKINS, "palettes": PALETTES, **side_ctx(me)}
    return render(request, "profile.html", ctx, status=status)


def url(request, person):
    return "/profile/" if person == request.user else f"/profile/{person.pk}/"


def mine(request):
    return page(request, request.user, editing=request.GET.get("edit"))


def person(request, pk):
    return page(request, scope.profile(request.user, pk), editing=request.GET.get("edit"))


def row(request, p, field, editing=False, typed=None, err=None, oob=False):
    """One row swapped in place by htmx. After Save or Cancel the pencil takes focus again."""
    ctx = {"r": rows(p, field if editing else None, typed)[field], "p": p, "self": p == request.user,
           "can": scope.profile_fields(request.user, p), "err": err, "refocus": not editing, "oob": oob}
    return render(request, "partials/profile_swap.html", ctx)


def field(request, pk, field):
    """GET: the row, or with ?edit=1 its field. POST: save it."""
    p = scope.profile(request.user, pk)
    if field not in LABELS:
        raise Http404
    if request.method == "POST":
        return save(request, p, field)
    editing = bool(request.GET.get("edit"))
    if editing:
        scope.require_profile_field(request.user, p, field)
    if not is_htmx(request):
        return redirect(url(request, p) + (f"?edit={field}" if editing else ""))
    return row(request, p, field, editing=editing)


def save(request, p, field):
    v = request.POST.get("v", "")
    try:
        profile.edit(request.user, p, field, v)
    except ValidationError as e:
        p.refresh_from_db()
        typed, err = {"v": v}, e.messages[0]
        if is_htmx(request):  # 200: htmx swaps only 2xx answers
            return row(request, p, field, editing=True, typed=typed, err=err)
        return page(request, p, status=400, editing=field, typed=typed, err=err)
    if not is_htmx(request):
        messages.success(request, "Saved")
        return redirect(url(request, p))
    if p == request.user:
        request.user.refresh_from_db()  # the sidebar shows the new name
    resp = row(request, p, field, oob=field in ("name", "designation"))  # the heading shows both
    resp["HX-Trigger"] = json.dumps({"toast": {"msg": "Saved"}})
    return resp


@require_POST
def accent(request):
    """Saved as soon as a colour is picked (the page recolours itself); without script, from the Save button."""
    try:
        profile.set_accent(request.user, request.user, request.POST.get("accent", ""))
    except ValidationError as e:
        return HttpResponse(e.messages[0], status=400)
    if is_htmx(request):
        resp = HttpResponse(status=204)
        resp["HX-Trigger"] = json.dumps({"toast": {"msg": "Saved"}})
        return resp
    messages.success(request, "Saved")
    return redirect("/profile/")


@require_POST
def skin(request):
    """Saved as soon as a look is picked, like the accent; the answer names the accent that goes with it."""
    try:
        profile.set_skin(request.user, request.user, request.POST.get("skin", ""))
    except ValidationError as e:
        return HttpResponse(e.messages[0], status=400)
    if is_htmx(request):
        resp = HttpResponse(status=204)
        resp["HX-Trigger"] = json.dumps({"toast": {"msg": "Saved"}, "accent": {"v": request.user.look_accent}})
        return resp
    messages.success(request, "Saved")
    return redirect("/profile/")


@require_POST
def palette(request):
    """Saved as soon as a colour set is picked, like the accent."""
    try:
        profile.set_palette(request.user, request.user, request.POST.get("palette", ""))
    except ValidationError as e:
        return HttpResponse(e.messages[0], status=400)
    if is_htmx(request):
        resp = HttpResponse(status=204)
        resp["HX-Trigger"] = json.dumps({"toast": {"msg": "Saved"}})
        return resp
    messages.success(request, "Saved")
    return redirect("/profile/")


@require_POST
def photo_upload(request):
    me = request.user
    try:
        if pictures.too_big(request):
            raise ValidationError(profile.NOT_A_PHOTO)
        profile.set_photo(me, me, request.FILES.get("photo"))
    except ValidationError as e:
        return page(request, me, status=400, photo_err=e.messages[0])
    messages.success(request, "Photo updated")
    return redirect("/profile/")


@require_POST
def photo_remove(request):
    profile.remove_photo(request.user, request.user)
    messages.success(request, "Photo removed")
    return redirect("/profile/")


def photo(request, pk):
    """Only to signed-in people allowed to see the profile; everyone else gets not found."""
    # not cached (core.middleware.NoStore), so a shared computer keeps no photos after signing out
    return HttpResponse(scope.photo(request.user, pk), content_type="image/jpeg")


class ChangePasswordForm(PasswordChangeForm):
    error_messages = {**PasswordChangeForm.error_messages,
                      "password_incorrect": "That isn't your current password. Try again."}


def password(request):
    """Current password, then the new one twice. You stay signed in here; other sessions end."""
    form = ChangePasswordForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        update_session_auth_hash(request, form.save())
        messages.success(request, "Password changed")
        return go(request, "/profile/")
    if form.errors and sent_by_htmx(request):
        return form_again(request, "partials/password_form.html", {"form": form})
    return render(request, "password.html", {"nav": "profile", "form": form, **side_ctx(request.user)},
                  status=400 if form.errors else 200)
