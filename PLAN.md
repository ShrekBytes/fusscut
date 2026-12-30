# Fusscut plan

Internal work log, task and attendance app for an office, replacing a shared spreadsheet. Self-hosted: each
office runs its own install with its own database, and nothing about one office is in the code (see "Office
settings" below). Free software under the AGPL-3.0 (`LICENSE`); it is first tried in one office, then
published. Design prototype: `prototype/index.html`. Terms are defined in `GLOSSARY.md`.

## Basics

- People: one super admin (the IT person who sets Fusscut up), admins (say, the managing director and a
  manager) and employees; built for a small office, readable at about ten people who log work. One employee is a manager; the designation gives no extra access.
- Roles:
  - **Employee**: sees and changes only their own work.
  - **Admin**: sees everyone's work (other admins' and the super admin's included), comments, creates,
    assigns, edits, reassigns and deletes tasks, unlocks days (their own included) and exports to Excel.
  - **Super admin**: exactly one, created at first setup. Everything an admin does, plus Workspace: adds and
    deactivates people, resets passwords, grants and removes admin rights, turns "logs work" on or off, and
    sets holidays and extra working days, office start and grace period, the lock rule and the time format. Can
    hand the role to an admin, and can choose one admin who also sets holidays and extra working days. A lost super admin password is reset with a command on the server.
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
- Fields: photo, name, designation, email and phone.
- Each person changes their own photo, name, phone and password. Only the super admin
  changes email (it is the sign-in) and designation, including their own.
- Designation is a label only. It never changes what someone can access.
- Each person picks their own accent colour (indigo by default; the full list is in `DESIGN.md`). It colours
  buttons, links and selections on their own screens only; warnings, statuses and avatars never change.
- Opened from your name or avatar (bottom of the sidebar; top bar on phones). It holds Change password and
  Sign out. Admins open a person's profile from the people list.
- Only the person and admins can see a profile or phone number. Others see at most name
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
- Desktop notifications: off until a person switches them on in their profile, for that browser. While any tab is
  open, each new Update appears once as the computer's own notification, in the Updates tab's words, even when
  Fusscut is in front. More than 3 at once, or several that came while no tab was open, are one with a count.
  Clicking opens it in a new tab and marks it read. Computers only, HTTPS only, checked once a minute; no push
  service, so nothing leaves the server. Sound and quiet hours are the computer's own settings.
- Comments are optional; nothing waits for approval.

### Attendance
- Everyone who logs work types their own office in and out time each day (or taps Now in the time picker).
- The office also keeps a physical notebook; an admin compares it with the Attendance page at
  month end, outside the app (no check column, to keep the page clean).
- Only the person can enter or correct their times. Admins read them.
- A working day with any office time or any entry is "in office". A working day with neither is "absent",
  unless approved leave covers it (see Leave). Today, someone with neither is "not in yet" until the absent
  time (set in Workspace, default 11:00 am), and absent after it. Past days are never "not in yet".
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
  with no attendance and no work as its own "Absent" row. A working day covered by approved leave is an
  "On leave" row (half days show which half), never "Absent".

### Admin views
- Overview: attendance first: present (x of n), not in yet (who), absent (who), late (who, arrival time, minutes
  late); no team-hours tile. Layout is a roll call: five cards (In, Late, Not in yet, Absent, Everyone) that also
  filter, then one compact row per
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
- Tasks and Attendance.
- Export to Excel, an icon button on Attendance, the admins' Leave page, Team log and Tasks (admins) and on stationery
  Usage (the storekeeper too). Files have the pages' numbers. Not recorded in Activity. Attendance and Usage: pick a
  month or a year and which one, starting from the one shown.
  - Attendance, everyone: a month has a summary with a graph, a register (people by days) and the daily detail; a
    year has the summary and each month's late, leave and absent days. One person: a month to print and sign, or a
    year month by month. Nobody's joining date is kept, so a year starts with the first month a person did something.
  - Usage: by person and item beside the period before, each item by month (a year), and every hand-over and office use.
  - Leave: pick a year. Everyone's balances, and each approved request with its days that year and who approved it.
    Never reasons, reject reasons or files: not every admin may read them.
  - Work log: the month of the day shown, that person's or everyone's entries, without comments and day notes.
  - Tasks: what the page shows, at once and with no dialog. The file says which filters were on.
  - One look, the Classic skin's green. A graph or colour only where it answers a question; lists have none.
- An admin who logs work also has My day and My tasks.

### Workspace (super admin; other admins read People and leave allowances)
- Five tabs: People, Leave (with holidays), Office (with office hours and the work log), Stationery and Data
  (CSV exports).
- Other admins see the People list (active people, each linked to their profile) and the leave allowances, and
  nothing else: no actions, no settings.
- People: add, deactivate, reset password, grant or remove admin, turn "logs work" on or off, edit email and
  designation, hand over the super admin role.
- Office name, time zone, weekend days and first day of the week; holidays, office start and grace period,
  absent time, lock rule, 12/24-hour time.
- Leave: the admin who also sets holidays and extra working days (they can edit those two lists and nothing
  else; the choice clears if they stop being an admin or are deactivated), the reviewer, and each person's casual, annual and sick allowance for the year (see Leave). Other
  admins can view balances but not change them.
- Stationery: the storekeeper (any active person) and the stationery approver (an admin), never the same person
  (see Stationery).
- Safety: the first aider (any active person; may also be the storekeeper) (see Safety), on the same tab as the
  stationery roles, "Stationery and safety".
- Office logo (optional): JPG, PNG or WebP up to 5 MB, re-encoded by the server as a small PNG that keeps its
  shape and transparency. It replaces the square beside the office name and on the sign-in page, and is the
  browser tab icon. It is the one upload anyone can load without signing in.

### Holidays
- The super admin keeps a list of holidays in Workspace: a date and a name, both editable. No requests, types or balances.
- A holiday behaves like a weekend: it is labelled Holiday, nobody is expected, nobody is late or absent,
  and it never counts toward the 1-3 working day lock, even if someone worked that day.

### Extra working days
- The super admin, or the one admin they choose (recorded, and told), keeps a list of extra working days in
  Workspace, beside Holidays: a date that would be off (a weekend day or a holiday) and an optional note, such as "Annual function".
  Past and future dates are allowed. Each one records who added it and when (shown on its remove button).
- The whole office works that day, and it behaves exactly like any working day: everyone who logs work is
  expected, late, not in yet and absent apply, it counts toward the 1-3 working day lock, leave on it costs a
  day, and Prev/Next stop on it. There is no choosing some people; anyone who comes in on a plain weekend can
  already record it.
- Swapping a day: a holiday may be made up on another day. Its form asks "Is this day made up later?"; the make-up
  day is an extra working day linked to it, made with it, and may be set later (the list says "No make-up day yet").
  The day off must be a working day and the make-up day a weekend day or holiday. An extra working day entered on
  its own joins the swap when its date is picked. Both days name each other wherever they are labelled: "made up on
  Sat 09 Jan", "Extra working day · making up for Thu 17 Dec". Removing the day off asks: both days, or only the
  make-up day; without its make-up day, the day off is to be made up again. A holiday that is itself a make-up day
  can't be moved or removed until that swap changes.
- Everyone who logs work gets an Update when a swap is added, its days change or it is removed, unless all its days
  have gone by and none was left to make up. A new name, and ordinary holidays and extra working days, tell nobody.
- On a holiday, the holiday stays in Holidays marked "worked", and the day shows "Extra working day · in place of
  <holiday>" everywhere; the year's holidays on the Leave page show it struck through. Removing the extra working
  day brings the holiday back.
- Adding or removing one, past or future, recomputes that day. Removed after it was worked, entries and office
  times stay and nobody turns absent.
- If the weekend days change and an extra working day no longer falls on an off day, it has no effect and the list
  marks it "no longer needed".
- Leave: a leave day counts only while it is a working day, judged against the calendar now, so a holiday (one
  given back for an extra working day, or any other) added on approved leave gives that day back, and the request
  shows it as "now a holiday". A new extra working day is never added to anyone's leave; the message confirming it
  names anyone on leave that day or on the working day before or after.
- Telling people: calendars and week strips treat it as a working day; on today, My day and Overview show one line
  for the coming 7 days naming every extra working day and holiday in them, "Sat 19 Dec: Extra working day · Annual
  function. Wed 23 Dec: Holiday · Off in place of Sat 19 Dec." Nothing else is sent, except for a swap (above). The day's own header,
  Attendance's month and exports say "Extra working day", with the holiday it is in place of or its note.

### Leave
- Anyone who logs work can make a leave request: a leave type (casual, annual, sick or other), one or more
  dates, full day or half day (first or second half), a reason, and up to 5 optional files.
- Only working days count; weekends and holidays inside the dates are skipped. A half day counts as 0.5.
- Allowance: the super admin sets each person's casual, annual and sick days per calendar year in Workspace. The office's default days a year (also set there, sitting beside Holidays) apply to anyone with none of their own for that year; changing the default never touches days already set.
  Nothing carries over. Balance = allowance minus approved and waiting requests.
- Other leave has no allowance and no limit; the person says what it is for. It still needs approval and
  never reduces casual, annual or sick.
- A request is refused if it goes over the balance (the form suggests Other leave for the extra days),
  overlaps the person's own waiting or approved leave, or costs 0 days. Past dates are allowed, locked days
  included.
- Requests are never edited: the person withdraws a waiting request at any time and sends a new one. They can
  cancel approved leave themselves until it starts; after that an admin cancels it. Cancelling returns the days.
- Approval: the super admin picks one reviewer, an admin. Until one is picked, leave requests are off and the
  Leave page says so.
  - The reviewer rejects (optional reason, read by the same people as the request's reason) or forwards the request to one or more admins,
    never the person who asked. The reviewer never approves.
  - The first approver to approve or reject settles the request.
  - The reviewer's own requests skip review: they pick the approvers when applying. Nobody decides on their
    own request.
  - If the reviewer changes, requests waiting for review move to the new one. If every approver a request went
    to is deactivated, it goes back to the reviewer.
- Statuses: waiting for review, waiting for approval, approved, rejected, withdrawn, cancelled.
- Updates: the reviewer when a request arrives, the chosen approvers when it is forwarded, the person when it
  is rejected, approved or cancelled, and the other approvers when one of them settles it. A change of allowance,
  their own or the default days, reaches the person too.
- Files: PDF, JPG, PNG or WebP, up to 5 MB each. Images are re-encoded by the server (removing camera and
  location data) and shrunk to at most 2000 px on the longer side; PDFs are kept as sent. Only the person, the reviewer and the approvers that request went to can open them, through
  a checked page, never a public link. Kept with the request and included in backups.
- Attendance: a full day of approved leave shows "On leave": nobody expects office time, it is never absent and
  it never counts toward the 1-3 working day lock. Work logged on it anyway is kept and the day still shows
  On leave. On a half day, office time is expected for the other half; a first-half day has no late check.
- Employee's Leave page: balance tiles for casual, annual and sick (remaining of total), Other leave taken this
  year, Apply for leave, a calendar of their own leave and holidays, their requests with status, and the year's
  holidays. Employees never see anyone else's leave (server-enforced, tested).
- A request's page lists, for an admin, who else has granted leave on each day asked (never waiting requests);
  the reviewer's last choice of approvers is picked for them next time.
- Admins: requests waiting on them (the reviewer also gets a With approvers list of requests others are
  deciding; approvers never see what is with the reviewer in that list), each showing the person's balance
  and their other leave in the month (marked
  on the request's calendar); a calendar of everyone's approved leave; everyone's balances.
  Any admin opens a request's page (days, type, status, and Cancel once it is approved), but only the person,
  the reviewer and the approvers it went to read its reason and files.

### Stationery
- The office's items and how many are left. Each item has a name, an optional picture (without one, a
  built-in icon the storekeeper picks), an optional unit such as box or ream, a stock in whole numbers, an optional "low at" number and a
  "Can be requested" switch. Items that can't be requested (say, calculators) are only counted. Items in the
  First aid category can't be requested, and everyone sees them in Safety (see Safety).
- Every item is in one category. An office starts with Writing and desk, Paper and files, Cards, Kitchen, Cleaning and
  Fire safety; the storekeeper makes more while adding an item, and renames or deletes any of them. Deleting one moves
  its items to Other and deletes no item. First aid and Other are always there. No sub-categories, no order of their
  own (A to Z, Other last).
- The storekeeper, one active person the super admin picks (an employee may be), is the only one who adds and
  edits items and changes stock. All admins read stock and what everyone has taken. Other employees see only
  requestable items, their own requests and what they have taken: no stock numbers, no "out of stock", nobody
  else's items (server-enforced, tested).
- Changing stock: Add, Use (both with an optional reason) and Correct count (reason required). Every change is
  kept with who, when, how many and why, including those made by approving and cancelling. Stock never goes
  below zero.
- Something can be due on an item, such as a fire extinguisher: what (Expires, Check, Refill or Service), the next
  date and, optionally, every how many months (up to 120). One date per item; things with different dates are
  separate items. Done records who and when and suggests the next date, counted from that day; with no next date
  nothing is due any more. Items due within 30 days or late are in Stock's Due list and count on the storekeeper's
  Stationery link. There is no Update for it. Admins read it; other employees never see it.
- Any active person can request a quantity of one requestable item, with an optional note, whether or not they
  log work. There is no limit per person.
- Approval: the stationery approver, one admin the super admin picks, never the storekeeper, approves the whole
  quantity or rejects it with an optional reason that only the person and the approver read. There is no
  approving fewer: the person asks again. They can't approve more than is in stock. One level only. The approver
  may decide on their own requests, as the storekeeper still hands the items over.
- Approving lowers the stock at once. The storekeeper sees a request only from then on, hands the items over and
  marks it Handed over; only then do they count as taken. Items approved but still on the shelf are not in the
  stock number, and Correct count says how many to leave out. Nothing is given without a request.
- Requests are never edited. The person withdraws one while it waits. Until it is handed over, the person or the
  storekeeper can cancel an approved one, which puts the stock back. After that it is final; things given back
  are added to stock and leave the taken count alone.
- Statuses: waiting for approval, approved, handed over, rejected, withdrawn, cancelled.
- Items are retired, and can be brought back. An item with waiting or approved requests can't be retired or made
  non-requestable until they are finished. The storekeeper can delete a retired item for good, with its stock
  changes, requests, usage and activity; this can't be undone. An incident that used a deleted item keeps its
  name and how many, as plain text.
- Both roles are needed for new requests; while either is empty or its holder is deactivated, requests are off
  and the page says so. The storekeeper can still manage stock. Open work moves to whoever holds the role now.
- Updates: the approver when a request arrives; the person when theirs is approved, rejected or cancelled by the
  storekeeper; the storekeeper when one is approved, when the person cancels an approved one, and once when an
  approval brings an item down to its "low at" number (their own stock changes they see as they make them). Handing over is not an Update.
- Pages: one Stationery link, with the tabs a person may use: My items (request, your requests, what you took
  this calendar year, earlier years selectable), Requests (the approver, with the stock and what the person took
  this year), To hand over (the storekeeper), Stock (by category; the storekeeper edits, admins read; an item shows its stock
  changes and who took it) and Usage (the storekeeper and admins). The link counts what
  waits on you and opens there, otherwise on My items. On phones it is an icon in the top bar.
- Usage: what was used in a month, or a year, by person and in total for each item (no grand total). It counts what
  was handed over, when it was handed over, and what the storekeeper recorded with Use, as Office use; corrected
  counts are not usage. A month lists those who took something, a year everyone. A graph compares each item with the
  month or year before; one not over yet says "so far", and there is no graph when nothing was used before. A
  person opens on the same month or year, an item in Stock.
- Not included: prices, suppliers, purchase orders, limits per person, lending and returns.

### Safety
The first-aid box and a record of incidents (illness, injuries, fires, near misses), so an office can show that its box
is kept and that incidents are recorded. Nothing about one office's place, laws, forms or people
is in the code.

- First-aid box: first-aid items are stationery items in the First aid category (see Stationery). The
  storekeeper keeps them as any other item: stock, low at, a date (Expires, the date printed on the pack; Check,
  for the box itself, say every 3 months), Done. Everyone sees each first-aid item, how many and its date,
  because knowing what is in the box is about health, not privacy. Whether one is low or due, its low at
  and the way into Stock are only for the storekeeper and admins, who keep it. Other items' stock
  stays hidden as before. The box is an item like the others, with a Check date; the page says who keeps it.
- An incident is a plain record, such as "had a fever and took a paracetamol" or "a fire, and these people went to
  hospital". It has no status, closing or follow-up: nothing waits on anyone.
- The first aider, one active person the super admin picks (an employee may be), is told of every incident and sees
  and may correct them all. It gives no access outside Safety. Without one, or while they are deactivated, admins
  do the same.
- Anyone with a sign-in can record an incident, whether or not they log work, at any time after it happened, for
  themselves or someone else. Everyone gets the same form, one column: what happened, kind, who was involved, items
  used, date and time (default now), where, and what was done about it. Only what happened, the kind and when
  are needed.
- Kinds: Illness, Injury, Fire or emergency, Spill or leak, Near miss or hazard, Other.
- Who was involved: people with a sign-in and/or visitors named in words, each with their own result: Not hurt,
  First aid or Hospital. "Add me" adds yourself. Until picked by hand, a result follows the kind: First aid for an
  illness or injury, else Not hurt.
- Number: INC-0001 onward, never reused. Places used before are suggested, with no default.
- Who sees an incident: whoever recorded it, the people involved, the first aider and admins; nobody else, not
  even by its address (server-enforced, tested).
- Items used: the first-aid items and how many, by name only (no stock numbers). Saving lowers the stock with a Used
  stock change that names the incident. It is never refused because stock looks too low: the incident keeps the
  real number, stock goes down to 0 at most, and the item tells the storekeeper to count it. The storekeeper gets
  an Update when an item becomes low, which never says who used it.
- Editing: whoever recorded it, the first aider and admins may correct anything, with the same form. The page says
  who edited it last and when. Changing the items moves only the difference in the stock. An edit started before
  someone else's is refused rather than undoing theirs. Notes from before incidents could be edited stay readable.
- Deleting: only the super admin, for an incident made by mistake. They are asked whether to put its items back
  in stock. Activity keeps who deleted which number and when; the number is never reused.
- Updates: the first aider, admins and the people named, when an incident is recorded. Edits tell nobody.
- Pages: one Safety link for everyone, with tabs: First-aid box, Record, and Incidents (all of them for the first
  aider and admins, newest first, with filters for kind and month; your own for anyone else).
- Export to Excel (the first aider and admins), three sheets: Incidents (every field above),
  By month (incidents by kind for each month of a year) and First-aid box (item, stock, low at, date, low, due,
  last done and by whom).
- Not included: follow-ups and closing, reports to authorities, medical records, sick leave (that is Leave), photos, a date per pack.
