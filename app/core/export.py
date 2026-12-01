"""CSV export for admins: the work log and the tasks, deactivated people included. Files start with the UTF-8
byte order mark so spreadsheets (Excel especially) read Bangla correctly, and dates and times are written as
2026-12-01 and 14:30 so they sort and calculate."""
import csv

from django.http import HttpResponse
from django.utils import timezone

from . import rules, scope


def cell(v):
    """Text a spreadsheet would run as a formula is kept as text (OWASP's advice for CSV injection)."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def hhmm(m):
    return f"{m // 60:02d}:{m % 60:02d}"


def download(name, header, rows):
    resp = HttpResponse(content_type="text/csv; charset=utf-8")
    resp.write("\ufeff")
    w = csv.writer(resp)
    w.writerow(header)
    w.writerows([cell(v) for v in r] for r in rows)
    resp["Content-Disposition"] = f'attachment; filename="{name}-{timezone.localdate().isoformat()}.csv"'
    return resp


def work_log(viewer):
    scope.require_admin(viewer)
    es = scope.entries(viewer).select_related("user", "task").order_by("day", "user__name", "start", "end")
    rows = ([e.day.isoformat(), e.user.name, e.user.email, hhmm(e.start), hhmm(e.end), e.minutes, e.text,
             e.task.code if e.task else "", e.task.title if e.task else ""] for e in es.iterator())
    return download("work-log", ["Date", "Person", "Email", "Start", "End", "Minutes", "What", "Task", "Task title"],
                    rows)


def tasks(viewer):
    scope.require_admin(viewer)
    ts = list(scope.tasks(viewer).select_related("assignee", "created_by").order_by("pk"))
    by = {}
    for e in scope.entries(viewer).filter(task__isnull=False).only("user", "day", "start", "end", "task"):
        by.setdefault(e.task_id, []).append(e)
    rows = ([t.code, t.title, t.assignee.name, t.get_status_display(), t.progress, rules.logged(by.get(t.pk, [])),
             t.due.isoformat(), t.done_on.isoformat() if t.done_on else "",
             timezone.localdate(t.created).isoformat(), t.created_by.name, "Yes" if t.self_added else "No", t.brief]
            for t in ts)
    return download("tasks", ["Task", "Title", "Assigned to", "Status", "Progress", "Logged minutes", "Due",
                              "Done on", "Created", "Created by", "Self-added", "Brief"], rows)
