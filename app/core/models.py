"""Fusscut data. Times of day are stored as minutes after midnight, in the office's time zone."""
from django.contrib.auth.base_user import BaseUserManager
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin
import re

from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower
from django.utils import timezone

HUES = ["teal", "plum", "ochre", "violet", "clay", "sage", "steel"]
# the accent colours a person may pick; each has its hue in app.css
ACCENTS = [("indigo", "Indigo"), ("violet", "Violet"), ("plum", "Plum"), ("rust", "Rust"), ("bronze", "Bronze"),
           ("olive", "Olive"), ("green", "Green"), ("pine", "Pine"), ("teal", "Teal"), ("blue", "Blue"),
           ("slate", "Slate"), ("graphite", "Graphite")]
# the looks a person may pick (static/css/skins.css). Standard and Classic each keep their own accent;
# Colourful has palettes instead
SKINS = [("standard", "Standard"), ("colourful", "Colourful"), ("classic", "Classic")]
# Colourful's palettes; each has its colours in skins.css
PALETTES = [("nordic", "Nordic"), ("meadow", "Meadow"), ("lavender", "Lavender"), ("lagoon", "Lagoon"), ("slate", "Slate")]
AVATARS = ["p1", "p2", "p3", "p4", "p5", "p6", "p7"]  # avatar colour classes in app.css, given out in turn
TITLES = {"mr", "mrs", "ms", "miss", "mx", "md", "mst", "mohd", "dr", "prof", "engr", "sir"}
COMMENT_MAX = 2000  # characters in a comment or day note
TOO_LONG = f"Keep it under {COMMENT_MAX:,} characters."
ACTION_MAX = 8000  # what was done about an incident: older ones hold their first aid and follow-up here


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        user = self.model(email=self.normalize_email(email).lower(), **extra)
        user.set_password(password)
        user.save()
        return user

    def create_superuser(self, email, password=None, **extra):
        extra.setdefault("role", User.SUPER)
        extra.setdefault("is_superuser", True)
        return self.create_user(email, password, **extra)

    def get_by_natural_key(self, email):
        """Sign-in ignores case: emails are stored lower case, and phones capitalise the first letter."""
        return self.get(email__iexact=(email or "").strip())


class User(AbstractBaseUser, PermissionsMixin):
    EMPLOYEE, ADMIN, SUPER = "employee", "admin", "super"
    email = models.EmailField(unique=True)
    name = models.CharField(max_length=120)
    designation = models.CharField(max_length=120, blank=True)
    role = models.CharField(max_length=10, choices=[(EMPLOYEE, "Employee"), (ADMIN, "Admin"), (SUPER, "Super admin")],
                            default=EMPLOYEE)
    logs_work = models.BooleanField(default=True)
    colour = models.CharField(max_length=8, default="p1")  # avatar colour class from the prototype
    accent = models.CharField(max_length=8, choices=ACCENTS, default="indigo")  # their own screens only
    classic_accent = models.CharField(max_length=8, choices=ACCENTS, default="green")  # the same, in the Classic skin
    skin = models.CharField(max_length=10, choices=SKINS, default="standard")  # their own screens only
    palette = models.CharField(max_length=10, choices=PALETTES, default="nordic")  # used by the Colourful skin
    phone = models.CharField(max_length=30, blank=True)
    photo_v = models.PositiveIntegerField(default=0)  # 0: no photo; bumped on each upload so the URL changes
    is_active = models.BooleanField(default=True)
    must_change_password = models.BooleanField(default=False)  # set by a temporary password
    # the leave approvers they picked last as reviewer: picked for them next time
    last_approvers = models.ManyToManyField("self", symmetrical=False, blank=True, related_name="+")

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = ["name"]
    objects = UserManager()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["role"], condition=Q(role="super"), name="one_super_admin")]

    @property
    def accent_field(self):
        """Where the accent of the skin they use is kept."""
        return "classic_accent" if self.skin == "classic" else "accent"

    @property
    def look_accent(self):
        return getattr(self, self.accent_field)

    @property
    def is_admin(self):
        """Admins and the super admin see everyone's work."""
        return self.role in (self.ADMIN, self.SUPER)

    @property
    def is_super_admin(self):
        return self.role == self.SUPER

    @property
    def initials(self):
        """Two letters for the avatar, passing over titles: "Md. Rahim Uddin" is RU, not MR."""
        words = self.name.split()
        named = [w for w in words if w.rstrip(".").lower() not in TITLES]
        return "".join(w[0] for w in named or words)[:2]

    def __str__(self):
        return self.name


