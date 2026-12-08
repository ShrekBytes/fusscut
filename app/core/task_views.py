"""Task pages: Tasks (admins), My tasks, a task's own page and the New task composer. Who may see or change
what is decided in core/scope.py; changes go through core/tasks.py."""
import json
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from . import excel, export, rules, scope, tasks
from .htmx import form_again, go, sent_by_htmx
from .views import is_htmx, logs_work_only, side_ctx

BACK = {"/tasks/": "Tasks", "/my-tasks/": "My tasks", "/overview/": "Overview"}


def home_list(user):
    return "/tasks/" if user.is_admin else "/my-tasks/"


def nav_for(user):
    """Which nav item a task page belongs under."""
    return "tasks" if user.is_admin else "my-tasks"


def back_to(request, user):
    nxt = request.POST.get("next") or request.GET.get("next") or request.POST.get("from") or request.GET.get("from")
    return nxt if nxt in BACK else home_list(user)


def composer_ctx(request, typed=None, err=None, to=None):
    me = request.user
    people = list(scope.assignees(me))
    typed = typed or {}
    pick = str(typed.get("to") or to or (me.pk if me in people else (people[0].pk if people else "")))
    due = typed.get("due", (rules.today() + timedelta(days=7)).isoformat())  # a week unless changed
    return {"people": people, "pick_to": pick, "due": due, "typed": typed, "err": err,
            "next": back_to(request, me), "today_iso": rules.today().isoformat()}


def new(request):
    """GET: the composer as its own page (the dialog's fallback). POST: create the task and go back."""
    me = request.user
    scope.require_task_maker(me)
    if request.method == "POST":
        p = request.POST
        try:
            t = tasks.create(me, p.get("title"), p.get("to"), p.get("due"), p.get("brief"))
        except ValidationError as e:
            c = composer_ctx(request, p.dict(), e.messages[0])
            if sent_by_htmx(request):
                return form_again(request, "partials/composer.html", {"c": c})
            ctx = {"nav": nav_for(me), "c": c, **side_ctx(me)}
            return render(request, "task_new.html", ctx, status=400)
        messages.success(request, f"{t.code} added to your tasks" if t.self_added and t.assignee == me
                         else f"{t.code} assigned to {t.assignee.name}")
        return go(request, back_to(request, me))
    ctx = {"nav": nav_for(me), "c": composer_ctx(request), **side_ctx(me)}
    return render(request, "task_new.html", ctx)


# ---------- a task's own page ----------

class TaskPage:
    """Everything the task page shows. Time logged comes through `scope`, so an employee sees only their own
    entries on it, even after a reassign. The conversation goes with the task: a new assignee reads it all."""
    DAYS = 8  # days of logged time listed before "and n earlier days"

    def __init__(self, viewer, t, *, editing=None, typed=None, err=None, back=None):
        self.viewer, self.t, self.err = viewer, t, err
        self.rights = scope.task_rights(viewer, t)
        self.editing = editing if editing in self.rights and editing in scope.TASK_EDIT else None
        self.edit_comment = None
        if editing and editing.startswith("c") and editing[1:].isdigit():
            self.edit_comment = int(editing[1:])
        self.typed = typed
        self.back = back if back in BACK else home_list(viewer)
        self.back_label = BACK[self.back]
        es = list(scope.entries(viewer).filter(task=t).select_related("user").order_by("-day", "start"))
        self.total = rules.logged(es)
        days = {}
        for e in es:
            days.setdefault(e.day, []).append(e)
        self.n_days = len(days)
        self.days = [{"d": d, "dcls": rules.day_cls(d), "mon": rules.MO[d.month - 1], "label": self._rel(d),
                      "mins": rules.logged(v), "entries": v, "href": self._day_href(v[0].user, d)}
                     for d, v in list(days.items())[:self.DAYS]]
        self.more_days = max(0, self.n_days - self.DAYS)
        self.comments = list(scope.task_comments(viewer).filter(task=t).select_related("author"))

    def _rel(self, d):
        n = (rules.today() - d).days
        return "Today" if n == 0 else "Yesterday" if n == 1 else rules.WD[d.weekday()]  # the tile has the date

    def _day_href(self, person, d):
        if person == self.viewer and person.logs_work:
            return f"/my-day/{d.isoformat()}/"
        return f"/team-log/{person.pk}/{d.isoformat()}/" if self.viewer.is_admin else None

    @property
    def people(self):
        ppl = list(scope.assignees(self.viewer))
        if self.t.assignee not in ppl:
            ppl.append(self.t.assignee)  # a deactivated assignee stays shown until the task moves
        return ppl

    @property
    def locked_fields(self):
        """An employee on a task an admin assigned changes only status and progress."""
        return "status" in self.rights and "title" not in self.rights

    @property
    def statuses(self):
        return [{"k": k, "label": label, "sel": k == self.t.status} for k, label in tasks.STATUS.items()]


