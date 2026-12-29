"""Stationery pages: My items, Requests (the approver), To hand over (the storekeeper), Stock and Usage. Who may
see what is decided in core/scope.py; every rule and change is in core/stationery.py.

Short forms (ask, add stock, edit an item, reject) open in the page's one dialog, loaded from their own address;
without script the same address is a page."""
from datetime import datetime

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import excel, pictures, rules, scope, stationery
from .htmx import form_again, go
from .models import Category, Item, ItemRequest
from .stationery import Period
from .views import is_htmx, side_ctx

CHANGES_SHOWN = 8
DONE_SHOWN = 4
DUE_LIST = "/stationery/stock/?show=due"


def tabs_for(user):
    """(address, label, count) of the tabs this person may use. With one there are no tabs."""
    out = [("/stationery/mine/", "My items", 0)]
    if scope.stationery_approver() == user:
        out.append(("/stationery/requests/", "Requests", stationery.waiting_on_approver(user).count()))
    if scope.storekeeper() == user:
        out.append(("/stationery/hand-over/", "To hand over", stationery.to_hand_over(user).count()))
    if scope.may_read_stock(user):
        due = stationery.due_items(user).count() if scope.storekeeper() == user else 0
        out += [("/stationery/stock/", "Stock", due), ("/stationery/usage/", "Usage", 0)]
    return out if len(out) > 1 else []


def page(request, template, tab, ctx, status=200):
    me = request.user
    return render(request, template, {"nav": "stationery", "tabs": tabs_for(me), "tab": f"/stationery/{tab}/",
                                      "keeping": scope.storekeeper() == me, **side_ctx(me), **ctx}, status=status)


def form(request, template, ctx, status=200):
    """A short form: alone for the dialog, or on a page of its own."""
    if is_htmx(request):
        return form_again(request, template, ctx)
    return render(request, "stationery_form.html", {"nav": "stationery", "form": template, **side_ctx(request.user),
                                                    **ctx}, status=status)


def year_nav(v, first):
    """The year asked for, from the first with something taken to this one, and its neighbours."""
    now = rules.today().year
    year = int(v) if str(v).isdigit() and first <= int(v) <= now else now
    return {"year": year, "prev": year - 1 if year > first else None, "next": year + 1 if year < now else None}


def period_nav(GET, first):
    """The month (or with ?year= the year) asked for, from the one `first` is in to this one; its neighbours, and the
    same time as the other kind."""
    today, monthly = rules.today(), "year" not in GET
    start, now = Period.of(first, monthly), Period.of(today, monthly)
    try:
        asked = Period.of(datetime.strptime(GET["month"], "%Y-%m")) if monthly else Period(int(GET["year"]))
    except (KeyError, ValueError):
        asked = now
    p = asked if start <= asked <= now else now
    before = p.step(-1)
    month = p if monthly else max(Period.of(first), min(Period(p.year, 12), Period.of(today)))
    return {"period": p, "prev": before if p > start else None, "next": p.step(1) if p < now else None,
            "month": month, "year": Period(p.year), "before_name": before.beside(p),
            "name": p.beside(p) + (" so far" if p == now else "")}


def index(request):
    """The sidebar link: where something waits on you, else My items."""
    busy = next((url for url, _, n in tabs_for(request.user) if n), None)
    return redirect(DUE_LIST if busy == "/stationery/stock/" else busy or "/stationery/mine/")


# ---------- My items ----------

def mine(request):
    me = request.user
    own = scope.own_item_requests(me)
    first = own.order_by("created").values_list("created", flat=True).first()
    y = year_nav(request.GET.get("year"), rules.local(first).year if first else rules.today().year)
    reqs = own.select_related("item").filter(created__year=y["year"])
    if not y["next"]:  # this year: whatever is still open from last year too
        reqs = own.select_related("item").filter(status__in=ItemRequest.OPEN) | reqs
    return page(request, "stationery_mine.html", "mine",
                {"items": scope.requestable_items(), "open": stationery.is_open(), "off": stationery.OFF,
                 "requests": reqs.order_by("-created", "-pk"), "taken": stationery.taken(me, Period(y["year"])), "y": y})


