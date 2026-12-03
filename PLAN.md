# Office Portal plan

Internal work log, task and attendance app for an office, replacing a shared spreadsheet. Self-hosted: each
office runs its own install with its own database, and nothing about one office is in the code (see "Office
settings" below). Free software under the AGPL-3.0 (`LICENSE`); it is first tried in one office, then
published. Design prototype: `prototype/index.html`. Terms are defined in `GLOSSARY.md`.

## Basics

- People: one super admin (the IT person who sets the portal up), admins (say, the managing director and a
  manager) and employees; built for a small office, readable at about ten people who log work. One employee is a manager; the designation gives no extra access.
- Roles:
  - **Employee**: sees and changes only their own work.
  - **Admin**: sees everyone's work (other admins' and the super admin's included), comments, creates,
    assigns, edits, reassigns and deletes tasks, unlocks days (their own included) and exports CSV.
  - **Super admin**: exactly one, created at first setup. Everything an admin does, plus Workspace: adds and
    deactivates people, resets passwords, grants and removes admin rights, turns "logs work" on or off, and
    sets holidays, office start and grace period, the lock rule and the time format. Can hand the role to an
    admin. A lost super admin password is reset with a command on the server.
- Logs work: a separate per-person setting. Anyone may log work, admins included (the super admin and a
  manager-admin often do; an admin who only reads does not). Only people who log work have My day, My tasks
  and office time, and only they appear on the Overview, Team log and Attendance. Turning it off keeps the person's history, as
  deactivating does: their past days stay in Team log, Attendance and past Overviews, and their record ends on
  the last day they did something.
- Sign-in: email and password; no outside account (Google or other) is needed.
- Passwords: the super admin adds people and can reset a password to a temporary one. The person chooses their
  own at first sign-in. Everyone can change their own (current password, then the new one twice, at least
  8 characters).
- Deactivated people can't sign in. Their history stays and shows in past months, their old tasks and exports;
  they are hidden from today's Overview and from pickers. Nothing is ever deleted.
- Office settings: the office's name, time zone, weekend days and the day weeks start on are set by the
  super admin in Workspace (name and time zone can also be given at first setup). A new install assumes UTC, a
  Saturday and Sunday weekend and weeks from Monday until they are set. The weekend is shown as weekend
  everywhere (work log, calendars, attendance).
- Privacy is the reason for the build: an employee never sees another person's log, tasks or attendance. This is enforced on the server and covered by tests, not only hidden on screen.

## v1 (launch)

### Profile
- Fields: photo, name, designation, email, phone, and an optional emergency contact (name and phone).
- Each person changes their own photo, name, phone, emergency contact and password. Only the super admin
  changes email (it is the sign-in) and designation, including their own.
- Designation is a label only. It never changes what someone can access.
- Each person picks their own accent colour (indigo by default, or blue, teal, green, violet, plum). It colours
  buttons, links and selections on their own screens only; warnings, statuses and avatars never change.
- Opened from your name or avatar (bottom of the sidebar; top bar on phones). It holds Change password and
  Sign out. Admins open a person's profile from the people list.
- Only the person and admins can see a profile, phone number or emergency contact. Others see at most name
  and photo, where the app already shows them. Enforced on the server and covered by tests.
- Photos: JPG, PNG or WebP up to 5 MB. The server checks the file, re-encodes it as a small square (removing
  camera and location data) and serves it only to signed-in users allowed to see it. No photo shows initials.

### Work log (everyone who logs work)
- One day at a time: date tile, week strip (Sun–Sat, Fri/Sat marked weekend), month calendar.
- Entries: start, end, what was done, optional task. Overlapping entries are allowed (people multitask).
- Breaks between entries show as a dashed gap with "Add work".
- No timer. Entries are typed: from, to, what, optional task.
- Entries and office in/out times lock together, for everyone who logs work, admins included. The super admin
  picks the period in Workspace: 1, 2 or 3 working days, 1 week (default), 1 month, or never.
  For 1-3 working days, only later days the person worked count: weekends, holidays and absent days
  (no office time and no work) do not. Today counts once something is entered. 1 week and 1 month are
  calendar time (7 and 31 days).
- Any admin can unlock a locked day for any person, their own included. An unlocked day relocks by itself at
  the end of the next working day; an admin can lock it again sooner. Every unlock, and every change made on an
  unlocked day, appears in Activity for the admins and the person.
- Admins never edit another person's entries or office times; they read and comment.

### Tasks
- Admins create and assign tasks, and can edit, reassign or delete any task.
- Employees can also add tasks for themselves; admins see these tagged "Self-added". On a self-added task the
  employee can edit everything and delete it.
- On a task assigned by an admin, the employee changes status and progress only (not title, brief, due date or
  assignee), and cannot delete it. Employees can't attach themselves to tasks they weren't assigned.
- Status, progress, due date, comments. No time estimates.
- Deleting a task never deletes time logged against it.
- The task's conversation is its progress and moves with it: after a reassign the new assignee reads every
  comment on it. The previous assignee's logged time stays visible to admins only.

### Comments
- Admins and the person can comment: on a single entry, as a day note on a whole day, and on a task.
  Employees only on their own work.
- An employee's comment is seen by every admin. Labels say "admin" rather than a name; every comment shows
  its author and time.
- Only the author can edit or delete their own comment, at any time. Edited comments show "edited".
- Comments and day notes are never locked.
- Updates (what others did that you should know about, with unread state) and Activity (history) are two tabs.
  Admins see them on the Overview. Employees see them in the lower part of the left sidebar on desktop,
  and on their own Updates page on phones. Employees only get items about their own work, enforced on the server.
  Admins get every other person's comments, blocked tasks, self-added tasks and unlocks as Updates; their own
  actions go only to Activity.
- Comments are optional; nothing waits for approval.

### Attendance
- Everyone who logs work types their own office in and out time each day (or taps Now in the time picker).
- The office also keeps a physical notebook; an admin compares it with the Attendance page at
  month end, outside the app (no check column, to keep the page clean).
- Only the person can enter or correct their times. Admins read them.
- A working day with any office time or any entry is "in office". A working day with neither is "absent".
  Late is judged only from a typed office-in time.
- Office start time and grace period are set in Workspace (default 9:00 am, 15 minutes). Arriving after
  the grace period is marked late (minutes counted from the start time) on Attendance and the Overview.
- The admin Attendance page opens on Everyone: one row per person for the month (days in office, late, absent,
  usual arrival, usual leaving time). A row opens that person's month. The picked person is remembered while moving between pages; a refresh returns to
  Everyone (so don't save the choice in the browser or the address). Admins only, enforced on the
  server and covered by tests.
- A person's day list has: day, in, out, time in office, time logged. No timeline bar.
- A day with attendance or logged work opens that day's log: an admin goes to the person's Team log, an
  employee to their own My day. Empty weekends, holidays and absent days aren't clickable. Back returns to the
  same person, month and filter. Employees can open only their own days (server-enforced, tested).
- Employees see their own month of attendance.
- The month has four tiles that filter the day list: In office, Late, Absent and All days (default).
- The month lists every day: each weekend day as its own "Weekend" row, each holiday with no
  attendance or work as a "Holiday" row, and each working day
  with no attendance and no work as its own "Absent" row. No leave types in v1.

### Admin views
- Overview: attendance first: present (x of n), absent (who), late (who, arrival time, minutes late); no team-hours tile.
  Layout is a roll call: four cards (In, Late, Absent, Everyone) that also filter, then one compact row per
  person who logs work (arrival, day timeline, hours logged), built to stay readable at 10 people. Rows have no
  last entry and no task counts. A month calendar sits beside it.
- Clicking a person on the Overview opens their row in place: that day's entries, read-only, with comments, as on
  Team log (the prototype's behaviour). Unlocking and day notes stay on Team log, linked from the open row.
- Overview also has Open tasks and Updates / Activity side by side. Open tasks has tabs: Open tasks, Overdue and
  Blocked, each with its count; the full list and its filters stay on Tasks.
- Task details open as a full page (brief, time by day, conversation; properties column on the right).
- New task is a quick composer: title, then pills to pick who (name and designation) and when (a date field
  with the calendar, a week from today unless changed); Enter creates it.
- Team log: any person's day, read-only, with comments. The person picker shows names and designations.
- Tasks, Attendance and CSV export of the work log and tasks (admins only).
- An admin who logs work also has My day and My tasks.

### Workspace (super admin; other admins read People only)
- Other admins see the People list (active people, each linked to their profile) and nothing else: no actions,
  no settings.
- People: add, deactivate, reset password, grant or remove admin, turn "logs work" on or off, edit email and
  designation, hand over the super admin role.
- Office name, time zone, weekend days and first day of the week; holidays, office start and grace period,
  lock rule, 12/24-hour time.
- Office logo (optional): JPG, PNG or WebP up to 5 MB, re-encoded by the server as a small PNG that keeps its
  shape and transparency. It replaces the square beside the office name and on the sign-in page, and is the
  browser tab icon. It is the one upload anyone can load without signing in.

### Holidays
- The super admin keeps a list of holidays in Workspace: a date and a name. No requests, types or balances.
- A holiday behaves like a weekend: it is labelled Holiday, nobody is expected, nobody is late or absent,
  and it never counts toward the 1-3 working day lock, even if someone worked that day.

## Later (not in v1)

- **Leave management.** Launch without it first. Later add leave requests and approval,
  leave types (casual, sick, annual) and balances, and show approved leave in
  attendance and the work log as "On leave", separate from "Absent".