class Photo(models.Model):
    """A person's profile photo, re-encoded by the server. Kept apart so loading a User never loads the image."""
    user = models.OneToOneField(User, on_delete=models.CASCADE, primary_key=True, related_name="photo")
    data = models.BinaryField()


class Logo(models.Model):
    """The office's logo (one row), re-encoded by the server. Kept apart so reading the settings never loads it."""
    data = models.BinaryField()


class Task(models.Model):
    """A piece of work assigned to one person who logs work. Its ID (T-24) is its primary key, which SQLite
    never hands out twice, so a deleted task's ID is never reused."""
    STATUS = [("todo", "To do"), ("doing", "In progress"), ("blocked", "Blocked"), ("done", "Done")]
    title = models.CharField(max_length=200)
    assignee = models.ForeignKey(User, on_delete=models.PROTECT, related_name="tasks")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=10, choices=STATUS, default="todo")
    progress = models.PositiveSmallIntegerField(default=0)
    due = models.DateField()
    done_on = models.DateField(null=True, blank=True)  # the day it was marked done
    hue = models.CharField(max_length=10, default="teal")
    brief = models.TextField(blank=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(progress__lte=100), name="task_progress_at_most_100")]

    @property
    def code(self):
        return f"T-{self.pk}"

    @property
    def self_added(self):
        """Created by the person it is assigned to. On a self-added task an employee may change everything."""
        return self.created_by_id == self.assignee_id

    @property
    def colour(self):
        return f"var(--hue-{self.hue})"

    def __str__(self):
        return f"{self.code} {self.title}"


class LiveEntries(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class Entry(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="entries")
    day = models.DateField()
    start = models.PositiveSmallIntegerField()
    end = models.PositiveSmallIntegerField()
    text = models.CharField(max_length=500)
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.SET_NULL, related_name="entries")
    deleted_at = models.DateTimeField(null=True, blank=True)  # kept for Undo

    objects = LiveEntries()
    all_objects = models.Manager()

    class Meta:
        ordering = ["day", "start", "end"]
        indexes = [models.Index(fields=["user", "day"])]
        constraints = [models.CheckConstraint(condition=Q(end__gt=models.F("start")), name="entry_end_after_start")]

    @property
    def minutes(self):
        return self.end - self.start


class EntryComment(models.Model):
    entry = models.ForeignKey(Entry, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(User, on_delete=models.CASCADE)
    created = models.DateTimeField(default=timezone.now)
    text = models.TextField()
    edited = models.DateTimeField(null=True, blank=True)  # shown as "edited"; only the author edits
    seen = models.BooleanField(default=False)  # seen by the person whose entry it is

    class Meta:
        ordering = ["created"]


class TaskComment(models.Model):
    """The task's conversation. Only the author edits or deletes a comment, at any time."""
    task = models.ForeignKey(Task, on_delete=models.CASCADE, related_name="comments")
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    text = models.TextField()
    edited = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created"]


class DayNote(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="day_notes")  # whose day
    day = models.DateField()
    author = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    text = models.TextField()
    edited = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["created"]


class Attendance(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="attendance")
    day = models.DateField()
    time_in = models.PositiveSmallIntegerField(null=True, blank=True)
    time_out = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="one_attendance_per_day")]


class Holiday(models.Model):
    day = models.DateField(unique=True)
    name = models.CharField(max_length=120)
    swap = models.BooleanField(default=False)  # the office works another day instead: `makeup`, once it is set

    @property
    def made_up(self):
        """The extra working day that makes up for this one, or None."""
        return getattr(self, "makeup", None)


class ExtraDay(models.Model):
    """An extra working day: a weekend day or holiday the whole office works, for once. On a holiday, the holiday
    stays and is shown as worked. `makes_up`: the day off it is worked instead of (a swap, `Holiday.swap`)."""
    day = models.DateField(unique=True)
    makes_up = models.OneToOneField(Holiday, null=True, blank=True, on_delete=models.SET_NULL, related_name="makeup")
    note = models.CharField(max_length=120, blank=True)
    added_by = models.ForeignKey("User", null=True, on_delete=models.SET_NULL, related_name="+")
    added = models.DateTimeField(default=timezone.now)