def ask(request, pk):
    item = get_object_or_404(scope.requestable_items(), pk=pk)
    ctx = {"item": item, "title": item.name, "back": "/stationery/mine/", "f": {"quantity": 1}}
    if request.method == "POST":
        q, note = request.POST.get("quantity", ""), request.POST.get("note", "")
        try:
            stationery.ask(request.user, pk, q, note)
        except ValidationError as e:
            return form(request, "partials/item_ask.html", {**ctx, "f": {"quantity": q, "note": note},
                                                            "err": e.messages[0]}, status=400)
        messages.success(request, "Request sent")
        return go(request, "/stationery/mine/")
    return form(request, "partials/item_ask.html", ctx)


def picture(request, pk):
    """Its address changes with the picture, so the person's own browser may keep it."""
    resp = HttpResponse(scope.item_picture(request.user, pk), content_type="image/webp")
    resp["Cache-Control"] = "private, max-age=604800"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp


# ---------- requests ----------

def requests(request):
    me, year = request.user, rules.today().year
    rows, had = [], {}
    for r in stationery.waiting_on_approver(me):
        if r.user_id not in had:
            had[r.user_id] = {i.pk: n for i, n in stationery.taken(r.user, Period(year))}
        rows.append({"r": r, "taken": had[r.user_id].get(r.item_id, 0), "short": r.quantity > r.item.stock})
    return page(request, "stationery_requests.html", "requests", {"rows": rows, "year": year})


def hand_over(request):
    return page(request, "stationery_hand_over.html", "hand-over", {"rows": stationery.to_hand_over(request.user)})


def _change(request, pk, fn, done, after):
    """Run a change on a request, then back to the list it was on, saying what happened or why it couldn't."""
    req = scope.item_request(request.user, pk)
    try:
        fn(request.user, req)
        messages.success(request, done(req))
    except ValidationError as e:
        messages.error(request, e.messages[0])
    return redirect(after)


@require_POST
def approve(request, pk):
    return _change(request, pk, stationery.approve, lambda r: "Approved", "/stationery/requests/")


def reject(request, pk):
    me = request.user
    scope.require_stationery_approver(me)
    req = scope.item_request(me, pk)
    ctx = {"r": req, "title": f"Reject {req.user.name}'s request?", "back": "/stationery/requests/",
           "what": stationery.what(req)}
    if request.method == "POST":
        reason = request.POST.get("reason", "")
        try:
            stationery.reject(me, req, reason)
        except ValidationError as e:
            return form(request, "partials/item_reject.html", {**ctx, "reason": reason, "err": e.messages[0]}, status=400)
        messages.success(request, "Rejected")
        return go(request, "/stationery/requests/")
    return form(request, "partials/item_reject.html", ctx)


@require_POST
def withdraw(request, pk):
    return _change(request, pk, stationery.withdraw, lambda r: "Request withdrawn", "/stationery/mine/")


@require_POST
def cancel(request, pk):
    after = "/stationery/hand-over/" if request.POST.get("from") == "hand-over" else "/stationery/mine/"
    return _change(request, pk, stationery.cancel, lambda r: "Request cancelled", after)


@require_POST
def handed(request, pk):
    return _change(request, pk, stationery.hand_over, lambda r: f"Handed over to {r.user.name}", "/stationery/hand-over/")


# ---------- stock ----------

def described(changes):
    """Each stock change with its reason in words: what was typed, or which request it was for."""
    for c in changes:
        c.size = abs(c.delta)
        if c.request_id:
            c.said = f"{c.get_kind_display()} {'for' if c.kind == 'out' else 'from'} {c.request.user.name}"
        else:
            c.said = c.why or c.get_kind_display()
            if c.kind == "correct":
                c.said = f"Corrected: {c.why}"
        yield c


def item_ctx(viewer, item, every=False):
    year = rules.today().year
    changes = item.changes.select_related("by", "request__user")
    n, done = changes.count(), item.done.select_related("by")
    return {"item": item, "promised": stationery.promised(item), "year": year,
            "changes": list(described(changes if every else changes[:CHANGES_SHOWN])),
            "more": 0 if every else max(0, n - CHANGES_SHOWN),
            "done": done if every else done[:DONE_SHOWN],
            "done_more": 0 if every else max(0, done.count() - DONE_SHOWN),
            "took": stationery.taken_by(viewer, item, year), "keeping": scope.storekeeper() == viewer}


def by_category(viewer, items):
    """The categories with their items: A to Z, Other last. Empty ones only for the storekeeper, who sorts them."""
    keeping = scope.storekeeper() == viewer
    out = {str(c.pk): {"pk": c.pk, "name": c.name, "icon": c.icon, "items": []} for c in scope.categories(viewer)}
    out |= {k: {"name": name, "icon": icon, "items": []} for k, (name, icon) in Category.FIXED.items()}
    for i in items:
        out[i.category_key]["items"].append(i)
    out = [{**c, "key": k, "low": sum(i.low for i in c["items"])} for k, c in out.items() if c["items"] or keeping]
    return sorted(out, key=lambda c: (c["key"] == Category.OTHER, c["name"].casefold()))