def task_page(request, t, status=200, toast=None, **kw):
    back = request.GET.get("from") or request.POST.get("from")
    ctx = {"v": TaskPage(request.user, t, back=back, **kw), "t": t,
           "nav": nav_for(request.user), **side_ctx(request.user)}
    resp = render(request, "partials/task.html" if is_htmx(request) else "task.html", ctx, status=status)
    if toast:
        resp["HX-Trigger"] = json.dumps({"toast": {"msg": toast}, "feedChanged": True})
    return resp


def detail(request, pk):
    t = scope.task(request.user, pk)
    return task_page(request, t, editing=request.GET.get("edit"))


@require_POST
def change(request, pk, field):
    t = scope.task(request.user, pk)
    if field not in scope.TASK_FIELDS:
        raise Http404
    try:
        msg = tasks.change(request.user, t, field, request.POST.get("v", ""))
    except ValidationError as e:
        t.refresh_from_db()
        # htmx swaps only 2xx answers, so the error is shown with 200 there
        return task_page(request, t, status=200 if is_htmx(request) else 400, editing=field,
                         typed=request.POST.get("v", ""), err=e.messages[0])
    return after_change(request, t, msg)


def gone(request, msg):
    """Leave a task page that no longer exists for this person."""
    messages.success(request, msg)
    where = back_to(request, request.user)
    if is_htmx(request):
        resp = HttpResponse(status=204)
        resp["HX-Redirect"] = where
        return resp
    return redirect(where)


@require_POST
def delete(request, pk):
    t = scope.task(request.user, pk)
    code = tasks.delete(request.user, t)
    return gone(request, f"{code} deleted. Logged time stays on the entries.")


# ---------- the conversation ----------

@require_POST
def comment_add(request, pk):
    t = scope.task(request.user, pk)
    try:
        tasks.comment(request.user, t, request.POST.get("t"))
    except ValidationError as e:
        return task_page(request, t, toast=e.messages[0])
    return after_change(request, t, "Comment added")


@require_POST
def comment_edit(request, pk):
    c = scope.own_task_comment(request.user, pk)
    try:
        tasks.edit_comment(request.user, c, request.POST.get("t"))
    except ValidationError as e:
        return task_page(request, c.task, status=200 if is_htmx(request) else 400, editing=f"c{c.pk}",
                         err=e.messages[0])
    return after_change(request, c.task, "Comment saved")


@require_POST
def comment_delete(request, pk):
    c = scope.own_task_comment(request.user, pk)
    tasks.delete_comment(request.user, c)
    return after_change(request, c.task, "Comment deleted")


def after_change(request, t, msg):
    if not is_htmx(request):
        messages.success(request, msg)
        return redirect(f"/tasks/{t.pk}/")
    return task_page(request, t, toast=msg)


# ---------- lists ----------

ORDER = {"blocked": 0, "doing": 1, "todo": 2, "done": 3}
SHOW = {"open": "Open", "all": "All", "todo": "To do", "doing": "In progress", "blocked": "Blocked", "done": "Done"}


def with_logged(viewer, ts):
    """Each task gets `.mins`, the time logged on it that the viewer may see, and `.overdue`."""
    ts = list(ts)
    by = {}
    for e in scope.entries(viewer).filter(task__in=[t.pk for t in ts]).only("user", "day", "start", "end", "task"):
        by.setdefault(e.task_id, []).append(e)
    today = rules.today()
    for t in ts:
        t.mins = rules.logged(by.get(t.pk, []))
        t.overdue = t.status != "done" and t.due < today
    return sorted(ts, key=lambda t: (ORDER[t.status], t.due, -t.pk))