class Workspace(models.Model):
    """Single row of the office's settings, set by the super admin. Nothing about one office is in the code."""
    office_name = models.CharField(max_length=120, blank=True)  # shown in the sidebar and page titles
    time_zone = models.CharField(max_length=64, default="UTC")
    weekend = models.CharField(max_length=20, default="5,6")  # Python weekdays, Monday=0: Saturday and Sunday
    week_start = models.PositiveSmallIntegerField(default=0)  # Monday
    lock_days = models.PositiveSmallIntegerField(default=7)  # 1, 2, 3 working days; 7 or 31 calendar days; 9999 never
    office_start = models.PositiveSmallIntegerField(default=540)
    grace = models.PositiveSmallIntegerField(default=15)
    absent_at = models.PositiveSmallIntegerField(default=660)  # today, nobody in by this time is absent
    h12 = models.BooleanField(default=True)
    logo_v = models.CharField(max_length=12, blank=True)  # a hash of the logo, "" without one: its address
    # the admin who checks leave requests first; until there is one, leave requests are off
    leave_reviewer = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # a year's days for anyone with no allowance of their own set for it; setting one overrides these
    default_casual = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    default_annual = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    default_sick = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    # who keeps the stationery and who approves requests for it, never the same person; requests need both
    storekeeper = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    stationery_approver = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # one admin who may also set holidays and extra working days
    calendar_admin = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    # who records incidents and first aid, and sees every incident; without one the admins do
    first_aider = models.ForeignKey("User", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    @classmethod
    def get(cls):
        return cls.objects.get_or_create(pk=1)[0]

    @property
    def default_allowance(self):
        return {k: getattr(self, f"default_{k}") for k in ALLOWED_KINDS}

    @property
    def weekend_days(self):
        return frozenset(int(d) for d in self.weekend.split(",") if d.strip().isdigit())

    def office(self):
        """The office's calendar, for core.rules."""
        from zoneinfo import ZoneInfo

        from .rules import Office
        return Office(tz=ZoneInfo(self.time_zone), weekend=self.weekend_days, first=self.week_start,
                      extra=frozenset(ExtraDay.objects.values_list("day", flat=True)))


LEAVE_KINDS = [("casual", "Casual"), ("annual", "Annual"), ("sick", "Sick"), ("other", "Other")]
ALLOWED_KINDS = ("casual", "annual", "sick")  # drawn from an allowance; other leave has none


class Allowance(models.Model):
    """A person's casual, annual and sick days for one calendar year, set by the super admin. Half days allowed;
    nothing carries over."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="allowances")
    year = models.PositiveSmallIntegerField()
    casual = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    annual = models.DecimalField(max_digits=4, decimal_places=1, default=0)
    sick = models.DecimalField(max_digits=4, decimal_places=1, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "year"], name="one_allowance_per_year")]


class LeaveRequest(models.Model):
    """A person asking for time off. Never edited: a waiting one is withdrawn and sent again. While it waits for
    review it is with whoever is the reviewer now; `approvers` are the admins it was forwarded to."""
    REVIEW, APPROVAL, APPROVED, REJECTED, WITHDRAWN, CANCELLED = (
        "review", "approval", "approved", "rejected", "withdrawn", "cancelled")
    STATUS = [(REVIEW, "Waiting for review"), (APPROVAL, "Waiting for approval"), (APPROVED, "Approved"),
              (REJECTED, "Rejected"), (WITHDRAWN, "Withdrawn"), (CANCELLED, "Cancelled")]
    WAITING = (REVIEW, APPROVAL)
    HOLDS = (REVIEW, APPROVAL, APPROVED)  # take days from the balance and can't be overlapped
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="leave_requests")
    kind = models.CharField(max_length=10, choices=LEAVE_KINDS)
    other_what = models.CharField(max_length=120, blank=True)  # what other leave is for
    reason = models.TextField()
    status = models.CharField(max_length=10, choices=STATUS, default=REVIEW)
    created = models.DateTimeField(default=timezone.now)
    approvers = models.ManyToManyField(User, blank=True, related_name="+")
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided = models.DateTimeField(null=True, blank=True)  # approved, rejected, withdrawn or cancelled
    reject_reason = models.TextField(blank=True)

    class Meta:
        ordering = ["-created"]


class LeaveDay(models.Model):
    """One working day of a request: the full day or one half of it."""
    FULL, FIRST, SECOND = "full", "first", "second"
    PARTS = [(FULL, "Full day"), (FIRST, "First half"), (SECOND, "Second half")]
    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="days")
    day = models.DateField()
    part = models.CharField(max_length=6, choices=PARTS, default=FULL)

    @property
    def is_full(self):
        return self.part == self.FULL

    class Meta:
        ordering = ["day"]
        indexes = [models.Index(fields=["day"])]
        constraints = [models.UniqueConstraint(fields=["request", "day"], name="one_leave_day_per_request")]


class LeaveFile(models.Model):
    """A file sent with a request, checked and (pictures) re-encoded by the server. Kept in the database so a
    backup holds it; served only through a checked page."""
    request = models.ForeignKey(LeaveRequest, on_delete=models.CASCADE, related_name="files")
    name = models.CharField(max_length=120)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    data = models.BinaryField()

    class Meta:
        ordering = ["pk"]


# drawn in core/icons.py, shown without a picture
ITEM_ICONS = [("box", "Box"), ("pen", "Pen"), ("notebook", "Notebook"), ("paper", "Paper"), ("envelope", "Envelope"),
              ("folder", "Folder"), ("sticky", "Sticky notes"), ("clip", "Paper clip"), ("scissors", "Scissors"),
              ("tissue", "Tissue box"), ("calculator", "Calculator"), ("firstaid", "First aid"), ("cup", "Cup"),
              ("card", "Card"), ("fire", "Fire")]


class Category(models.Model):
    """Where the storekeeper sorts items in Stock. First aid and Other are not rows: an item is in First aid by its
    `first_aid`, and in Other with no category."""
    FIRST_AID, OTHER = "first-aid", "other"  # their keys, beside a row's pk
    FIXED = {FIRST_AID: ("First aid", "firstaid"), OTHER: ("Other", "box")}  # always there: name and icon
    name = models.CharField(max_length=40)
    icon = models.CharField(max_length=12, choices=ITEM_ICONS, default="box")

    class Meta:
        ordering = [Lower("name"), "pk"]
        constraints = [models.UniqueConstraint(Lower("name"), name="one_category_per_name")]

    def __str__(self):
        return self.name


class Item(models.Model):
    """A kind of thing the office keeps and counts. `stock` is what is free to give or use: an approved request has
    already left it, even before it is handed over. It always equals the sum of the item's StockChanges."""
    ICONS = ITEM_ICONS
    DUE = [("expires", "Expires"), ("check", "Check"), ("refill", "Refill"), ("service", "Service")]
    name = models.CharField(max_length=80)
    unit = models.CharField(max_length=20, blank=True)  # "box", "ream"; "" counts single things
    stock = models.PositiveIntegerField(default=0)
    low_at = models.PositiveIntegerField(null=True, blank=True)
    requestable = models.BooleanField(default=True)
    first_aid = models.BooleanField(default=False)  # its category: never requestable; everyone sees it in Safety
    category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.SET_NULL, related_name="items")
    recount = models.BooleanField(default=False)  # an incident used more than the stock said: count it
    retired = models.BooleanField(default=False)
    icon = models.CharField(max_length=12, choices=ICONS, default="box")
    picture_v = models.CharField(max_length=12, blank=True)  # a hash of the picture, "" without one: its address
    due_kind = models.CharField(max_length=8, choices=DUE, blank=True)  # with `due`, or neither
    due = models.DateField(null=True, blank=True)
    due_every = models.PositiveSmallIntegerField(null=True, blank=True)  # months from one to the next

    class Meta:
        ordering = [Lower("name"), "pk"]

    def __str__(self):
        return self.name

    @property
    def colour(self):
        return f"var(--hue-{HUES[(self.pk - 1) % len(HUES)]})"  # in order, like tasks, and for good

    @property
    def category_key(self):
        """Its category's pk as text, or the key of a fixed one."""
        return Category.FIRST_AID if self.first_aid else str(self.category_id or Category.OTHER)

    @property
    def category_name(self):
        return self.category.name if self.category else Category.FIXED[self.category_key][0]

    @property
    def low(self):
        return self.low_at is not None and self.stock <= self.low_at and not self.retired


