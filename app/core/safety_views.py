"""Safety: the First-aid box, Record and Incidents. First-aid items are stationery items (core/stationery.py keeps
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
from .models import ACTION_MAX, Incident, IncidentPerson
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


TABS = [("/safety/", "First-aid box", 0), ("/safety/record/", "Record", 0), ("/safety/incidents/", "Incidents", 0)]


def page(request, template, tab, ctx, status=200):
    me = request.user
    return render(request, template, {"nav": "safety", "tabs": TABS, "tab": tab, **side_ctx(me),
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


# ---------- record and edit: one form ----------

def _typed(POST):
    """What the form sent, for incidents.record and edit, and to show again if it is refused. Each person is a row
    with its own number; without script the pickers send one person, visitor and item themselves."""
    people = [(POST.get(f"who-{k}", ""), POST.get(f"name-{k}", ""), POST.get(f"result-{k}", ""))
              for k in POST.getlist("row")]
    people += [(pk, "", "") for pk in POST.getlist("people")] + [("", v, "") for v in POST.getlist("visitors")]
    return {**{k: POST.get(k, "") for k in ("kind", "day", "time", "place", "what", "action", "version")},
            "people": [p for p in people if p[0].strip() or p[1].strip()],
            "items": [(k, n) for k, n in zip(POST.getlist("item"), POST.getlist("n")) if k]}


def _saved(inc):
    """The form's fields as the incident has them."""
    at = rules.local(inc.happened)
    return {"kind": inc.kind, "day": at.date().isoformat(), "time": rules.fmt_t(at.hour * 60 + at.minute),
            "place": inc.place, "what": inc.what, "action": inc.action, "version": incidents.version(inc),
            "people": [(str(p.user_id or ""), p.name, p.result) for p in inc.involved.all()],
            "items": [(f"L{l.pk}", l.quantity) for l in incidents.used(inc)]}


def form_page(request, f, inc=None, status=200, err=None):
    me = request.user
    people, box = list(incidents.people_choices()), list(scope.first_aid_items())
    known = {str(p.pk): p for p in people}
    names = {str(i.pk): i.name for i in box}
    if inc:
        known |= {str(p.user_id): p.user for p in inc.involved.select_related("user") if p.user}
        names |= {f"L{l.pk}": l.name for l in incidents.used(inc)}
    return page(request, "safety_record.html", "/safety/incidents/" if inc else "/safety/record/", {
        "f": f, "i": inc, "err": err, "action_max": ACTION_MAX, "kinds": Incident.KINDS, "results": IncidentPerson.RESULTS, "people": people,
        "places": incidents.places(me), "box": box, "mine": any(pk == str(me.pk) for pk, _, _ in f["people"]),
        "rows": [{"k": k, "user": known.get(pk), "name": name, "result": result}
                 for k, (pk, name, result) in enumerate(f["people"]) if name or pk in known],
        "lines": [(k, names[str(k)], n) for k, n in f["items"] if str(k) in names]}, status=status)


def record(request):
    me = request.user
    if request.method == "POST":
        f = _typed(request.POST)
        try:
            inc = incidents.record(me, f)
        except ValidationError as e:
            return form_page(request, f, status=400, err=e.messages[0])
        messages.success(request, f"{inc.code} saved")
        return redirect(f"/safety/incidents/{inc.pk}/")
    now = timezone.localtime()
    return form_page(request, {"day": rules.today().isoformat(), "time": rules.fmt_t(now.hour * 60 + now.minute),
                               "people": [], "items": []})


def edit(request, pk):
    me = request.user
    inc = scope.incident(me, pk)
    scope.require_edit_incident(me, inc)
    if request.method == "POST":
        f = _typed(request.POST)
        try:
            incidents.edit(me, inc, f)
        except ValidationError as e:
            return form_page(request, f, inc, status=400, err=e.messages[0])
        messages.success(request, f"{inc.code} saved")
        # an incident is its people's too: someone may have taken themselves off it
        return redirect(f"/safety/incidents/{pk}/" if scope.may_open_incident(me, inc) else "/safety/incidents/")
    return form_page(request, _saved(inc), inc)


# ---------- incidents ----------

def incident_list(request):
    me = request.user
    keeps = scope.keeps_incidents(me)
    kind, month = (request.GET.get("kind", ""), request.GET.get("month", "")) if keeps else ("", "")
    year = month[:4]
    return page(request, "safety_incidents.html", "/safety/incidents/", {
        "rows": incidents.filtered(me, kind, month),
        "year": rules.whole(year) if len(year) == 4 and rules.whole(year) else rules.today().year,  # what Export writes
        "kinds": Incident.KINDS, "months": incidents.months(me) if keeps else [],
        "q": {"kind": kind, "month": month}})


def incident(request, pk):
    me = request.user
    inc = scope.incident(me, pk)
    can = scope.incident_rights(me, inc)
    return page(request, "safety_incident.html", "/safety/incidents/", {
        "i": inc, "involved": list(inc.involved.select_related("user")), "lines": incidents.used(inc),
        "notes": list(inc.notes.select_related("author")), "can": can,
        "deleting": "delete" in can and request.GET.get("edit") == "delete"})


@require_POST
def delete(request, pk):
    inc = scope.incident(request.user, pk)
    scope.require_super_admin(request.user)
    if request.POST.get("items") not in ("back", "keep"):
        raise Http404
    code = incidents.delete(request.user, inc, items_back=request.POST["items"] == "back")
    messages.success(request, f"{code} deleted")
    return redirect("/safety/incidents/")


def export_incidents(request):
    me = request.user
    scope.require_incidents(me)
    year = rules.whole(request.GET.get("year"))
    now = rules.today().year
    return excel.incidents_file(me, year if year and now - 20 <= year <= now else now)
