"""Safety: the First-aid box, Report and Incidents. First-aid items are stationery items (core/stationery.py keeps
them); everyone sees what is in the box, how many and its date. Only those who read stock (scope.may_read_stock) see
what needs attention: low at, Low and Due, the next check, and the way to the item in Stock.

Incidents' rules are in core/incidents.py, and who sees which one in core/scope.py. These views only read the form and
render."""
from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import excel, incidents, rules, scope
from .models import Incident
from .stationery import DUE_SOON, is_due
from .templatetags.portal import _with_year
from .views import side_ctx

SHOWS = (("all", "All"), ("low", "Low"), ("due", "Due"))


def _date(item, staff):
    """(text, class) of an item's date: the date alone when it expires, else what is due and when. Late or soon is
    only marked for staff."""
    if not item.due:
        return "No date", "none"
    text = _with_year(item.due)
    if item.due_kind != "expires":
        text = f"{item.get_due_kind_display()} {text}"
    n = (item.due - rules.today()).days
    return text, ("late" if n < 0 else "soon" if n <= DUE_SOON else "") if staff else ""


def box(viewer):
    """The page's numbers: the items in the box, and the box itself (the item marked as it) beside them."""
    staff = scope.may_read_stock(viewer)
    every = list(scope.first_aid_items().prefetch_related("done__by"))
    for i in every:
        i.last = next(iter(i.done.all()), None)
    checks = [i for i in every if i.box]  # the box itself, beside its items
    items = [i for i in every if not i.box]
    for i in items:
        i.date_text, i.date_cls = _date(i, staff)
    return staff, items, checks


def tabs(user):
    """Safety's three tabs, for everyone. Incidents counts the open ones for the first aider and admins."""
    n = scope.incidents(user).filter(status=Incident.OPEN).count() if scope.keeps_incidents(user) else 0
    return [("/safety/", "First-aid box", 0), ("/safety/report/", "Report", 0), ("/safety/incidents/", "Incidents", n)]


def page(request, template, tab, ctx, status=200):
    me = request.user
    return render(request, template, {"nav": "safety", "tabs": tabs(me), "tab": tab, **side_ctx(me),
                                      "keeps": scope.keeps_incidents(me), **ctx}, status=status)


def first_aid(request):
    me = request.user
    staff, items, checks = box(me)
    show = request.GET.get("show") if staff and request.GET.get("show") in dict(SHOWS) else "all"
    lists = {"all": items, "low": [i for i in items if i.low], "due": [i for i in items if is_due(i)]}
    return page(request, "safety.html", "/safety/", {
        "staff": staff, "keeping": scope.storekeeper() == me,
        "keeper": scope.storekeeper(), "items": lists[show], "count": len(items), "checks": checks, "show": show,
        "filters": [(k, label, len(lists[k])) for k, label in SHOWS]})


def export(request):
    me = request.user
    scope.require_stock(me)
    return excel.first_aid_file(me)


# ---------- report ----------

def _typed(POST):
    """What the report form sent, for incidents.report, and to show again if it is refused."""
    items = list(zip(POST.getlist("item"), POST.getlist("n")))
    return {"kind": POST.get("kind", ""), "day": POST.get("day", ""), "time": POST.get("time", ""),
            "place": POST.get("place", ""), "what": POST.get("what", ""), "people": POST.getlist("people"),
            "visitors": [v for v in POST.getlist("visitors") if v.strip()], "items": items,
            "first_aid": POST.get("first_aid", ""), "hospital": POST.get("hospital", ""), "told": POST.get("told", "")}


def report_ctx(me, f):
    chosen = {str(p) for p in f.get("people", ())}
    people = list(incidents.people_choices())
    box = list(scope.first_aid_items())
    names = {str(i.pk): i for i in box}
    return {"f": f, "kinds": Incident.KINDS, "people": people, "places": incidents.places(me),
            "picked": [p for p in people if str(p.pk) in chosen],
            "lines": [(names[pk], n) for pk, n in f.get("items", ()) if pk in names], "box": box}