class ItemPicture(models.Model):
    """An item's picture, re-encoded by the server. Kept apart so listing items never loads it."""
    item = models.OneToOneField(Item, on_delete=models.CASCADE, primary_key=True, related_name="picture")
    data = models.BinaryField()


class ItemRequest(models.Model):
    """A person asking for some of one item. Never edited: a waiting one is withdrawn and sent again. Approving takes
    it out of stock; only handing it over makes it taken."""
    WAITING, APPROVED, HANDED, REJECTED, WITHDRAWN, CANCELLED = (
        "waiting", "approved", "handed", "rejected", "withdrawn", "cancelled")
    STATUS = [(WAITING, "Waiting"), (APPROVED, "Approved"), (HANDED, "Handed over"), (REJECTED, "Rejected"),
              (WITHDRAWN, "Withdrawn"), (CANCELLED, "Cancelled")]
    OPEN = (WAITING, APPROVED)
    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="item_requests")
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="requests")
    quantity = models.PositiveIntegerField()
    note = models.CharField(max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=STATUS, default=WAITING)
    created = models.DateTimeField(default=timezone.now)
    decided_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided = models.DateTimeField(null=True, blank=True)  # approved or rejected
    reject_reason = models.TextField(blank=True)
    closed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    closed = models.DateTimeField(null=True, blank=True)  # handed over, withdrawn or cancelled

    class Meta:
        ordering = ["-created", "-pk"]


