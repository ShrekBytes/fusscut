# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Employees** (a small office, up to about ten; one may be a manager): log what they worked on through the day, keep their own tasks moving, and type their office in and out times. They work at office computers; phones are a fallback.
- **Admins** (say, the managing director and a manager): read everyone's work, comment, assign tasks and check attendance. They use office computers too.
- **Super admin** (the IT person who runs the server): sets the portal up, adds people, grants admin rights and keeps the Workspace settings. Also logs their own work.

Terms are defined in `GLOSSARY.md`.

## Product Purpose

Office Portal is the office's own work log, task list and attendance record. It replaces a shared spreadsheet in which everyone could see everyone else's work.

Success, a few months after launch:
- Everyone logs their work daily, because entering it is quick.
- The admins trust the record and reads it instead of asking people what they did, and month-end attendance matches the office's paper notebook.
- Employees feel safe writing honestly, because colleagues can't see their log.
- The old spreadsheet is no longer used.

## Positioning

A small, private, self-hosted record that follows each office's own rules (its week, weekend, time zone, holidays and lock period, all set in Workspace) rather than a general time tracker. Free software (AGPL-3.0): any office can run its own install. Each employee's work is visible only to them and the admins, and that is enforced on the server, not just hidden on screen.

## Operating Context

- Runs on a server the office controls (one install per office), usually behind a reverse proxy or tunnel for HTTPS.
- Entries describe whatever the office does: work in other systems, messages, phone calls, visits.
- The office keeps a physical attendance notebook; an admin compares it with the app at month end, outside the app.
- Sign-in is email and password; no outside account (Google or other) is needed.

## Capabilities and Constraints

- Scope and rules for v1 are in `PLAN.md`: work log (one day at a time), tasks, comments and day notes, attendance, Updates and Activity feeds, profiles, admin Overview and Team log, Workspace, CSV export.
- Entries and office times lock after a period the super admin sets; any admin can unlock a day, and that is recorded.
- Review is optional: nothing waits for approval.
- Entries and comments may mix English with other scripts (the first office writes some Bangla); every script must render properly everywhere, including CSV exports. The interface is in English.
- No third-party requests from the browser: fonts and scripts are self-hosted (no Google Fonts, no CDNs).
- An install starts with fresh data; nothing is imported from a spreadsheet.
- Deferred until after launch: leave management (requests, approval, types, balances; "On leave" separate from "Absent").

## Brand Commitments

- Name: **Office Portal** for now (earlier working name "Daybook", retired); the public name is chosen before publishing. Each install shows its own office's name.
- No logo or brand assets yet.

## Evidence on Hand

- Design prototype: `prototype/index.html`, with option mock-ups in `prototype/options/`.
- Working My day spike: `app/`.
- All names and entries in the prototype and spike are sample data. There are no real users, quotes or usage numbers yet; do not invent any.

## Product Principles

1. **Privacy first.** No one sees another person's work unless they are an admin. Every rule is enforced on the server and proven by tests.
2. **As fast as typing in a spreadsheet.** Logging an entry must never be slower than the sheet it replaces.
3. **Trust without surveillance.** The record is for honest reporting, not monitoring: no timers, no idle tracking, no approval queues.
4. **Clean means less text, not fewer features.** Simplify by removing captions and repeated labels, never by dropping data people rely on.
5. **Fit each office.** Follow the office's own week, time zone, holidays and rules, set in Workspace, never hardcoded.