def stock(request, pk=None):
    """The items and the picked one side by side; on phones the list, and an item as its own page. All is a list of
    categories, or with `cat`, or an item, the items of one. The page has every item, so a search finds any of them."""
    me = request.user
    every = scope.items(me)
    item = get_object_or_404(every, pk=pk) if pk else None
    ctx = {}
    if item and is_htmx(request) and request.headers.get("HX-Target") == "sdet":
        return render(request, "partials/stock_item.html", item_ctx(me, item, bool(request.GET.get("all"))))
    show = request.GET.get("show")
    show = show if show in ("low", "due", "retired") else "retired" if item and item.retired else "all"
    live = [i for i in every if not i.retired]
    lists = {"all": live, "low": [i for i in live if i.low], "due": list(stationery.due_items(me)),
             "retired": [i for i in every if i.retired]}
    cats, cat = [], None
    if show == "all":
        cats = by_category(me, live)
        key = item.category_key if item else request.GET.get("cat")
        cat = next((s for s in cats if s["key"] == key), None)
    first = cat["items"] if cat else lists[show]
    shown = item or (first[0] if first else None)
    if shown:
        ctx = item_ctx(me, shown, bool(request.GET.get("all")))
    return page(request, "stationery_stock.html", "stock",
                {**ctx, "item": shown, "list": lists[show], "show": show, "one": item is not None,
                 "cats": cats, "cat": cat,
                 "filters": [(k, label, len(lists[k])) for k, label in
                             (("all", "All"), ("low", "Low"), ("due", "Due"), ("retired", "Retired"))]})


FORM_SAYS = {"add": ("Add stock", "How many came in", "Added"), "use": ("Use", "How many were used", "Recorded"),
             "correct": ("Correct count", "How many are there", "Count corrected")}


def stock_change(request, pk, how):
    me = request.user
    scope.require_storekeeper(me)
    item = get_object_or_404(scope.items(me), pk=pk, retired=False)
    if how not in FORM_SAYS:
        raise Http404
    title, label, done = FORM_SAYS[how]
    url = f"/stationery/stock/{pk}/"
    ctx = {"item": item, "how": how, "title": title, "label": label, "back": url,
           "promised": stationery.promised(item), "f": {"was": item.stock, "n": item.stock if how == "correct" else 1}}
    if request.method == "POST":
        p = request.POST
        try:
            stationery.change_stock(me, item, how, p.get("n"), p.get("why"), p.get("was"))
        except ValidationError as e:
            ctx["f"] = {"n": p.get("n", ""), "why": p.get("why", ""), "was": item.stock}
            return form(request, "partials/stock_change.html", {**ctx, "err": e.messages[0]}, status=400)
        messages.success(request, done)
        return go(request, url)
    return form(request, "partials/stock_change.html", ctx)


def done(request, pk):
    """What was due is done: when is the next one?"""
    me = request.user
    scope.require_storekeeper(me)
    item = get_object_or_404(scope.items(me), pk=pk, retired=False)
    url = f"/stationery/stock/{pk}/"
    if request.method != "POST" and not item.due:
        raise Http404
    title = "Replaced" if item.due_kind == "expires" else f"{item.get_due_kind_display()} done".strip().capitalize()
    ctx = {"item": item, "title": title, "back": url}
    if request.method == "POST":
        p = request.POST
        try:
            stationery.mark_done(me, item, p.get("next"), p.get("was"))
        except ValidationError as e:
            return form(request, "partials/item_done.html",
                        {**ctx, "f": {"next": p.get("next", ""), "was": p.get("was", "")}, "err": e.messages[0]}, status=400)
        messages.success(request, "Recorded")
        return go(request, url)
    after = stationery.next_due(item)
    return form(request, "partials/item_done.html",
                {**ctx, "f": {"was": item.due.isoformat(), "next": after.isoformat() if after else ""}})


