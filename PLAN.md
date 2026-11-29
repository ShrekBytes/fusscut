# Office Portal plan

Address: `portal.med-iglobal.com`

Internal work log, task and attendance app for the office, replacing the Google Sheet.
Self-hosted on the office Linux server next to ERPNext (separate container, port and data).
Design prototype: `prototype/index.html`.

## Basics

- People: the owner (boss) plus about 3 employees. One employee is a manager who also logs work.
- Sign-in: email and password. The boss has no Google account.
- Passwords: the boss adds people and can reset a password to a temporary one. The person chooses their
  own at first sign-in. Everyone, the boss included, can change their own (current password, then the
  new one twice, at least 8 characters).
- Time zone: Asia/Dhaka.
- Week: starts Sunday. Friday and Saturday are the weekend and are shown as weekend everywhere (work log, calendars, attendance).
- Privacy is the reason for the build: an employee never sees another employee's log, tasks or attendance. This is enforced on the server and covered by tests, not only hidden on screen.

## v1 (launch)

### Profile
- Fields: photo, name, designation, email, phone, and an optional emergency contact (name and phone).
- Each person changes their own photo, name, phone, emergency contact and password. Only the boss changes
  email (it is the sign-in) and designation, including their own.
- Designation is a label only. It never changes what someone can access.
- Opened from your name or avatar (bottom of the sidebar; top bar on phones). It holds Change password and
  Sign out. The boss opens a person's profile from Workspace.
- Only the person and the boss can see a profile, phone number or emergency contact. Others see at most name
  and photo, where the app already shows them. Enforced on the server and covered by tests.
- Photos: JPG, PNG or WebP up to 5 MB. The server checks the file, re-encodes it as a small square (removing
  camera and location data) and serves it only to signed-in users allowed to see it. No photo shows initials.

### Work log (employees)
- One day at a time: date tile, week strip (Sun–Sat, Fri/Sat marked weekend), month calendar.
- Entries: start, end, what was done, optional task. Overlapping entries are allowed (people multitask).
- Breaks between entries show as a dashed gap with "Add work".
- No timer (removed from the sidebar 2026-11-26 to keep the page clean). Entries are typed: from, to, what, optional task.
- Entries and office in/out times lock together. The boss picks the period in Workspace: 1, 2 or 3
  working days, 1 week (default), 1 month, or never. The boss can unlock a day.
  For 1-3 working days, only later days the person worked count: weekends, holidays and days off
  (no attendance and no work) do not. Today counts once something is entered. 1 week and 1 month are
  calendar time (7 and 31 days).

### Tasks
- The boss creates and assigns tasks.
- Employees can also add tasks for themselves; the boss sees these tagged "Self-added".
- Status, progress, due date, comments. No time estimates.

### Comments
- The boss and the employee can both comment: on a single entry, as a note on a whole day, and on a task. Employees only on their own work.
- Updates (what others did that you should know about, with unread state) and Activity (history) are two tabs.
  The boss sees them on the Overview. Employees see them in the lower part of the left sidebar on desktop,
  and on their own Updates page on phones. Employees only get items about their own work, enforced on the server.
- Comments are optional; nothing waits for approval.

### Attendance
- Employees type their own office in and out time each day (or tap Now).
- The office also keeps a physical notebook; the boss compares it with the Attendance page at
  month end, outside the app (no check column, to keep the page clean).
- Only the employee can enter or correct their times. The boss reads them.
- Office start time and grace period are set in Workspace (default 9:00 am, 15 minutes). Arriving after
  the grace period is marked late (minutes counted from the start time) on Attendance and the Overview.
- The boss's Attendance page opens on Everyone: one row per person for the month (days in office, late, days
  off, usual arrival, usual leaving time). A row opens that person's month. The picked person is remembered while moving between pages; a refresh returns to
  Everyone (so don't save the choice in the browser or the address). Boss only, enforced on the
  server and covered by tests.
- A person's day list has: day, in, out, time in office, time logged. No timeline bar.
- A day with attendance or logged work opens that day's log: the boss goes to the person's Team log, an
  employee to their own My day. Empty weekends, holidays and days off aren't clickable. Back returns to the
  same person, month and filter. Employees can open only their own days (server-enforced, tested).
- Employees see their own month of attendance.
- The month has four tiles that filter the day list: In office, Late, Days off and All days (default).
- The month lists every day: each Friday and Saturday as its own "Weekend" row, each holiday with no
  attendance or work as a "Holiday" row, and each working day
  with no attendance and no work as its own "Day off" row. No leave types in v1.

### Boss views
- Overview: attendance first: present (x of n), absent (who), late (who, arrival time, minutes late); no team-hours tile.
  Layout is a roll call: four cards (In, Late, Absent, Everyone) that also filter, then one compact row per
  person (arrival, day timeline, hours logged), built to stay readable at 10 people. Rows have no last entry
  and no task counts. A month calendar sits beside it.
- Overview also has Open tasks (with how many are open and overdue) and Updates / Activity.
- Task details open as a full page (brief, time by day, conversation; properties column on the right).
- New task is a quick composer: title, then pills to pick who and when; Enter creates it.
- Team log: any person's day, read-only, with comments.
- Tasks, Attendance, Workspace (people, roles, permissions, holidays, CSV export of the work log and tasks).
  CSV export is for the boss only.

### Holidays
- The boss keeps a list of holidays in Workspace: a date and a name. No requests, types or balances.
- A holiday behaves like a weekend: it is labelled Holiday, nobody is expected, nobody is late or absent,
  and it never counts toward the 1-3 working day lock, even if someone worked that day.

## Later (not in v1)

- **Leave management.** Launch without it first. Later add leave requests and approval,
  leave types (casual, sick, annual) and balances, and show approved leave in
  attendance and the work log instead of the plain "day off" gap.
