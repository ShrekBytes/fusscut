---
name: Fusscut
description: The office's private work log, task list and attendance record.
colors:
  accent: "oklch(.54 .105 278)"
  accent-deep: "oklch(.48 .10 278)"
  accent-wash: "oklch(.965 .018 278)"
  paper: "#ffffff"
  sidebar-paper: "#fafafa"
  soft-surface: "#f7f7f9"
  ink: "#24242a"
  muted-ink: "#666672"
  hairline: "#efeff2"
  rule: "#e2e2e7"
  hover-tint: "oklch(.968 .006 280)"
  hover-tint-strong: "oklch(.948 .008 280)"
  hover-edge: "oklch(.83 .014 280)"
  warm: "oklch(.52 .075 70)"
  warm-wash: "oklch(.972 .025 85)"
  absent: "oklch(.50 .055 330)"
  absent-wash: "oklch(.962 .014 330)"
  blocked: "oklch(.54 .105 25)"
  blocked-wash: "oklch(.958 .02 25)"
  status-todo: "oklch(.52 .012 280)"
  status-doing: "oklch(.50 .075 240)"
  status-done: "oklch(.50 .075 160)"
  hue-teal: "oklch(.62 .075 190)"
  hue-plum: "oklch(.58 .09 350)"
  hue-ochre: "oklch(.70 .09 85)"
  hue-violet: "oklch(.56 .09 300)"
  hue-clay: "oklch(.63 .085 50)"
  hue-sage: "oklch(.64 .07 150)"
  hue-steel: "oklch(.58 .055 235)"
  hue-rest: "oklch(.75 .01 280)"
  av-teal: "oklch(.55 .075 195)"
  av-clay: "oklch(.55 .085 60)"
  av-violet: "oklch(.54 .095 300)"
  av-ochre: "oklch(.55 .085 80)"
  av-plum: "oklch(.54 .095 350)"
  av-sage: "oklch(.54 .075 150)"
  av-steel: "oklch(.54 .055 240)"
  bubble: "#f3f3f6"
  track: "#ebebf0"
  track-strong: "#d4d4dc"
  timeline: "#dfe1ee"
  timeline-gap: "#c9cce0"
  dot-ring: "oklch(.80 .01 280)"
  ink-nav: "#45454c"
  ink-status: "#4a4a54"
  ink-quiet: "#5f5f69"
typography:
  display:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "40px"
    fontWeight: 600
    lineHeight: 1
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "32px"
    fontWeight: 600
    lineHeight: 1.1
    letterSpacing: "-0.02em"
  title:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 600
    lineHeight: 1.25
  body:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.5
  ui:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "14px"
    fontWeight: 500
    lineHeight: 1.4
  label:
    fontFamily: "IBM Plex Sans, Noto Sans Bengali, system-ui, sans-serif"
    fontSize: "13px"
    fontWeight: 400
    lineHeight: 1.5
rounded:
  day: "8px"
  field: "10px"
  control: "12px"
  surface: "14px"
  pill: "999px"
spacing:
  xs: "4px"
  sm: "8px"
  md: "12px"
  lg: "16px"
  xl: "24px"
  page-top: "clamp(24px, 3.2vw, 44px)"
  page-side: "clamp(16px, 3.2vw, 48px)"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.paper}"
    fontSize: "15px (14px for the 34px form size)"
    fontWeight: 500
    rounded: "{rounded.control}"
    padding: "0 16px (0 12px small)"
    height: "42px (34px small)"
  button-primary-hover:
    backgroundColor: "{colors.accent-deep}"
  button-ghost:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    fontSize: "15px (14px for the 34px form size)"
    fontWeight: 500
    rounded: "{rounded.control}"
    padding: "0 16px (0 12px small)"
    height: "42px (34px small)"
  button-ghost-hover:
    backgroundColor: "{colors.hover-tint}"
  icon-button:
    backgroundColor: "transparent"
    textColor: "{colors.muted-ink}"
    rounded: "{rounded.control}"
    size: "38px"
  field:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "9px 11px"
    height: "42px"
  task-chip:
    backgroundColor: "task hue mixed 12% into white"
    textColor: "task hue mixed 55% into ink"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "3px 10px"
  pill-warm:
    backgroundColor: "{colors.warm-wash}"
    textColor: "{colors.warm}"
    typography: "{typography.label}"
    rounded: "{rounded.pill}"
    padding: "1px 9px"
  side-card:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.surface}"
    padding: "16px 18px"
  entry-row:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.control}"
    padding: "18px 20px"
  week-day:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "10px 12px 11px"
  week-day-selected:
    backgroundColor: "{colors.accent-wash}"
  nav-item-current:
    backgroundColor: "{colors.paper}"
    textColor: "{colors.ink}"
    rounded: "{rounded.day}"
    padding: "0 12px"
    height: "42px"
---

# Design System: Fusscut

This document describes the Standard skin; the two others are in Skins, near the end. The stylesheet is `app/static/css/app.css`. Its custom properties are these tokens with the same names (`--accent`, `--hue-teal`, `--r-control` and so on); type sizes are `--t-*` (see Typography). Change a value here and there together.