class StockChange(models.Model):
    """One rise or fall in an item's stock. This is the register: never edited, and deleted only with its item."""
    FIRST, ADD, USE, CORRECT, OUT, BACK = "first", "add", "use", "correct", "out", "back"
    KINDS = [(FIRST, "First count"), (ADD, "Added"), (USE, "Used"), (CORRECT, "Corrected"), (OUT, "Approved"),
             (BACK, "Put back")]
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="changes")
    by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=8, choices=KINDS)
    delta = models.IntegerField()
    after = models.PositiveIntegerField()  # the stock it left
    why = models.CharField(max_length=200, blank=True)
    request = models.ForeignKey(ItemRequest, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    # the incident the items were used for; `why` names it too, so a deleted one is still known
    incident = models.ForeignKey("Incident", null=True, blank=True, on_delete=models.SET_NULL, related_name="changes")
    first_aid = models.BooleanField(default=False)  # for an incident: shown without who recorded it

    class Meta:
        ordering = ["-created", "-pk"]


class ItemDone(models.Model):
    """What was due on an item, done: refilled, checked, serviced, or replaced before it expired."""
    SAID = {"expires": "Replaced", "check": "Checked", "refill": "Refilled", "service": "Serviced"}
    item = models.ForeignKey(Item, on_delete=models.PROTECT, related_name="done")
    by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    kind = models.CharField(max_length=8, choices=Item.DUE)
    due = models.DateField()  # the date it was due

    class Meta:
        ordering = ["-created", "-pk"]

    @property
    def said(self):
        return self.SAID[self.kind]


class Incident(models.Model):
    """A record of something that hurt someone, or nearly did, or could. Its number (INC-0007) is its primary key,
    which SQLite never hands out twice, so a deleted incident's number is never reused. It has no status: nothing
    waits on anyone."""
    KINDS = [("illness", "Illness"), ("injury", "Injury"), ("fire", "Fire or emergency"), ("spill", "Spill or leak"),
             ("near_miss", "Near miss or hazard"), ("other", "Other")]
    kind = models.CharField(max_length=10, choices=KINDS)
    happened = models.DateTimeField()
    place = models.CharField(max_length=120, blank=True)
    what = models.TextField()  # what happened
    action = models.TextField(blank=True)  # what was done about it
    reported_by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    edited_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    edited = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-happened", "-pk"]

    @property
    def code(self):
        return f"INC-{self.pk:04d}"

    def __str__(self):
        return self.code


class IncidentPerson(models.Model):
    """Someone involved in an incident, and what it meant for them: a person with a sign-in, or a visitor named in
    words. `result` is empty only where an older record never said."""
    OK, FIRST_AID, HOSPITAL = "ok", "first_aid", "hospital"
    RESULTS = [(OK, "Not hurt"), (FIRST_AID, "First aid"), (HOSPITAL, "Hospital")]  # least serious first
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="involved")
    user = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=80, blank=True)  # a visitor's
    result = models.CharField(max_length=10, choices=RESULTS, blank=True)

    class Meta:
        ordering = ["pk"]
        constraints = [models.UniqueConstraint(fields=["incident", "user"], name="once_per_incident")]

    @property
    def said(self):
        return self.user.name if self.user else self.name


