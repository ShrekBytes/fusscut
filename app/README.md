# Office Portal

Django + htmx. Built so far: My day, Overview (the admins' roll call for a day, with Updates and Activity), Team log (admins read anyone's day, comment and unlock), Attendance (your own month; admins Everyone and anyone's month), Tasks and My tasks (with each task's own page, the New task composer and CSV export), Updates, Workspace (the super admin's people, roles and settings) and Profile (details, photo, change password).

```sh
cd ~/Documents/company/projectx
.venv/bin/python app/manage.py seed        # reset to sample data (wipes the database)
.venv/bin/python app/manage.py runserver 127.0.0.1:8765
.venv/bin/python app/manage.py test core   # privacy, flow, Workspace and rule tests
```

New install (empty database): `manage.py migrate`, then `manage.py superadmin create --email it@company.example --name "Full Name"`. It prints a temporary password; the super admin picks their own at first sign-in. A lost super admin password: `manage.py superadmin reset`. It refuses to make a second super admin; hand the role over in Workspace instead.

Open http://127.0.0.1:8765 and sign in with password `officeportal` as `farhan@company.example` (employee; also nadia@, tanvir@), `walid@company.example` (super admin, logs work) or `kamal@company.example` (admin, does not log work, so lands on the Overview).

- `core/scope.py`: the only place that decides who sees or changes what, including who may open admin pages and Workspace. Views never query models directly.
- `core/workspace.py`: every super admin action (people, roles, handover, settings, holidays). Each checks `scope.require_super_admin` first, so anyone else gets 404.
- `core/profile.py`: profile changes (own name, phone, emergency contact, photo; the super admin's email and designation). Photos are re-encoded with Pillow into a 256 px square JPEG with no camera or location data, stored in the database and served only by `/profile/<id>/photo/` to the person and admins, never cached. Admins open a person's profile from their Team log or Attendance month.
- `core/tasks.py`: every change to a task (create, edit, reassign, status, progress, delete) and its conversation, each checked against `scope.task_rights` first. Admins may change anything; the assignee changes status and progress, and everything but the assignee on a task they added themselves. Deleting a task keeps the entries logged against it (they lose the link). A task's ID is `T-<pk>`, never reused.
- `core/task_views.py`: Tasks (admins), My tasks, the task page (pencil edits through `?edit=`) and the composer (a dialog, or `/tasks/new/` without script).
- `core/export.py`: the admins' CSV files (`/export/work-log.csv`, `/export/tasks.csv`), deactivated people included, UTF-8 with a byte order mark so spreadsheets read Bangla, and formula-like text kept as text.
- `core/rules.py`: calendar, time parsing, lock rule, late and absent.
- `core/overview.py`: the Overview roll call: In, Late, Absent and Everyone for a day, one row per active person who logs work (on past days also deactivated people who did something that day), all timelines on one shared time axis.
- `core/attendance.py`: Attendance. A person's month (tiles In office, Late, Absent, All days; one row per day) and the admins' Everyone view, both judged by `rules.day_status` like the Overview. The record of someone deactivated or no longer logging work ends on their last worked day; their history stays readable in Team log and Attendance. The picked person, month and filter live in the session: the nav link and day rows are boosted and Back restores through htmx, while a plain page load (a refresh) starts again at Everyone, so the pick is never in the address.
- Feed: every `Activity` has a `kind`. Its text names the person only through `{who}` and `{whose}`, worded for each viewer by `Activity.wording` ("Farhan's", "your", "their own"); typed text inside it goes through `models.lit`. Admins get other people's comments, blocked and self-added tasks and unlocks as Updates (`scope.updates`); everything else, their own actions included, is only in Activity. Admins read the feed on the Overview; employees in the sidebar.
- Day pages: `views.DayView` renders My day (your own day, editable until it locks) and Team log (an admin reading someone's day, read-only, with comments, Unlock and Lock again). Comments and day notes are changed only by their author, at any time.
- `core/middleware.py`: signed-in pages are sent `no-store` (with htmx's page cache off in `base.html`), so Back after signing out never shows the last person's pages. First sign-in with a temporary password goes to Choose your password before anything else; the Workspace 12/24-hour setting applies to every time shown.
- `static/css/app.css`: the only stylesheet. `DESIGN.md` tokens as custom properties, then one rule set per component (phone variants inside each component's section). Every font size is a `--t-*` token. `core/tests/test_styles.py` checks that task colours from the server exist as tokens.
- Dependencies: Django, whitenoise, Pillow.
- Production: Gunicorn behind Cloudflare Tunnel; set `PORTAL_DEBUG=0`, `PORTAL_SECRET_KEY`, `PORTAL_HOSTS`.
