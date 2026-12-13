"""Safety: the First-aid box. First-aid items are stationery items (core/stationery.py keeps them); everyone sees what
is in the box, how many and its date. Only those who read stock (scope.may_read_stock) see what needs attention:
low at, Low and Due, the next check, and the way to the item in Stock."""
from django.shortcuts import render

from . import excel, rules, scope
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
    """The page's numbers: the items in the box, and the box's own checks beside them."""
    staff = scope.may_read_stock(viewer)
    every = list(scope.first_aid_items().prefetch_related("done__by"))
    for i in every:
        i.last = next(iter(i.done.all()), None)
    # a Check, or last checked with no next date set: it stays beside the items, not one of them
    checks = [i for i in every if i.due_kind == "check" or (not i.due_kind and i.last and i.last.kind == "check")]
    items = [i for i in every if i not in checks]
    for i in items:
        i.date_text, i.date_cls = _date(i, staff)
    return staff, items, checks


def first_aid(request):
    me = request.user
    staff, items, checks = box(me)
    show = request.GET.get("show") if staff and request.GET.get("show") in dict(SHOWS) else "all"
    lists = {"all": items, "low": [i for i in items if i.low], "due": [i for i in items if is_due(i)]}
    return render(request, "safety.html", {
        "nav": "safety", **side_ctx(me), "staff": staff, "keeping": scope.storekeeper() == me,
        "keeper": scope.storekeeper(), "items": lists[show], "count": len(items), "checks": checks, "show": show,
        "filters": [(k, label, len(lists[k])) for k, label in SHOWS]})


def export(request):
    me = request.user
    scope.require_stock(me)
    return excel.first_aid_file(me)
