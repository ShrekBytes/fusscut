# Office Portal

The office's own work log, task list and attendance record, replacing a shared Google Sheet. Privacy between people is the reason it exists.

## People

**Person**:
Anyone with a sign-in, whatever their role.
_Avoid_: User, account (in conversation; fine in code)

**Employee**:
A person without admin rights. Sees and changes only their own work, even if their designation is "manager".
_Avoid_: Member, team member, staff, normal user

**Admin**:
A person who can see everyone's work, comment on it, run tasks and unlock days. Several can exist.
_Avoid_: Owner, boss, manager

**Super admin**:
The one admin created at first setup. The only person who manages people, grants admin rights and changes Workspace settings.
_Avoid_: Owner, root, IT admin

**Logs work**:
A per-person setting, changed by the super admin, that gives a person their own work log, tasks and office time. Any person may have it, admins included.

**Designation**:
A person's job title. A label only; it never grants access.
_Avoid_: Role, position

**Deactivated**:
A person who can no longer sign in. Their history stays and still shows in past records; nothing is deleted.
_Avoid_: Deleted, removed, archived

## Work log

**Entry**:
One block of work a person did on a day: from, to, what, and optionally a task. Entries may overlap.
_Avoid_: Log line, record, row

**Day note**:
A comment about a whole day of one person's work, separate from comments on single entries.
_Avoid_: Day comment

**Comment**:
A message on an entry, a day or a task. Only its author can edit or delete it. Never locked.
_Avoid_: Note (except Day note), remark, feedback

**Lock**:
The point after which a person can no longer change a day's entries and office time. Applies to everyone who logs work, admins included.
_Avoid_: Freeze, close

**Unlock**:
An admin reopening one locked day for one person, their own included. It relocks by itself at the end of the next working day.

## Attendance

**Office time**:
The office in and out times a person types for a day.
_Avoid_: Clock in/out, punch

**In office**:
A working day on which the person has any office time or any entry.

**Late**:
An office-in time after office start plus the grace period. Judged only from a typed office-in time.

**Absent**:
A working day on which the person has no office time and no entries.
_Avoid_: Day off, leave (leave will be a separate thing later)

**Working day**:
A day that is neither one of the office's weekend days (set in Workspace) nor a holiday.

## Tasks

**Task**:
A piece of work assigned to one employee, with status, progress and a due date.
_Avoid_: Ticket, job

**Self-added task**:
A task an employee created for themselves. They may edit or delete it; on other tasks they change only status and progress.

## Feed

**Update**:
Something another person did that you should know about, with an unread state. Employees only get updates about their own work.
_Avoid_: Notification, alert

**Activity**:
The history of actions you are allowed to see, your own included. Every unlock, and every change made on an unlocked day, appears here.
_Avoid_: Log, audit trail, history