class IncidentItem(models.Model):
    """First-aid items used for an incident. `quantity` is what was really used; `taken` what left the stock, which
    is less when the stock said there were fewer. A line taken off as wrong put `taken` back and is kept, unseen."""
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="items")
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    name = models.CharField(max_length=80)  # kept when the item is deleted
    unit = models.CharField(max_length=20, blank=True)
    quantity = models.PositiveIntegerField()
    taken = models.PositiveIntegerField()
    by = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    removed = models.DateTimeField(null=True, blank=True)
    removed_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["created", "pk"]


class IncidentNote(models.Model):
    """A note on an incident from before incidents could be edited: still read, no longer added."""
    incident = models.ForeignKey(Incident, on_delete=models.CASCADE, related_name="notes")
    author = models.ForeignKey(User, on_delete=models.PROTECT, related_name="+")
    created = models.DateTimeField(default=timezone.now)
    text = models.TextField()

    class Meta:
        ordering = ["created", "pk"]


def lit(s):
    """Text typed by someone (a task title), made safe to put in an Activity's text: braces stay braces."""
    return s.replace("{", "{{").replace("}", "}}")


_WORDS = re.compile(r"\{\{|\}\}|\{(who|whose)\}")


class Activity(models.Model):
    """Feed item. `subject` is the person whose work it is about; members only ever see their own.

    `text` names the subject only through {who} ("Farhan Islam", or "you") and {whose} ("Farhan Islam's", "your", or
    "their own"/"your own" when people act on their own work), so each viewer reads it from where they stand.
    Typed text inside it goes through `lit`."""
    COMMENT, UNLOCK, LOCK, CHANGE = "comment", "unlock", "lock", "change"
    TASK, BLOCKED, SELF_ADDED = "task", "blocked", "self_added"
    LEAVE, STATIONERY, SAFETY = "leave", "stationery", "safety"
    KINDS = [(COMMENT, "Comment"), (UNLOCK, "Unlock"), (LOCK, "Lock again"), (CHANGE, "Change on an unlocked day"),
             (TASK, "Task change"), (BLOCKED, "Task blocked"), (SELF_ADDED, "Self-added task"),
             (LEAVE, "Leave"), (STATIONERY, "Stationery"), (SAFETY, "Safety")]
    NAMED = (LEAVE, STATIONERY, SAFETY)  # an Update only for the people in `notify`
    ADMIN_UPDATES = (COMMENT, UNLOCK, BLOCKED, SELF_ADDED)  # what admins get as Updates from others
    kind = models.CharField(max_length=12, choices=KINDS)
    actor = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    subject = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    text = models.CharField(max_length=300)
    task = models.ForeignKey(Task, null=True, blank=True, on_delete=models.SET_NULL)
    entry = models.ForeignKey(Entry, null=True, blank=True, on_delete=models.SET_NULL)
    leave = models.ForeignKey(LeaveRequest, null=True, blank=True, on_delete=models.SET_NULL)
    item_request = models.ForeignKey(ItemRequest, null=True, blank=True, on_delete=models.SET_NULL)
    item = models.ForeignKey(Item, null=True, blank=True, on_delete=models.SET_NULL)  # an item that became low
    incident = models.ForeignKey(Incident, null=True, blank=True, on_delete=models.SET_NULL)  # kept once deleted
    day = models.DateField(null=True, blank=True)
    created = models.DateTimeField(default=timezone.now)
    read_by = models.ManyToManyField(User, blank=True, related_name="+")
    notify = models.ManyToManyField(User, blank=True, related_name="+")  # NAMED kinds: the only people it is an Update for
    nameless = models.BooleanField(default=False)  # the text stands alone: who did it isn't said (first aid used, days swapped)

    class Meta:
        ordering = ["-created"]

    def line(self, viewer):
        """The whole line in plain words, with who did it."""
        return self.wording(viewer) if self.nameless else f"{self.actor.name} {self.wording(viewer)}"

    def wording(self, viewer):
        """The text as `viewer` reads it."""
        mine, own = self.subject_id == viewer.pk, self.actor_id == self.subject_id

        def word(m):
            if m[0] in ("{{", "}}"):
                return m[0][0]
            if m[1] == "who":
                return "you" if mine else self.subject.name
            if own:
                return "your own" if mine else "their own"
            return "your" if mine else f"{self.subject.name}'s"
        return _WORDS.sub(word, self.text)


class Unlock(models.Model):
    """An admin reopened a locked day for one person (their own included). Open until the end of `until`."""
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    day = models.DateField()
    by = models.ForeignKey(User, on_delete=models.CASCADE, related_name="+")
    until = models.DateField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["user", "day"], name="one_unlock_per_day")]
