# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Employees** (about 3, one of them a manager): log what they worked on through the day, keep their own tasks moving, and type their office in and out times. They work at office computers; phones are a fallback.
- **Admins** (the MD, possibly a manager later): read everyone's work, comment, assign tasks and check attendance. They use office computers too.
- **Super admin** (the IT person who runs the server): sets the portal up, adds people, grants admin rights and keeps the Workspace settings. Also logs their own work.

Terms are defined in `GLOSSARY.md`.

## Product Purpose

Office Portal is the office's own work log, task list and attendance record. It replaces a shared Google Sheet in which everyone could see everyone else's work.

Success, a few months after launch:
- Everyone logs their work daily, because entering it is quick.
- The MD trusts the record and reads it instead of asking people what they did, and month-end attendance matches the office's paper notebook.
- Employees feel safe writing honestly, because colleagues can't see their log.
- The Google Sheet is no longer used.

## Positioning

A small, private, self-hosted record built for one office's rules (Sunday-start week, Friday and Saturday weekend, Asia/Dhaka, its own holidays and lock period) rather than a general time tracker. Each employee's work is visible only to them and the admins, and that is enforced on the server, not just hidden on screen.

## Operating Context

- Runs on the office Linux server next to ERPNext, in its own container, reached at portal.med-iglobal.com through Cloudflare Tunnel.
- Many entries mention work done in ERPNext, WhatsApp, phone calls and showroom visits.
- The office keeps a physical attendance notebook; an admin compares it with the app at month end, outside the app.
- Sign-in is email and password; the MD has no Google account.

## Capabilities and Constraints

- Scope and rules for v1 are in `PLAN.md`: work log (one day at a time), tasks, comments and day notes, attendance, Updates and Activity feeds, profiles, admin Overview and Team log, Workspace, CSV export.
- Entries and office times lock after a period the super admin sets; any admin can unlock a day, and that is recorded.
- Review is optional: nothing waits for approval.
- Entries and comments are mostly English with some Bangla; Bangla text must render properly everywhere, including CSV exports. The interface is in English.
- No third-party requests from the browser: fonts and scripts are self-hosted (no Google Fonts, no CDNs).
- Launch starts with fresh data; nothing is imported from the Google Sheet.
- Deferred until after launch: leave management (requests, approval, types, balances; "On leave" separate from "Absent").

## Brand Commitments

- Name: **Office Portal** (earlier working name "Daybook", retired).
- Address: portal.med-iglobal.com.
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
5. **Fit this office.** Follow the office's own week, holidays and rules rather than generic defaults.