class TaskList:
    """The admins' Tasks page: everyone's tasks, or one person's, filtered by status and a search."""

    def __init__(self, viewer, f=None, s=None, q=None):
        scope.require_admin(viewer)
        self.viewer = viewer
        self.people = list(scope.loggers())
        all_open = list(scope.tasks(viewer).exclude(status="done").values_list("assignee", "due"))
        open_by = {}
        for who, _ in all_open:
            open_by[who] = open_by.get(who, 0) + 1
        self.person = next((p for p in self.people if str(p.pk) == str(f)), None)
        self.f = str(self.person.pk) if self.person else "all"
        self.picker = [{"person": None, "key": "all", "n": len(all_open), "sel": self.f == "all"}] + [
            {"person": p, "key": str(p.pk), "n": open_by.get(p.pk, 0), "sel": self.f == str(p.pk)} for p in self.people]
        self.overdue = sum(1 for _, d in all_open if d < rules.today())
        self.s = s if s in SHOW else "open"
        self.q = (q or "").strip()
        ts = scope.tasks(viewer).select_related("assignee", "created_by")
        if self.person:
            ts = ts.filter(assignee=self.person)
        ts = ts.exclude(status="done") if self.s == "open" else ts if self.s == "all" else ts.filter(status=self.s)
        if self.q:
            code = self.q.upper().removeprefix("T-")
            by_id = ts.filter(pk=int(code)) if code.isdigit() and len(code) <= 9 else ts.none()
            ts = ts.filter(title__icontains=self.q) | by_id
        self.tasks = with_logged(viewer, ts)
        self.shows = [{"k": k, "label": v, "sel": k == self.s} for k, v in SHOW.items()]

    @property
    def query(self):
        return urlencode({"f": self.f, "s": self.s, **({"q": self.q} if self.q else {})})

    @property
    def filters(self):
        """What is shown, in words, for the Excel file."""
        return [("Assigned to", self.person.name if self.person else "Everyone"), ("Status", SHOW[self.s]),
                *([("Search", f"“{self.q}”")] if self.q else [])]


def shown_list(request):
    return TaskList(request.user, *(request.GET.get(k) for k in "fsq"))


def task_list(request):
    v = shown_list(request)
    me = request.user
    to = v.person.pk if v.person else next((p.pk for p in v.people if p != me), None)
    ctx = {"v": v, "nav": "tasks", "c": composer_ctx(request, to=to),
           "next": "/tasks/", "x": {"url": f"/export/tasks.xlsx?{v.query}", "now": True}, **side_ctx(request.user)}
    return render(request, "partials/tasks.html" if is_htmx(request) else "tasks.html", ctx)


@logs_work_only
def my_tasks(request):
    """Your own tasks, in progress first; done ones folded away."""
    me = request.user
    ts = with_logged(me, scope.tasks(me).filter(assignee=me).select_related("assignee", "created_by"))
    last = {}  # each card shows the latest comment the viewer may read, as on the task page
    for c in scope.task_comments(me).filter(task__in=ts).select_related("author").order_by("created", "pk"):
        last[c.task_id] = c
    for t in ts:
        t.last_comment = last.get(t.pk)
    groups = [{"label": label, "tasks": [t for t in ts if t.status == k]}
              for k, label in (("doing", "In progress"), ("blocked", "Blocked"), ("todo", "To do"))]
    ctx = {"groups": [g for g in groups if g["tasks"]], "done": [t for t in ts if t.status == "done"],
           "nav": "my-tasks", "c": composer_ctx(request, to=me.pk), "next": "/my-tasks/", **side_ctx(me)}
    return render(request, "my_tasks.html", ctx)


def export_work_log(request):
    return export.work_log(request.user)


def export_tasks(request):
    return export.tasks(request.user)


def export_tasks_shown(request):
    """The tasks the Tasks page shows with the same filters, as an Excel file. For admins."""
    v = shown_list(request)
    return excel.tasks_file(request.user, v.tasks, v.filters)
