"""Workspace pages. Every rule lives in core/workspace.py; these only read the form and render."""
from decimal import Decimal
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_not_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import leave, pictures, rules, scope, workspace
from .htmx import form_again, go, sent_by_htmx
from .models import ALLOWED_KINDS, Workspace
from .views import side_ctx

TABS = {"people": ("/workspace/", "People"), "leave": ("/workspace/leave/", "Leave"),
        "office": ("/workspace/office/", "Office"), "stationery": ("/workspace/stationery/", "Stationery and safety"),
        "data": ("/workspace/data/", "Data")}
ADMIN_TABS = ("people", "leave")  # read only; the rest is the super admin's


def show(request, template, ctx, status=200):
    """Any Workspace page, with the sidebar's counts."""
    return render(request, template, {"nav": "workspace", **side_ctx(request.user), **ctx}, status=status)


def page(request, sec, status=200, **extra):
    """One tab of Workspace. A refused change shows its own tab again, with the reason."""
    me = request.user
    (workspace.require_admin if sec in ADMIN_TABS else workspace.require_super)(me)
    ctx = {"sec": sec, "tab": TABS[sec][0],
           "tabs": [(url, label, 0) for k, (url, label) in TABS.items() if me.is_super_admin or k in ADMIN_TABS]}
    read = {"people": people_ctx, "leave": leave_ctx, "office": office_ctx, "stationery": stationery_ctx}.get(sec)
    return show(request, "workspace.html", ctx | (read(request) if read else {}) | extra, status=status)


def people_ctx(request):
    ppl = workspace.people(request.user)
    return {"people": ppl, "active_count": sum(p.is_active for p in ppl), "newp": {"logs_work": True}}


def leave_ctx(request):
    me = request.user
    year = workspace.year_of(request.GET.get("year") or request.POST.get("year"))
    typed = request.POST  # a refused change keeps what was typed
    rows = [{"p": p, "vals": [{"kind": k, "name": f"a-{p.pk}-{k}", "days": getattr(a, k),
                               "typed": typed.get(f"a-{p.pk}-{k}", f"{Decimal(getattr(a, k)).normalize():f}")}
                              for k in ALLOWED_KINDS]} for p, a in workspace.allowances(me, year)]
    ctx = {"lv": {"year": year, "default": [{"kind": k, "name": f"default_{k}", "typed": typed.get(f"default_{k}", f"{Decimal(v).normalize():f}")}
                                          for k, v in Workspace.get().default_allowance.items()], "rows": rows, "reviewer": leave.reviewer(),
                  "prev": year - 1 if year - 1 >= workspace.year_of(None) - 5 else None,
                  "next": year + 1 if year + 1 <= workspace.year_of(None) + 5 else None}}
    if me.is_super_admin:
        ctx |= {"reviewers": workspace.reviewer_choices(me), "cal_admin": scope.calendar_admin(),
                "cal_admins": scope.admins().exclude(pk=me.pk)}
    if scope.may_set_calendar(me):
        days = request.GET.get("days") or request.POST.get("days")
        hs, xs = workspace.holidays(me), workspace.extra_days(me)
        ctx |= {"n_holidays": len(hs), "holidays": workspace.in_groups(hs, workspace.is_owed),
                "n_extras": len(xs), "extras": workspace.in_groups(xs),
                "this_year": rules.today().year, "days_tab": "extra" if days == "extra" else "holidays"}
    return ctx


def office_ctx(request):
    ws = workspace.settings(request.user)
    return {
        "ws": ws,
        "graces": [(m, f"{m} minutes" if m else "No grace") for m in workspace.GRACES],
        "locks": list(rules.LOCKS.items()),
        "zones": workspace.time_zones(),
        "days": [((ws.week_start + i) % 7, rules.WS[(ws.week_start + i) % 7]) for i in range(7)],
        "weekdays": list(enumerate(rules.WD)),
        "weekend": ws.weekend_days,
    }


def stationery_ctx(request):
    return {"st": {"keeper": getattr(scope.storekeeper(), "pk", None),
                   "approver": getattr(scope.stationery_approver(), "pk", None),
                   "aider": getattr(scope.first_aider(), "pk", None)},
            "keepers": workspace.storekeeper_choices(request.user),
            "reviewers": workspace.reviewer_choices(request.user)}


def index(request, sec="people"):
    return page(request, sec)


def to_leave(request, days=None):
    """Back to the Leave tab, on the year and the list of days that were open."""
    year = request.POST.get("year")
    q = ([f"year={workspace.year_of(year)}"] if year else []) + (["days=extra"] if days == "extra" else [])
    return redirect("/workspace/leave/" + ("?" + "&".join(q) if q else ""))


