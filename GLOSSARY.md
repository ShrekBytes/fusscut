# Fusscut

The office's own work log, task list and attendance record, replacing a shared Google Sheet. Privacy between people is the reason it exists.

## People

**Person**:
Anyone with a sign-in, whatever their role.
_Avoid_: User, account (in conversation; fine in code)

**Employee**:
A person without admin rights. Sees and changes only their own work, even if their designation is "manager". The exceptions are the storekeeper, within stationery, and the first aider, within incidents.
_Avoid_: Member, team member, staff, normal user

**Admin**:
A person who can see everyone's work, comment on it, run tasks and unlock days. Several can exist.
_Avoid_: Owner, boss, manager

**Super admin**:
The one admin created at first setup. The only person who manages people, grants admin rights and changes Workspace settings. The one exception is holidays and extra working days, which one admin they choose may also set.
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
_Avoid_: Note (except Day note and Incident note), remark, feedback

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
A working day on which the person has no office time, no entries and no leave. Today only counts once the absent time has passed.
_Avoid_: Day off, leave (leave is a separate thing)

**Not in yet**:
Today, before the absent time, for a person with no office time, no entries and no leave.
_Avoid_: Pending, expected, late

**Absent time**:
The time of day, set in Workspace, after which someone not yet in counts as absent today.

**Working day**:
A day that is neither one of the office's weekend days (set in Workspace) nor a holiday, or that is an extra working day.

**Extra working day**:
A weekend day or holiday on which the whole office works, for once, with an optional note. It behaves exactly like any other working day. On a holiday it is shown "in place of" that holiday, which stays in the list marked worked. A day off given back for it is an ordinary holiday; the two are not linked.
_Avoid_: Office day, make-up day, swap, working weekend

## Leave

**Leave request**:
A person asking for time off: a leave type, one or more dates, full or half day, and a reason. Only people who log work can make one.
_Avoid_: Application, apply (as a noun), leave form

**Leave type**:
Casual, annual, sick or other. Casual, annual and sick draw from an allowance; other does not.

**Other leave**:
Leave outside the allowance, where the person says what it is for. It has no limit and still needs approval.
_Avoid_: Unpaid leave, special leave (unless the person writes that)

**Allowance**:
The number of casual, annual or sick days a person may take in a calendar year, set per person by the super admin. Anyone without their own for a year gets the office's default days. Nothing carries over.
_Avoid_: Quota, entitlement, allocation

**Balance**:
What is left of an allowance this year.

**Half day**:
Leave for the first half or the second half of one working day. Counts as half a day.

**Reviewer**:
The admin the super admin chooses to check leave requests first. Can reject a request or forward it to approvers, never approve it. Their own requests skip review and go straight to approvers they pick.
_Avoid_: Main reviewer, checker

**Approver**:
An admin the reviewer forwards a request to. A request may go to several; the first one to approve or reject settles it.
_Avoid_: Main approver, final reviewer

**On leave**:
A working day covered by approved leave. Never counted as absent.
_Avoid_: Off, away, absent

## Stationery

**Item**:
A kind of thing the office keeps and counts, such as pens, tissue boxes or calculators. Not one single pen.
_Avoid_: Product, asset, article

**Stock**:
How many of an item the office has left to give or use. Never below zero. Only the storekeeper and admins see it, except a first-aid item's, which everyone sees.
_Avoid_: Inventory, balance (that is leave)

**First-aid item**:
An item kept for first aid, such as bandages or burn cream. Never requestable. Everyone sees its stock and its date, because knowing what is in the box is about health, not privacy; whether it is low or due is for the storekeeper and admins. It is used through an incident.
_Avoid_: Medicine, medical supply

**Requestable**:
An item people may ask for. Other items are only counted, and only the storekeeper and admins see them.
_Avoid_: Handoverable, public

**Item request**:
A person asking for a quantity of one requestable item, with an optional note. Anyone may make one, whether or not they log work.
_Avoid_: Application, order, requisition

**Storekeeper**:
The one person the super admin chooses to keep the items and their stock, and to hand over what is approved. May be an employee; it gives no access outside stationery.
_Avoid_: Staff, record keeper, stock manager

**Stationery approver**:
The one admin the super admin chooses to approve or reject item requests. Separate from leave's reviewer and approvers, though it may be the same person. Never the storekeeper. May decide on their own item requests.
_Avoid_: Reviewer, approver (alone; those are leave)

**Handed over**:
An approved item request whose items the storekeeper has given to the person. Stock drops earlier, on approval.
_Avoid_: Delivered, issued, collected

**Taken**:
What has been handed over to a person, counted per item. Approved items not yet handed over are not taken.
_Avoid_: Used, received

**Office use**:
Stock the storekeeper recorded with Use: used without a request, so it is nobody's in particular.
_Avoid_: Shared, general, unassigned

**Usage**:
What was taken plus office use in a month or year, counted per item. Corrected counts are not usage.
_Avoid_: Consumption, spending

**Stock change**:
One recorded rise or fall in an item's stock: who, when, how many and why.
_Avoid_: Transaction, movement, adjustment

**Low**:
An item whose stock has fallen to the number the storekeeper set for it, or below. Items without that number are never low.
_Avoid_: Running out, reorder level

**Due**:
An item to check, refill, service or replace within 30 days, or already late. The storekeeper sets what, its date and, if it repeats, every how many months. One date for the whole item. Items without a date are never due.
_Avoid_: Maintenance, expiry (alone; not everything due expires)

**Done**:
What was due on an item, recorded by the storekeeper with who and when. It sets the next date and changes no stock.
_Avoid_: Completed, renewed

**Retired**:
An item the office no longer keeps. It leaves the lists but stays in past records, and can be brought back. Only a retired item can be deleted, which removes its records too.
_Avoid_: Deleted, archived, deactivated (that is people)

## Incidents

**Incident**:
Something that hurt someone, or nearly did, or could: an injury or ill health, a near miss, an unsafe condition, a spill or leak, a fire or emergency, or other. Anyone may report one, whether or not they log work. Numbered from INC-0001, never reused. Seen by whoever reported it, the people involved, the first aider and admins. Never edited by the person who reported it; later facts are incident notes.
_Avoid_: Incident report (the record is more than the report), incident entry, entry, accident

**First aider**:
The one person the super admin chooses to record incidents and the first aid given, and to see every incident. May be an employee; it gives no access outside incidents.
_Avoid_: Medic, nurse, safety officer

**Person involved**:
Someone hurt or affected by an incident: a person with a sign-in, or a visitor or contractor named in words. Sees the incident.
_Avoid_: Victim, patient

**Incident note**:
A dated fact added to an incident after it was reported, by the first aider, an admin or a person involved. Never edited or deleted.
_Avoid_: Comment (those can be edited), update, addendum

**Items used**:
The first-aid items and how many were used for an incident. Recording them lowers stock, even long afterwards, and is never refused because the stock looks too low.
_Avoid_: Issued, consumed

**Follow-up**:
What an admin decides must be done after an incident so it does not happen again: why it happened, what will be done, by whom, by when, and when it was done. Overdue once its date passes without a done date.
_Avoid_: CAPA, corrective action (alone)

**Closed**:
An incident that needs nothing more. One with a follow-up closes only once the follow-up is done.
_Avoid_: Resolved, finished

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

**Desktop notification**:
A new update shown by the computer itself while Fusscut is open in a browser tab. Each person switches it on in their own browser. It is a way to show an update, not another kind of item.
_Avoid_: Push, alert

**Activity**:
The history of actions you are allowed to see, your own included. Every unlock, and every change made on an unlocked day, appears here.
_Avoid_: Log, audit trail, history