## Overview

**Creative North Star: "The Well-Kept Desk"**

Fusscut should feel like a clean shared desk at the start of the day: everything in its place, nothing left lying around, and the day's work easy to pick up. It is light office software, not a dashboard and not a poster. White paper, a pale sidebar, ink text, and one soft indigo used only where you act or what you have picked. Everything else that carries colour (people, tasks, weekdays, warnings) uses the same muted, low-chroma family, so the page feels soothing even when it is full.

Components are soft but exact: gently rounded corners, faint 1 px outlines and barely-there shadows, with precision coming from exact alignment, times set in tabular numerals and a strict type scale rather than from hard edges or strong contrast. Density is moderate. People spend all day with this app, so structure comes from typography, spacing and hairlines, never from boxes inside boxes. When something needs to look cleaner, remove captions and repeated labels; never remove data, columns or features.

The rejected directions are part of the system: the black-sidebar "poster" look with heavy ink rules, a grey canvas filled with identical white shadowed cards, bright Tailwind blue with Inter, and anything that reads as generic AI output (coloured stripes on card edges, tinted pills with dots, decorative chevrons).

**Key Characteristics:**
- White paper, pale sidebar, ink text; one soft indigo for action and selection only
- One low-chroma OKLCH family for every other colour; nothing bright or saturated
- Faint 1 px hairlines, gently rounded 8 to 14 px corners, exact alignment, tabular numbers
- A strict ten-step type scale, IBM Plex Sans with Noto Sans Bengali for Bangla
- The same patterns everywhere: one date header, one task line, one person picker, one side-card style

## Colors

A calm, almost monochrome office palette: ink on white, with soft muted hues that tell things apart without shouting.

### Primary
- **Accent choice:** indigo is the default. Each person may pick violet, plum, rust, bronze, olive, green, pine, teal, blue, slate or graphite on their profile; only the hue and chroma (`--accent-h`, `--accent-c`) move, so lightness and contrast stay (white on every accent is 4.8:1 or better). The wash, the button shadow and the entry timeline follow. Where this document says indigo, it means the person's accent. Signed-out pages stay indigo.
- **Quiet Indigo** (accent): primary buttons, links, the selected day, the selected calendar date, focus outlines, unread dots and the active tab underline. It also marks the brand square, the Add work button and the small "has entries" dots in the calendar. Nothing else.
- **Deep Indigo** (accent-deep): hover and pressed state of filled indigo controls.
- **Indigo Wash** (accent-wash): background of a selected item, such as the picked day in the week strip.

### Secondary
- **Warm Notice** (warm, warm-wash): warnings only: Late, and Due today or tomorrow.
- **Soft Mauve** (absent, absent-wash): Absent days and leave.
- **Muted Brick** (blocked, blocked-wash): the Blocked task status, errors and overdue. It is a muted red, never a bright one.