def person_new(request):
    workspace.require_super(request.user)
    form = {"logs_work": True}
    if request.method == "POST":
        p = request.POST
        form = {"name": p.get("name", ""), "email": p.get("email", ""), "designation": p.get("designation", ""),
                "logs_work": bool(p.get("logs_work"))}
        try:
            person, pw = workspace.add_person(request.user, **form)
        except ValidationError as e:
            if sent_by_htmx(request):
                return form_again(request, "partials/person_form.html", {"f": form, "err": e.messages[0]})
            return show(request, "person_new.html", {"f": form, "err": e.messages[0]}, status=400)
        return temp_password_page(request, person, pw, added=True)
    return show(request, "person_new.html", {"f": form})


def temp_password_page(request, person, pw, added=False):
    """Shown once, straight from the POST: the password is never stored or put in a URL."""
    inside = sent_by_htmx(request)  # from the Add person dialog: only the page's content changes
    resp = show(request, "partials/temp_password.html" if inside else "temp_password.html",
                {"person": person, "pw": pw, "added": added})
    if inside:
        resp["HX-Retarget"], resp["HX-Reswap"] = "#main", "innerHTML show:window:top"
    resp["Cache-Control"] = "no-store"
    return resp


def person_page(request, pk, status=200, **extra):
    p = workspace.person(request.user, pk)
    return show(request, "person.html", {"p": p, **extra}, status=status)


def person_details(request, pk):
    if request.method != "POST":
        return person_page(request, pk)
    p = workspace.person(request.user, pk)
    email, designation = request.POST.get("email", ""), request.POST.get("designation", "")
    try:
        workspace.edit_details(request.user, p, email=email, designation=designation)
    except ValidationError as e:
        return person_page(request, pk, status=400, err=e.messages[0], f={"email": email, "designation": designation})
    return done(request, p, "Details saved")


def back(request):
    """Deactivate and Reactivate on the Workspace's People rows return there; from a person's page, to it."""
    return "/workspace/" if request.POST.get("from") == "workspace" else None


def done(request, p, msg, to=None):
    messages.success(request, msg)
    return redirect(to or f"/workspace/people/{p.pk}/")


def action(fn):
    """A POST that changes one person; a refused change re-shows their page with the reason."""
    @require_POST
    @wraps(fn)
    def inner(request, pk):
        p = workspace.person(request.user, pk)
        try:
            return fn(request, p)
        except ValidationError as e:
            return person_page(request, pk, status=400, err=e.messages[0])
    return inner


@action
def reset_password(request, p):
    return temp_password_page(request, p, workspace.reset_password(request.user, p))


@action
def deactivate(request, p):
    workspace.set_active(request.user, p, False)
    return done(request, p, f"{p.name} is deactivated", to=back(request))


@action
def reactivate(request, p):
    workspace.set_active(request.user, p, True)
    return done(request, p, f"{p.name} is active again", to=back(request))


@action
def role(request, p):
    admin = request.POST.get("admin") == "1"
    workspace.set_admin(request.user, p, admin)
    return done(request, p, f"{p.name} is now an admin" if admin else f"{p.name} is no longer an admin")


@action
def logs_work(request, p):
    on = request.POST.get("on") == "1"
    workspace.set_logs_work(request.user, p, on)
    return done(request, p, f"{p.name} logs work" if on else f"{p.name} no longer logs work")


@action
def hand_over(request, p):
    workspace.hand_over(request.user, p)
    return done(request, p, f"{p.name} is now the super admin", to="/")


@require_POST
def settings(request):
    try:
        workspace.save_settings(request.user, request.POST)
    except ValidationError as e:
        return page(request, "office", status=400, err=e.messages[0])
    messages.success(request, "Settings saved")
    return redirect("/workspace/office/")


@require_POST
def logo_upload(request):
    workspace.require_super(request.user)
    try:
        if pictures.too_big(request):
            raise ValidationError(workspace.NOT_A_LOGO)
        workspace.set_logo(request.user, request.FILES.get("logo"))
    except ValidationError as e:
        return page(request, "office", status=400, err=e.messages[0])
    messages.success(request, "Logo updated")
    return redirect("/workspace/office/")


@require_POST
def logo_remove(request):
    workspace.remove_logo(request.user)
    messages.success(request, "Logo removed")
    return redirect("/workspace/office/")


@login_not_required
def logo(request):
    resp = HttpResponse(scope.logo(), content_type="image/png")
    resp["Cache-Control"] = "public, max-age=31536000, immutable"  # a new logo has a new address
    return resp


def day_form(request, template, ctx, status=200):
    """Add or change a holiday, or remove a swap: alone for the dialog, or on a page of its own."""
    if sent_by_htmx(request):
        return form_again(request, template, ctx)
    return show(request, "workspace_form.html", {"form": template, **ctx}, status=status)