def item_form(request, pk=None):
    """Add an item, or edit one."""
    me = request.user
    scope.require_storekeeper(me)
    item = get_object_or_404(scope.items(me), pk=pk) if pk else None
    f = ({"name": item.name, "unit": item.unit, "low_at": "" if item.low_at is None else item.low_at, "icon": item.icon,
          "requestable": item.requestable, "category": item.category_key, "due_kind": item.due_kind, "due": item.due.isoformat() if item.due else "",
          "due_every": item.due_every or ""} if item else {"icon": "box", "requestable": True, "category": request.GET.get("cat", Category.OTHER)})
    ctx = {"item": item, "title": "Edit item" if item else "Add an item", "icons": Item.ICONS, "dues": Item.DUE, "f": f,
           "cats": [(str(c.pk), c.name) for c in scope.categories(me)] + [(k, n) for k, (n, _) in Category.FIXED.items()],
           "back": f"/stationery/stock/{pk}/" if pk else "/stationery/stock/"}
    if f["category"] not in dict(ctx["cats"]):  # an old link
        f["category"] = Category.OTHER
    if request.method == "POST":
        try:
            if pictures.too_big(request):
                raise ValidationError(stationery.NOT_A_PICTURE)
            saved = stationery.save_item(me, item, request.POST, request.FILES.get("picture"))
        except ValidationError as e:
            if item:
                item.refresh_from_db()
            return form(request, "partials/item_form.html", {**ctx, "f": request.POST, "err": e.messages[0]}, status=400)
        messages.success(request, "Saved" if item else f"{saved.name} added")
        return go(request, f"/stationery/stock/{saved.pk}/")
    return form(request, "partials/item_form.html", ctx)


def category(request, pk):
    """Rename a category, or delete it from the same form."""
    me = request.user
    scope.require_storekeeper(me)
    cat = get_object_or_404(scope.categories(request.user), pk=pk)
    url = f"/stationery/stock/?cat={pk}"
    ctx = {"cat": cat, "title": "Edit category", "back": url, "name": cat.name, "count": cat.items.count()}
    if request.method == "POST":
        try:
            stationery.rename_category(me, cat, request.POST.get("name"))
        except ValidationError as e:
            return form(request, "partials/category_form.html",
                        {**ctx, "name": request.POST.get("name", ""), "err": e.messages[0]}, status=400)
        messages.success(request, "Saved")
        return go(request, url)
    return form(request, "partials/category_form.html", ctx)


@require_POST
def delete_category(request, pk):
    scope.require_storekeeper(request.user)
    cat = get_object_or_404(scope.categories(request.user), pk=pk)
    name = cat.name
    stationery.delete_category(request.user, cat)
    messages.success(request, f"{name} deleted")
    return redirect("/stationery/stock/")


@require_POST
def retire(request, pk):
    item = get_object_or_404(scope.items(request.user), pk=pk)
    back = request.POST.get("back") == "1"
    try:
        stationery.set_retired(request.user, item, not back)
        messages.success(request, f"{item.name} is back in the list" if back else f"{item.name} retired")
    except ValidationError as e:
        messages.error(request, e.messages[0])
    return redirect(f"/stationery/stock/{pk}/")


@require_POST
def delete(request, pk):
    item = get_object_or_404(scope.items(request.user), pk=pk)
    name = item.name
    try:
        stationery.delete_item(request.user, item)
    except ValidationError as e:
        messages.error(request, e.messages[0])
        return redirect(f"/stationery/stock/{pk}/")
    messages.success(request, f"{name} deleted")
    return redirect("/stationery/stock/?show=retired")


# ---------- usage ----------

def usage(request):
    me = request.user
    scope.require_stock(me)
    first = stationery.first_day(me)
    nav = period_nav(request.GET, first)
    return page(request, "stationery_usage.html", "usage",
                {**nav, "u": stationery.usage(me, nav["period"]), "x": excel.choices("/export/stationery.xlsx", first, nav["period"])})


def export_usage(request):
    me = request.user
    scope.require_stock(me)
    return excel.usage_file(me, excel.asked(request.GET, stationery.first_day(me)))


def person(request, pk):
    """What one person took in the month or year picked on Usage, as far back as Usage goes. The tab leads back to it."""
    me = request.user
    who = scope.stationery_person(me, pk)
    given = scope.given_requests(me).filter(user=who, status=ItemRequest.HANDED)
    nav = period_nav(request.GET, stationery.first_day(me))
    p = nav["period"]
    return page(request, "stationery_person.html", "usage",
                {**nav, "who": who, "taken": stationery.taken(who, p), "tab_query": p.query,
                 "given": given.filter(**p.within("closed")).select_related("item", "closed_by").order_by("-closed", "-pk")})