### Tertiary
- **Identity hues** (hue-teal, hue-plum, hue-ochre, hue-violet, hue-clay, hue-sage, hue-steel): one per task swatch and stationery icon, assigned in order. Avatars use the same hues a step darker (av-teal, av-clay, av-violet, av-ochre, av-plum, av-sage, av-steel; a person's colour class p1 to p7 picks them in that order, and new people take them in turn) so their initials are always white. Weekday dots use the same family (d0 Sunday to d6 Saturday), with hue-rest on the office's weekend days, whichever they are.
- **Status inks** (status-todo, status-doing, status-done): the shaped status icons for To do, In progress and Done.

### Neutral
- **Paper** (paper): page background, entry rows, inputs, ghost buttons.
- **Sidebar Paper** (sidebar-paper): the left navigation.
- **Soft Surface** (soft-surface): comment bubbles, quiet buttons, the task picker pill.
- **Ink** (ink): all primary text.
- **Muted Ink** (muted-ink): secondary text, captions and times. It stays at 4.5:1 or better against white.
- **Hairline** (hairline) and **Rule** (rule): dividers and component outlines; rule is the stronger of the two.
- **Hover Tint** (hover-tint, hover-tint-strong, hover-edge): the only hover colours.
- **Supporting greys**: a few one-job greys kept from the prototype, such as bubble (comment bubbles), track (empty part of a progress bar), track-strong (a switch that is off), timeline and timeline-gap (the entry timeline), dot-ring (an entry dot with no task), ink-nav (sidebar links), ink-status (task status labels) and ink-quiet (small bylines). The stylesheet lists the rest. Each does one job; fold them into the neutrals when a screen is next redesigned rather than adding more.

### Named Rules
**The One Meaning Rule.** Every colour means exactly one thing. Indigo is action or selection, warm is a warning, mauve is absence, brick is blocked, error or overdue. A colour is never reused for decoration.

**The Soothing Palette Rule.** New colours join the low-chroma OKLCH family (chroma about .07 to .10 for inks, about .02 for washes). Bright or saturated colours are never introduced, including bright red and bright blue.

**The Dot, Not Stripe Rule.** Colour sits in dots, swatches, avatars, chips and progress bars. Never on coloured left or top edges of cards and rows, and never in stripe or hatch patterns.

## Typography

**Body Font:** IBM Plex Sans (with system-ui, Segoe UI and sans-serif fallbacks)
**Bangla:** Noto Sans Bengali, loaded only for Bangla characters
**Display Font:** the same family; hierarchy comes from size and weight, not a second face.

**Character:** One sober, slightly technical sans for everything, with real Bangla support. Both are self-hosted; no font is ever fetched from Google or any other third party.

### Hierarchy
- **Display** (600, 40 px, line-height 1): the day's logged total in the page header.
- **Headline** (600, 32 px desktop and 26 px phone, line-height 1.1): page and task titles.
- **Title** (600, 16 px): section headings inside a page and side-card headings, such as "Office time", and task card titles; the counts and links beside a heading are 14 px.
- **Rows** (15 px): the text of table and list rows (Tasks, Attendance days, Time logged, People, Holidays), settings labels (500) and profile values (500).
- **Body** (400, 16 px, line-height 1.5): entry text, comments and form fields (16 px on phones so iOS does not zoom).
- **UI** (500, 14 px): buttons, navigation, tabs, menus.
- **Dates:** the day of the month is always two digits (01 Dec, Tue 01, 09), in date tiles, the week strip, the calendar and running text.
- **Label** (400, 13 px): times, durations, captions, chips, pills, the Self-added tag and profile field names. 12 px for the smallest calendar and strip labels; 11 px only for avatar initials.

### Named Rules
**The Ten Sizes Rule.** Only these sizes exist: 12, 13, 14, 15, 16, 18, 22, 26, 32, 40 (11 for initials). Every size is a token; a literal pixel font size is a bug. The tokens are `--t-small` 12, `--t-label` 13, `--t-ui` 14, `--t-body-s` 15, `--t-body` 16, `--t-lead` 18, `--t-subhead` 22, `--t-headline-s` 26, `--t-headline` 32, `--t-display` 40 and `--t-initials` 11.

**The Tabular Time Rule.** Times, durations and counts use tabular numerals so columns of times line up.

## Layout

- The app is a left sidebar (272 px, 236 px in narrow windows, resizable) and a main column. On phones the sidebar becomes a slim top bar and navigation moves to a bottom tab bar.
- Main content: top padding clamp(24px, 3.2vw, 44px), side padding clamp(16px, 3.2vw, 48px), max width 1240 px. Every page uses these exact values.
- Leave is mauve, the absent colour: an approved request's status pill and its first day's tile are absent-wash. Each leave type has one soft hue, shown in its name (never a dot beside it), its balance bar and its days in your month: Casual teal, Annual violet, Sick clay, Other grey (`.k-casual` and so on, `--k`). A request's status is a pill: waiting warm, approved mauve, rejected red, withdrawn and cancelled grey. The balance on the Leave page is Attendance's tiles: All leave, then one per type, each saying what is left (or taken) with taken and waiting under it; picking one filters your requests and the month to that type. The Leave page: the title (or, for an admin reading someone, their avatar, name and designation, with Everyone's leave on the right) and Apply for leave, the tiles, then your requests as Attendance-style rows and under them the month as the admins' big calendar (your leave written in, in its type's hue, filled when approved, outlined while waiting, each opening its request); the rail holds the year's holidays. No back link above the title on Leave pages; a request's page keeps one. A request's page: the person (large avatar, name, when they asked) over a short label and value list (Leave type, Dates, Days, and Status for anyone not deciding), the reason, files when there are any, then one row per day (Day, Part, and for an admin reading someone else's, Also on leave: granted leave only), three showing and more scrolling inside. The rail holds the balance (type on the left, "8 of 10 left" as one phrase on the right) and a small month with the asked days solid accent (as a picked day on My day's and Overview's month; only the date pickers inside form fields use the soft accent), each holiday on its own line under it, and no marks for other people's leave. For an admin, the person's own other leave in that month is mauve there (filled when approved, outlined while waiting; the days are not clickable) with a key line, in place of a list. Deciding sits under the days: Approve and Reject; Reject swaps them for a Reason box with Confirm reject and Cancel. The reviewer first picks approvers in the person picker (several may be picked, the last choice already picked), then Approve sends it on. The admins' Leave page puts what waits on them first, under Overview-style tabs with no line above the list: Waiting on you, and for the reviewer only With approvers, whose rows also say who each is with (rows: the person's avatar, the type in its colour, the warm pill; the avatars line up with the tabs); then the month, then Days taken under it (no tabs there); in the month each leave is the person's first name on a wash of their avatar hue (outlined while waiting), a dot on phones; Days taken shows the type names in their colours in the header and a small bar under each count. Holidays (both pages' rail): a search box, then Coming and Earlier in the year, each in date order, one line per holiday (name, then date; a swap adds an arrow and its make-up day, "Thu 17 Dec → Sat 09 Jan"), past ones muted; a holiday the office works keeps its line with the name struck through and "· worked" after the date. On a request's days, a day that has become a holiday since says "Now a holiday, not counted" under its part, in muted label type. Apply for leave: a flat page, no box or cards, at most 880 px wide (it does not stretch to fill a large window). The left column: Leave type (the app's soft list: each type's name and what is left; there is no separate balance block) with, beside it, what is left of that type, or after these days, or for Other leave the What is it for? field; Reason; for the reviewer, Who approves it as the person picker; Attach a file with up to five picked files listed under it, one a line. Right: the month (the request page's small month, larger: picked days solid accent, a half day also marked ½; your own leave mauve, filled when approved, outlined while waiting; no legend under it: hovering a day names its holiday or your leave), then Days, one line each with no rules between (date, a Full day, First half or Second half dropdown, remove). Across the foot: Cancel and Send request, with a problem in red on the left and Send dimmed. On a narrow screen the left part comes first. Nothing jumps and nothing scrolls inside: room is kept for six weeks, five days, five files and the problem; only a long pick makes the page taller. The big month's first and last weeks are filled with grey pad cells, never cut short.
- Lists of days (Attendance, a task's Time logged, Team log search) use the small date tile with no weekday dot, and a weekend row stays white; only its tile goes grey.
- Day pages share one navigation pattern: a date tile beside the page title, a seven-day week strip (starting on the office's first day of the week, its weekend days marked Weekend), and a month calendar in the right rail.
- Two columns on desktop: the work column and a right rail of side cards. Below 1100 px the rail drops beneath; below 760 px it is the phone layout.
- The week strip always fits the full week, on phones too, with no sideways scrolling: there each day is stacked as weekday, date and a short time (6:55, or Off on weekends and holidays). Person chips on phones scroll sideways in one row and never wrap.
- On phones, lists use the compact Overview-style row instead of label and value tables. An Overview row is two lines there: the person with their in and out times, then a thin timeline ending in the hours logged, with no entry count.
- On phones, tabs and small text actions keep their size but take a tap about 44 px tall. A table or graph that scrolls sideways fades at its right edge while there is more. Classic's filled cells are pills there, since phones have no cells.
- Every page is checked at 1440, 1100, 900 and 390 px wide, measured against an existing page rather than by eye.

**The One Pattern Rule.** If a pattern changes on one page, it changes on every page that has it.

## Elevation & Depth

Nearly flat. Depth comes from tonal layering (white paper, a slightly darker sidebar, soft grey comment bubbles) and from hairlines. Surfaces that sit on paper (entry rows, side cards, the calendar, inputs, ghost buttons) get a 1 px outline and, at most, a whisper of shadow. Real shadows are reserved for things that float above the page.

### Shadow Vocabulary
- **Whisper** (`box-shadow: 0 1px 2px rgba(20,20,40,.03)`): entry rows, side cards, the calendar panel, ghost buttons.
- **Lift** (`box-shadow: 0 1px 3px rgba(20,20,40,.06)`): the current navigation item.
- **Button** (`box-shadow: 0 1px 2px rgba(70,76,140,.18)`): filled indigo buttons.
- **Ghost** (`box-shadow: 0 1px 2px rgba(20,20,40,.04)`): ghost buttons and the date tile.
- **Focus ring** (`box-shadow: 0 0 0 3px` accent-wash): a focused field and the entry form while you type in it.
- **Float** (`box-shadow: 0 10px 28px oklch(.3 .02 278 / .14)`): the time picker and other popups.
- **Toast** (`box-shadow: 0 8px 24px rgba(27,27,31,.2)`): the dark toast at the bottom of the screen.

### Named Rules
**The No Card Dump Rule.** Never a grey canvas of identical white bordered cards. The canvas is white; cards are used only for the right-hand rail, entry rows, the task cards on My tasks (an employee has only a few tasks) and the Workspace's settings panels, and never nested.

## Shapes

Gently rounded, never pill-shaped except for pills themselves. Fields have 10 px corners, buttons, rows and segmented controls 12 px, side cards and panels 14 px, calendar days and navigation items 8 px. Avatars are circles; task swatches are small squares, which is how a person and a task are told apart at a glance. Borders are 1 px; a dashed border means "add something here" (the new-entry form, the Add work button).

**The Borderless Pill Rule.** Pills (Late, Weekend, Absent) never have a border.

**The Soft Edge Rule.** Keep the current softness. Crisper versions (8/6/10 px and 6/4/8 px corners, darker outlines, no shadows) were compared side by side on 29 Nov 2026 and rejected; the soft look felt better.

## Components

Soft but exact: gentle corners, faint outlines, exact alignment, quiet colour.

### Buttons
- **Shape:** rounded (12 px), 34 px tall in forms, 42 px for main actions.
- **Primary:** Quiet Indigo fill, white medium text (15 px; 14 px at the 34 px form size), the Button shadow. One per area.
- **Ghost:** white with a 1 px rule outline and ink text, used for Cancel and secondary actions.
- **Quiet:** soft-surface fill, no outline, muted text.
- **Hover / Focus:** filled buttons darken; quiet buttons tint. Selected and disabled controls do not react to hover. Focus shows the indigo outline.

### Icon buttons
- 38 px square, 12 px corners, muted icon, no fill until hover. Used for Comment, Edit (pencil) and Delete on entry rows, and previous/next arrows.

### Task chips and swatches
- A task is a square colour swatch plus its ID and title in a pill tinted with the task's hue (13 px; background the hue at 12 % on white, text the hue mixed 55 % with ink). Tasks keep their hue everywhere they appear.

### Status
- A shaped icon plus a word, never a tinted pill: an empty circle for To do, a half circle for In progress, a minus disc for Blocked, a tick disc for Done. Only Blocked colours its word.

### Side cards
- White, 1 px hairline outline, 14 px corners, the Whisper shadow, 16 px by 18 px padding, a 15 px semibold heading. The same style for every rail card (Day note, Office time, calendar, Where the time went). The heading is 15 px semibold (Title).
- On narrow screens the Day note moves above the entries and keeps the same side-card style.

### Inputs / Fields
- **Style:** white, 1 px rule outline, 10 px corners, 42 px tall (34 px for the time fields in the entry form).
- **Focus:** the border turns indigo with the Focus ring around it. The entry form gets the same ring while you type in it.
- **Inline edit:** editing starts only from the pencil. The value turns into a field with Save and Cancel beside it, the field itself is the only border, and the cursor lands at the end of the text (never select all).
- **Error:** a short sentence under the field saying what to type, such as "Try 9:30 or 2:15 pm".
- **Textareas** grow with what is typed, from their starting rows up to 60% of the screen, then scroll.
- **Switch:** a yes/no setting, such as Add person's "Logs work", is a 42 × 24 px switch, indigo when on and track-strong when off, with a 500-weight label and a muted line under it.

### Dialogs
- Short forms open over the page: New task, Add person, Change password. White, 16 px corners, the Float shadow, a faint indigo-grey backdrop. A mistake is said inside the dialog, which stays open with what was typed.
- Add person and Change password: 540 px wide, a 22 px heading, 14 px labels over the fields, Cancel then the main button at the bottom right. Without script the same form is its own page, with the main button first.
- New task: no field boxes; a bare title over a bare brief with a hairline between them, the assignee and due date as pills, and a grey footer holding Cancel and the main button at the right. Both pills light up the same way, open or focused: accent-wash with an accent outline.
- Asking "are you sure?" uses the app's own dialog, never the browser's: 420 px, the question as its heading, one muted line of consequence, then Cancel (focused, so Enter cancels) and a button named for the action, red when it removes something or takes access away. Removing a swap has a third button between them, for its make-up day alone ("Only Sat 09 Jan").

- Export to Excel: used rarely, so its button is a 38 px outlined icon like the month arrows, with no label. The dialog is 380 px: Month or Year as small tabs, then which one, already on what the page shows. Leave has only the year; Team log has the person or Everyone as the small tabs, under the month; Tasks downloads what it shows, with no dialog. Beside a labelled button, the icon comes first.

### Waiting and failures
- No skeletons: pages arrive filled. An in-page request that takes longer than 300 ms shows a 2 px indigo line moving across the top (still, under reduced motion).
- A form already on its way is not sent again.
- A failed in-page request says so in the toast, which stays 6 seconds: no connection, an out-of-date page, something gone, or a server error.
- Signed out mid-page, the whole page moves to sign-in, then back.
- Error pages (not found, not allowed, out of date, server error): centred on white, a 26 px heading, one muted line and one primary button to the start page. No sidebar.
- An office without a logo has the accent square as its tab icon.

### Dropdowns
- With a mouse on a wide screen every dropdown opens the app's own list, in the pickers' Float panel: the chosen row on accent-wash in accent-deep semibold with a tick. Phones, touch screens and pages without script keep the browser's list under the app's field and chevron.
- Lists carry the marks used elsewhere: status icons on the Tasks filter, the task's swatch and ID on a work entry, face, name and designation when reassigning a task.
- The time zone list has a search box.
- Keyboard: Enter, Space or the arrows open it, arrows move, Enter picks, Esc closes, typing jumps to a match.

### Time picker
- The same picker under every time field: the entry form's From and To, Office time's In and Out, and the Workspace's "Office starts at". The field stays typeable; the picker never replaces it.
- A Float panel with 12 px corners: the chosen time at the top (an end time also shows how long beside it), then scrolling columns for hour (1 to 12, or 00 to 23), every minute, and am or pm. The chosen cell sits on accent-wash in accent-deep semibold; the only filled button is Done. "Now · 10:48 am" appears only on today.
- Picking never moves a column. An end time greys out what is not after its start.
- A time without am or pm is read the same way typed or picked: 8 to 11 are morning and 12 to 7 afternoon (an office arrival at 7 is morning too). Office Out on the 12-hour clock reads 1 to 9 as pm always. Other end times take the first reading after their start; 10 pm or later is only guessed after a start at 6 pm or later. Tapping am or pm in the picker wins over the guess.
- It opens below the field, or above when there is no room, and stays clear of both From and To.
- On phones it is a bottom sheet with 44 px rows; the keyboard stays down until "Type".
- Keyboard: type in the field, or step it a minute with the arrows and an hour with Page Up and Down. Esc puts back what was there.

### Date picker
- On New task the due date is a pill holding the field itself ("Due Thu 10 Dec"), with no list of shortcuts.
- The same calendar under every date field: a task's due date (New task and the task page) and a Workspace holiday. The field stays typeable ("16 dec", "tomorrow", "16/12", numbers day first). The My day month calendar is for moving between days and keeps its own solid selection.
- A Float panel: the month's name and previous and next arrows, one month of days, then Today and a short line. Clicking the month's name shows the twelve months with year arrows. One click on a day picks it and closes.
- The chosen day sits on accent-wash in accent-deep semibold, today has a ring, weekends and holidays are muted and a holiday has a dot. A due date greys out past days.
- The footer line describes the day under the pointer (or its holiday's name) and how far off it is, such as "Thu 17 Dec, in 14 days". No fill is drawn between today and that day (rejected as busy).
- On phones it is a bottom sheet with 44 px days. Without script the browser's own date field remains.

### Stationery
- An item is its picture on a soft-surface tile (40 px in rows, 32 px in lists, 60 px to pick from), or its line icon when it has none. The icon and a pale wash behind it take the item's own identity hue, given in order as tasks' are, so an item is the same colour everywhere; a picture stays on the grey tile. Nothing else in Stationery is coloured by item. The picture keeps its shape and is never cropped.
- Tabs under the title are links styled as the Overview's tabs; someone with only My items has none. The title row keeps its height with or without a button, so the tabs never move.
- My items: pick an item by its picture, then a small dialog asks quantity (minus, number, plus) and note. Your requests are rows under it; what you took is a side card. Withdraw and Cancel show on hover.
- Stock: the categories on the left, each a row with its icon, name and "14 items · 1 low"; opening one shows only its items with their counts, under a row with a back arrow, its name and, for the storekeeper, a pencil. A category's icon takes the identity hues in order down the list. Low, Due and Retired are flat lists, and a search looks through every item. The list never scrolls inside itself; the item stays in view beside it. A name takes at most two lines, then ends in …. In Due the date goes under the name. The picked item is on the right: picture, name, count in display size, actions, then Stock changes beside Taken by. On phones the list comes first and an item takes its place.
- Usage: a table of people by items, the item's picture over its name, Office use last and a Total row under a 2 px rule. Nothing used is an empty cell. With many items it scrolls sideways inside itself and the names stay, with no line beside them. The month, its arrows and Month / Year sit above.
- Usage's graph is its own section under the table: two columns per item (at most 24 px, 2 px apart, 220 px tall), the period before in grey and this one in the accent, the item's picture on top of them and its name below. One axis of whole numbers, hairline grid, the key beside the heading; hovering, tapping or focusing an item shows both amounts.
- Request status is a pill: waiting warm, approved green (status-done), rejected red, the rest grey. Low is warm, as is a stock number smaller than what is asked for.
- Approve and Reject, Handed over and Cancel are always visible: they are what those pages are for.
- Add and Edit item is a wide dialog (900 px) in two columns: what it is on the left, stock, date and picture on the right. A field shows only when the one before it asks for it (the new category's name, the date, Can be requested).
- Short forms load into the one dialog from their own address, which is a page without script.

### Safety
- First-aid box: the Stationery rows under "In the box" with a count (Item, How many, Use by; an item that isn't an Expires one says what is due before its date). Who keeps the box is in the heading, after the count. The box itself is a row like the others. Safety's tabs (First-aid box, Record, Incidents) are the Stationery tabs, without counts.
- Only the storekeeper and admins see what needs attention: a Low at column, the warm count and Low pill, the date warm when due soon and red when late, the Stock page's All · Low · Due filter beside the heading, and Export. Their rows open the item in Stock. Everyone else sees plain dates and no marks. An item an incident used more of than the stock said shows a warm Count it pill in place of Low, here and in Stock.
- Record: one narrow column (max 560 px) the user found easier than two, the same for everyone and for editing: what happened, the six kinds as buttons, two a row, with the task status buttons' look (accent wash when picked), who was involved, items used, date and time (the app's time field), where (earlier places suggested, no default) and what was done about it. People and items are picked from a list into plain rows, never boxed: a face and name with Not hurt · First aid · Hospital as a segmented control, or an item with a number, then ×. Under the people: Add me (gone once you are in the list), the person picker, and a visitor's name with Add. Cancel and Save in the foot row. On a phone the segmented control goes under the name.
- Incidents: rows like Tasks: the number and place as a small grey ID line over what happened (one line), Kind, Who was involved (faces, "+1 visitor"), Happened (date over time) and Result, the most serious one (Hospital red, First aid and Not hurt grey). The first aider and admins get the kind and month selects above (the Tasks filter bar) and Export; everyone else sees their own, without filters.
- An incident's page is a task's page: crumb (Incidents and the number), the kind and place as the title, who recorded and last edited it and when, and a lock line saying who sees it. Sections: What happened, What was done about it, First-aid items used (Stationery rows) and, on old incidents, Notes. The rail: a details card (Happened, Where, Involved with each person's result under their name, Hospital in red, and Edit), then Delete for the super admin, which asks in the rail whether to put the items back.

### Person pickers
- Name with the designation under it: the person tabs on Team log and Attendance and New task's assignee menu.
- People are always named in full; in many places a name starts with a title. Avatar initials pass over titles such as Md. or Dr.

### Workspace and logo
- Five tabs under the title, the same as Stationery's: People; Leave (allowances beside one card with two tabs, Holidays and Extra working days, styled as the page tabs with counts; for the super admin the allowances card also holds the Reviewer row and, under it, the one admin who may also set holidays and extra working days, as the same select and Save; that admin edits only the two lists, the rest stays read only); Office (the office beside its hours and the work log); Stationery; Data. A new setting joins the tab it belongs to. Saving, or a refused change, stays on its tab. Admins have People and Leave, read only. Add person shows on People alone. A tab with one panel has no heading of its own and is at most 720 px wide.
- Settings are separated by space, not rules: no lines between settings, above Save, between holidays or on a person's access page. The People table keeps its row hairlines, with none after the last person.
- An office logo, when uploaded, replaces the accent square beside the office name (28 px tall, up to 96 px wide, never cropped or rounded). In the sidebar and tab icon it is carried inside the page, so it never appears after the rest.
- The skin is a row of small page pictures above the accent colour, on your own profile (see Skins).
- The accent colour is a row of 30 px round swatches on your own profile; the one in use has a ring, and picking one applies and saves at once.

- Holidays and Extra working days are lists in groups: To make up (days off whose make-up day is not set or still ahead, always first), Coming, and Earlier (muted, latest first). A row is the date, the name, then its actions; a swap adds one line, "Made up on Sat 09 Jan · Change" or, in the warm colour, "No make-up day yet · Set day". Add holiday and editing open a short dialog, never a form under the list. It asks "Is this day made up later?" as a segmented control, shows the second date only for Yes, and ends with a sentence of what will happen: "Everyone is off **Thu 17 Dec** and works **Sat 09 Jan** instead."

### Coming days
- On today's My day and Overview, one muted line under the header (calendar icon, `--t-ui`) names each extra working day and holiday in the next 7 days, "Sat 19 Dec: Extra working day · Annual function." It is absent when there are none and never on other days or Team log. An extra working day's own header adds its label after the weekday, "Saturday · Extra working day · Annual function"; Attendance's month puts it under the weekday.

### Overview lists
- Open tasks and Updates sit side by side under the roll call, set off by space, not a rule. Both open with the same tabs (16 px, indigo underline on the picked one): Open tasks, Overdue and Blocked, then Updates and Activity. A task tab's count is muted grey, indigo when picked, and blocked red when Overdue or Blocked has any. All tasks sits at the right end of the task tabs. On phones the task tabs drop to 14 px so they stay on one line.

### Navigation
- Sidebar items are 42 px tall with an icon, 15 px semibold label and an optional count. The current item is a white tile with a hairline outline and the Lift shadow. On phones: a bottom tab bar with icons and 13 px labels, and an indigo dot for unread Updates. The tab bar holds at most five items; everyone reaches Stationery from a box icon in the phone's top bar; admins reach Workspace from a sliders icon beside the avatar in the phone's top bar (indigo while open), and admins who log work reach Leave from a sun icon before it. Employees have Leave as their fourth tab.
- Keyboard shortcuts: `?` opens their list as a dialog (the Add person dialog's look, with each key as a `kbd` chip); `/` focuses the page's search box; `1` to the number of sidebar items opens them in sidebar order. None fire while typing in a field or with a dialog open.

### Entry row (signature)
The heart of the app: one block of work.
- A white row with a hairline outline and 12 px corners. The big start time hangs on the left (15 px semibold, with "to 10:15 am" under it in muted 13 px), then the duration, then the text and an optional task chip.
- A timeline runs down the left edge, with a dot per entry coloured by its task.
- Overlapping entries sit side by side under a "Parallel work" heading. Breaks of 5 minutes or more show as a dashed gap with "Add work".
- Row actions (comment, edit, delete) appear on hover or keyboard focus; on touch they are always visible. The same holds in every skin for a field's pencil (unless the field is empty), your own comment's and day note's edit and delete, removing a holiday, a person's Reset password and Deactivate, and Add work in a break.
- The new-entry form at the bottom has a dashed outline: From, To, "What did you work on?", and a task picker. After adding an entry no time field takes the cursor.

### Comments
- Soft grey bubbles (bubble) with the author's avatar, placed below the entry card, with no border around them and no divider. Collapsed by default behind a quiet toggle: a comment icon, the count, an unread dot and a chevron, with no words. The day note is a separate side card above Office time.

## Skins

Each person picks a skin on their own profile: three small pictures of a page, saved and applied at once. Standard is the modern one, for people who like today's apps; Colourful and Classic are for colleagues who want something more familiar and easier to read. Signed-out and error pages stay Standard, as does Choose your password. The rules above are Standard's; a skin may change colour, shape, density and layout as listed here. Skins live in `app/static/css/skins.css`, share every template, and never hide data. Check UI changes in all three.

Standard starts with the indigo accent and Classic with green, and each keeps its own: an accent picked in one never shows in the other. Colourful has palettes in place of the accent setting and starts with Nordic.

**Colourful and Classic both:**
- The page's name sits in a band across the top, the same height on every page but the profile; a page with a way back (a task, a leave request, a Workspace form) has it there, with the name under it.
- A table's heading cells are exactly as wide as the cells under them: fixed columns in px, never em, as headings have smaller text. Names wrap; they are not cut off. Small text is a step larger.
- Say a thing once. A date written beside a date tile drops the tile (leave requests); a day's total shows only when the day has more than one entry; a column headed Due does not repeat the word.
- One frame per thing: a table, or a day opened inside a list, is not boxed again by a card or by borders round its fields.
- Entries listed under their day (a task's Time logged, Team log search) are a table headed Date, Time, Work and Logged.
- Comment, Edit and Delete are Standard's icons and show on hover or keyboard focus (always on touch). Written out and always showing was tried and felt cluttered.
- The work log is one list without the timeline, ending in the new-entry form. The Overview's counts run across the whole page, with people and the calendar under them.
- Absent is red, On leave mauve, approved leave green.

**Colourful:** a light theme first: panels are nearly white (lightness about .995), the page a fresh pale tint (about .972), and Nordic has a light sidebar and a blue band. Darker or greyer surfaces were tried and felt dark and foggy: colour comes from clear tiles, labels and the band, not from greying the page. No plain white surfaces, never glaring. Each person picks one of five whole palettes under Colours on their profile: Nordic (Nord, the default), Meadow, Lavender, Lagoon and Slate (Tailwind slate with orange). A palette is a whole set, not one hue swapped: it has its own sidebar, band, highlight, page, panel and greys, and its own green, yellow, red and purple for the counts. What a colour means never changes with it. Take a new one from a published palette, and make it differ in more than hue. Colour has an order, loudest first:
1. The frame and the band. The highlight is only for where you are and the page's main action.
2. Count tiles, soft and of one strength: In green, Late yellow, Absent red, On leave purple. Totals are a pale tint of the palette and a count of zero is the panel's tint.
3. Panels in the palette's lightest tint, without borders, on a page a clear step darker, with plain bold headings. On the band only the main action is filled; arrows, the date tile and other buttons are a light veil of the band. The sidebar's Updates sit on a panel of the page's colour.
4. Inside a panel only labels (status, Late, leave) and the task's own hue have colour. The palette's hue is everything else you can press or have picked.

**Classic:** a workbook in today's Excel, made better where Excel is worse; familiar, not a copy.
- One accent title bar across the top, the office's name then the page's, over a light sidebar whose current page is accent-wash. (Pages as tabs across the top were tried and dropped: the sidebar is easier.)
- Lists are sheets: light gridlines, pale grey heading cells, one line a task. No row numbers, column letters, bevels or gradients.
- A whole cell is filled only when it needs a look: late, due soon, overdue, blocked, absent, leave.
- In Workspace the cell is the field: allowances are typed straight into the sheet, and the cell being typed in has the accent outline. Its sections stand on the page under a ruled heading, without cards.
- My tasks is a line a task on a wide screen; cards only below 1000 px.
- Counts are one strip of cells, and the selected one has the accent cell outline. The person picker and list tabs are underlined tabs.
- Rows of controls (the person tabs, search, the week) stand 24 to 28 px apart: tight inside a sheet, open between things.
- Flat controls with 4 px corners, Aptos or Segoe UI where installed, otherwise IBM Plex Sans.

## Do's and Don'ts

### Do:
- **Do** keep indigo for action and selection only, and one primary button per area.
- **Do** use the ten type sizes through their tokens, and tabular numbers for times.
- **Do** reuse existing components (side card, task line, person picker, date header, pencil inline edit) before inventing new ones.
- **Do** make task details a full page with its own address, never an overlay or drawer.
- **Do** keep muted text at 4.5:1 contrast or better, and fields at 16 px on phones.
- **Do** check every page at 1440, 1100, 900 and 390 px.

### Don't:
- **Don't** add coloured left or top stripes to cards or rows, or stripe and hatch patterns anywhere.
- **Don't** put borders on pills, or use tinted pills with dots for status.
- **Don't** add decorative chevrons to list rows; a chevron must mean expand or collapse.
- **Don't** add hover effects to anything that isn't clickable (titles, briefs, property rows, cards). Hover only reveals the actions a thing has (see Entry row).
- **Don't** make a page "cleaner" by adding pills, badges or boxes, or by removing data; remove explanatory text instead.
- **Don't** return to rejected looks: a black sidebar with poster headings, a grey canvas of identical white cards, bright Tailwind blue, Inter, or bright red.
- **Don't** load fonts, scripts or images from third parties.