def holiday_form(request, pk=None):
    """The form for a new day off or, with `pk`, one already there."""
    me = request.user
    scope.require_calendar(me)
    h = workspace.holiday(me, pk) if pk else None
    x = h.made_up if h else None
    year = request.POST.get("year") or request.GET.get("year") or ""
    back = "/workspace/leave/" + (f"?year={workspace.year_of(year)}" if year else "")
    f = {"day": h.day.isoformat() if h else "", "name": h.name if h else "", "swap": bool(h and h.swap),
         "makeup": x.day.isoformat() if x else ""}
    ctx = {"title": "Edit holiday" if h else "Add holiday", "h": h, "f": f, "was": x and x.day,
           "action": f"/workspace/holidays/{pk}/" if h else "/workspace/holidays/", "year": year, "back": back}
    if request.method != "POST":
        return day_form(request, "partials/holiday_form.html", ctx)
    p = request.POST
    f = {"day": p.get("day", ""), "name": p.get("name", ""), "swap": p.get("swap") == "1", "makeup": p.get("makeup", "")}
    try:
        saved, around = workspace.save_holiday(me, f["day"], f["name"], swap=f["swap"], makeup=f["makeup"], holiday=h)
    except ValidationError as e:
        return day_form(request, "partials/holiday_form.html", ctx | {"f": f, "err": e.messages[0]}, status=400)
    messages.success(request, f"{saved.name} {'saved' if h else 'added'}" + (f". {around}" if around else ""))
    return go(request, back)


def holiday_delete(request, pk):
    """Asks first about a day off that has a make-up day: both, or only that one."""
    h = workspace.holiday(request.user, pk)
    if request.method != "POST":
        year, days = request.GET.get("year", ""), "extra" if request.GET.get("days") == "extra" else ""
        return day_form(request, "partials/holiday_remove.html",
                        {"title": f"Remove {h.name}?", "h": h, "x": h.made_up, "year": year, "days": days,
                         "back": "/workspace/leave/" + (f"?year={workspace.year_of(year)}" if year else "")})
    only = request.POST.get("only") == "makeup" and h.swap
    try:
        workspace.remove_holiday(request.user, pk, only_makeup=only)
        messages.success(request, f"{h.name} needs a make-up day again" if only else f"{h.name} removed")
    except ValidationError as e:
        messages.error(request, e.messages[0])
    return to_leave(request, request.POST.get("days"))


@require_POST
def extra_add(request):
    day, note = request.POST.get("day", ""), request.POST.get("note", "")
    try:
        x, around = workspace.add_extra_day(request.user, day, note)
    except ValidationError as e:
        return page(request, "leave", status=400, xd={"day": day, "note": note, "err": e.messages[0]})
    messages.success(request, f"{rules.long(x.day)} is an extra working day" + (f". {around}" if around else ""))
    return to_leave(request, "extra")


@require_POST
def extra_delete(request, pk):
    x = workspace.remove_extra_day(request.user, pk)
    messages.success(request, f"{rules.long(x.day)} is a day off again")
    return to_leave(request, "extra")


@require_POST
def calendar_admin(request):
    try:
        p = workspace.set_calendar_admin(request.user, request.POST.get("calendar_admin", ""))
    except ValidationError as e:
        return page(request, "leave", status=400, lv_err=e.messages[0])
    messages.success(request, f"{p.name} can set holidays and extra working days" if p
                     else "Only you set holidays and extra working days")
    return to_leave(request)


@require_POST
def leave_reviewer(request):
    try:
        p = workspace.set_reviewer(request.user, request.POST.get("reviewer", ""))
    except ValidationError as e:
        return page(request, "leave", status=400, lv_err=e.messages[0])
    messages.success(request, f"{p.name} reviews leave requests")
    return to_leave(request)


def stationery(request):
    if request.method != "POST":
        return page(request, "stationery")
    k, a, f = (request.POST.get(n, "") for n in ("storekeeper", "approver", "first_aider"))
    try:
        with transaction.atomic():
            workspace.set_stationery_roles(request.user, k, a)
            workspace.set_first_aider(request.user, f)
    except ValidationError as e:
        as_pk = lambda v: int(v) if v.isdigit() else None
        return page(request, "stationery", status=400, st={"keeper": as_pk(k), "approver": as_pk(a), "aider": as_pk(f),
                                                            "err": e.messages[0]})
    messages.success(request, "Stationery and safety saved")
    return redirect("/workspace/stationery/")


@require_POST
def leave_default(request):
    workspace.require_super(request.user)
    try:
        workspace.set_default_allowance(request.user, request.POST)
    except ValidationError as e:
        return page(request, "leave", status=400, lv_err=e.messages[0])
    messages.success(request, "Default allowance saved")
    return to_leave(request)


@require_POST
def leave_allowances(request):
    workspace.require_super(request.user)
    year = workspace.year_of(request.POST.get("year"))
    try:
        workspace.set_allowances(request.user, year, request.POST)
    except ValidationError as e:
        return page(request, "leave", status=400, lv_err=e.messages[0])
    messages.success(request, f"Allowances for {year} saved")
    return to_leave(request)