def report(request):
    me = request.user
    if request.method == "POST":
        f = _typed(request.POST)
        try:
            inc = incidents.report(me, f)
        except ValidationError as e:
            return page(request, "safety_report.html", "/safety/report/", {**report_ctx(me, f), "err": e.messages[0]},
                        status=400)
        messages.success(request, f"{inc.code} reported")
        return redirect(f"/safety/incidents/{inc.pk}/")
    now = timezone.localtime()
    f = {"day": rules.today().isoformat(), "time": rules.fmt_t(now.hour * 60 + now.minute), "hospital": "no"}
    return page(request, "safety_report.html", "/safety/report/", report_ctx(me, f))


# ---------- incidents ----------

def incident_list(request):
    me = request.user
    keeps = scope.keeps_incidents(me)
    g = request.GET
    kind, month, status = (g.get("kind", ""), g.get("month", ""), g.get("status", "")) if keeps else ("", "", "")
    rows = incidents.filtered(me, kind, month, status)
    return page(request, "safety_incidents.html", "/safety/incidents/", {
        "rows": rows, "late": [r for r in rows if r.late], "rest": [r for r in rows if not r.late],
        "year": month[:4] if month[:4].isdigit() else rules.today().year,  # what Export writes
        "kinds": Incident.KINDS, "months": incidents.months(me) if keeps else [],
        "q": {"kind": kind, "month": month, "status": status}})


EDITS = {"first-aid": "first_aid", "follow-up": "follow_up", "delete": "delete"}  # ?edit= and the right it needs


def incident_page(request, inc, status=200, edit=None, **ctx):
    me = request.user
    rights = scope.incident_rights(me, inc)
    edit = edit or request.GET.get("edit")
    if EDITS.get(edit) not in rights:
        edit = None
    lines = incidents.used(inc)
    typed = ctx.get("typed", {})
    return page(request, "safety_incident.html", "/safety/incidents/", {
        "i": inc, "people_in": list(inc.people.all()), "lines": [l for l in lines if not l.removed],
        "removed": [l for l in lines if l.removed], "notes": list(inc.notes.select_related("author")), "can": rights,
        "late": incidents.overdue(inc), "edit": edit, "box": scope.first_aid_items() if "items" in rights else [],
        "owners": incidents.people_choices() if "follow_up" in rights else [],
        "facts": {"hospital": typed.get("hospital", {True: "yes", False: "no"}.get(inc.hospital, "")),
                  "told": typed.get("told", inc.told)}, **ctx}, status=status)


def incident(request, pk):
    return incident_page(request, scope.incident(request.user, pk))


def _act(request, pk, do, said, edit=None):
    """Run one change on an incident the viewer may open; a refusal shows the page again with why."""
    inc = scope.incident(request.user, pk)
    try:
        do(inc)
    except ValidationError as e:
        inc.refresh_from_db()
        return incident_page(request, inc, status=400, edit=edit, err=e.messages[0], typed=request.POST)
    if said:
        messages.success(request, said)
    return redirect(f"/safety/incidents/{pk}/")


@require_POST
def note(request, pk):
    return _act(request, pk, lambda inc: incidents.add_note(request.user, inc, request.POST.get("text")), None)


@require_POST
def add_item(request, pk):
    return _act(request, pk, lambda inc: incidents.add_item(request.user, inc, request.POST.get("item"),
                                                            request.POST.get("n")), "Item added")


@require_POST
def put_back(request, pk, line):
    def do(inc):
        incidents.put_back(request.user, scope.incident_line(request.user, inc, line))
    return _act(request, pk, do, "Put back")


@require_POST
def first_aid_given(request, pk):
    return _act(request, pk, lambda inc: incidents.set_first_aid(request.user, inc, request.POST), "First aid saved",
                edit="first-aid")


@require_POST
def follow_up(request, pk):
    return _act(request, pk, lambda inc: incidents.set_follow_up(request.user, inc, request.POST), "Follow-up saved",
                edit="follow-up")


@require_POST
def close(request, pk):
    return _act(request, pk, lambda inc: incidents.close(request.user, inc), "Incident closed")


@require_POST
def delete(request, pk):
    inc = scope.incident(request.user, pk)
    if request.POST.get("items") not in ("back", "keep"):
        raise Http404
    code = incidents.delete(request.user, inc, items_back=request.POST["items"] == "back")
    messages.success(request, f"{code} deleted")
    return redirect("/safety/incidents/")


def export_incidents(request):
    me = request.user
    scope.require_incidents(me)
    year = request.GET.get("year", "")
    now = rules.today().year
    return excel.incidents_file(me, int(year) if year.isdigit() and now - 20 <= int(year) <= now else now)
