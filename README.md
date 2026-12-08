# Fusscut

[![CI](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml/badge.svg)](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml)

Fusscut is a self-hosted work log, task and attendance app for a small office. People record their own day,
and only they and the admins can read it. Each office runs its own copy on its own server.

![The Overview: who is in, late or absent, each person's day on a timeline, open tasks and updates](docs/screenshots/overview.png)

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Install](#install)
- [HTTPS](#https)
- [Configuration](#configuration)
- [Upgrading](#upgrading)
- [Backup and restore](#backup-and-restore)
- [Forgotten passwords](#forgotten-passwords)
- [Development](#development)
- [License](#license)

## Features

- **Work log:** what you did through the day, linked to tasks, with your office in and out times.
- **Tasks:** assigned or self-added, with status, progress, time logged and comments.
- **Attendance:** who is in, late, absent or on leave, today and by month.
- **Leave:** requests with attachments, review and approval, balances and holidays.
- **Stationery:** requests, approval, handover and stock.
- **Your office's rules:** time zone, weekend, holidays, office hours and when entries lock.
- **Privacy:** enforced on the server. No outside accounts and no third-party requests.
- **Three looks:** Standard, Colourful and Classic, picked by each person. Phones work too.
- **Your data:** one SQLite database, with safe backups and CSV export.

| Role | Can |
| --- | --- |
| Employee | Log their own work and see only that. |
| Admin | See everyone's work, comment, assign tasks and unlock days. |
| Super admin | Everything an admin can, plus manage people and settings. There is only one. |

## Screenshots

All names and entries are sample data.

### My day

![My day: entries, a note from an admin, office times and a calendar](docs/screenshots/my-day.png)

### Tasks

![Tasks: everyone's open tasks with status, progress and due date](docs/screenshots/tasks.png)

### Attendance

![Attendance: one month for everyone](docs/screenshots/attendance.png)

### Leave

![Leave: requests waiting, who is away this month and balances](docs/screenshots/leave.png)

### Stationery

![Stationery: request an item and follow your requests](docs/screenshots/stationery.png)

### Colourful and Classic

![My day in the Colourful look](docs/screenshots/skin-colourful.png)

![My day in the Classic look](docs/screenshots/skin-classic.png)

## Install

You need a Linux server with [Docker](https://docs.docker.com/engine/install/) and its Compose plugin. There
is nothing to build: Docker downloads the published image, `ghcr.io/shrekbytes/fusscut`.

### 1. Download the files

```sh
sudo mkdir -p /opt/fusscut && sudo chown "$USER" /opt/fusscut
cd /opt/fusscut
base=https://raw.githubusercontent.com/ShrekBytes/fusscut/main
curl -fsSLO $base/compose.yaml
curl -fsSLO $base/backup.sh && chmod +x backup.sh
curl -fsSL -o .env $base/.env.example
```

### 2. Configure

Set these two lines in `.env`:

```sh
PORTAL_SECRET_KEY=   # paste the output of: openssl rand -hex 32
PORTAL_ORIGIN=http://192.168.1.10:8000   # the address people will open
```

### 3. Start

```sh
docker compose up -d
docker compose ps      # shows "healthy" after about half a minute
```

If it does not start, `docker compose logs portal` says why.

### 4. Create the super admin

The super admin is the person who looks after Fusscut. Use your own details and
[time zone](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones):

```sh
docker compose exec portal python manage.py superadmin create \
    --email it@example.com --name "Full Name" --office "Your Office" --time-zone Europe/London
```

This prints a temporary password. Open your `PORTAL_ORIGIN` address, sign in with it and choose your own.

### 5. Set up the office

In **Workspace**:

- **Office:** weekend, first day of the week, office hours and when entries lock. A new install assumes a
  Saturday and Sunday weekend and weeks from Monday.
- **People:** add everyone.
- **Leave:** pick a reviewer, set allowances and add holidays. Leave requests stay off without a reviewer.
- **Stationery:** pick a storekeeper and an approver, if you want stationery requests.

### Podman

Use `podman compose` in place of `docker compose`. `backup.sh` also needs the `podman-docker` package. After
editing `.env`, run `podman compose down` before `up -d`, or the change is not picked up.

## HTTPS

Plain HTTP is fine on a trusted office network. If Fusscut is reachable from outside it, put a reverse proxy
or tunnel in front that handles HTTPS, passes the original `Host` header and sets `X-Forwarded-Proto: https`.

Then change `.env` and run `docker compose up -d`:

```sh
PORTAL_ORIGIN=https://portal.example.com
PORTAL_PORT=127.0.0.1:8000   # only if the proxy is on the same server
```

With [Caddy](https://caddyserver.com/docs/install) on the same server, this is the whole `/etc/caddy/Caddyfile`.
It gets and renews the certificate itself, given DNS pointing at the server and ports 80 and 443 open:

```
portal.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

## Configuration

These go in `.env`. Everything about the office itself is set in Workspace.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORTAL_SECRET_KEY` | required | At least 50 random characters. Changing it signs everyone out. |
| `PORTAL_ORIGIN` | required | The address people open. Separate several with commas. |
| `PORTAL_HOSTS` | from `PORTAL_ORIGIN` | Host names to answer to, comma-separated. |
| `PORTAL_PORT` | `8000` | Port to listen on, or `address:port`. |
| `PORTAL_VERSION` | `latest` | Release to run, such as `1.2`. `edge` is the unreleased `main`. |
| `PORTAL_WORKERS` | `3` | Web server processes. |

## Upgrading

[Back up](#backup-and-restore) first, then:

```sh
cd /opt/fusscut
docker compose pull
docker compose up -d
```

If you set `PORTAL_VERSION`, change it before pulling. The database is updated on start and cannot be
downgraded: to return to an older version, restore the backup you took before upgrading.

## Backup and restore

All data, including photos and attachments, is one database in a Docker volume. Do not copy that file while
Fusscut is running. Use the backup script, which is safe at any time and checks each copy:

```sh
cd /opt/fusscut
./backup.sh    # writes backups/fusscut-YYYY-MM-DD.sqlite3 and keeps 14 days
```

To run it every night, add this with `crontab -e`:

```
30 2 * * * /opt/fusscut/backup.sh
```

Backups hold everyone's records. Keep them private, and keep a copy on another machine.

To restore, which **replaces all current data**:

```sh
cd /opt/fusscut
docker compose stop portal
docker compose run --rm -T portal python manage.py restore --yes < backups/fusscut-2026-12-01.sqlite3
docker compose start portal
```

## Forgotten passwords

**An employee or admin:** the super admin opens **Workspace → People**, chooses **Reset password** and gives
the person the temporary password shown.

**The super admin:** nobody can reset this one in the app. Run this on the server:

```sh
cd /opt/fusscut
docker compose exec portal python manage.py superadmin reset
```

It prints a temporary password for the super admin. In both cases, a new password is chosen at the next sign-in.

## Development

Django and htmx, with SQLite. Use the Python version in [`.python-version`](.python-version).

```sh
git clone https://github.com/ShrekBytes/fusscut.git && cd fusscut
python -m venv .venv && .venv/bin/pip install -r app/requirements.txt
.venv/bin/python app/manage.py migrate
.venv/bin/python app/manage.py seed        # sample data; wipes the development database
.venv/bin/python app/manage.py runserver 127.0.0.1:8765
.venv/bin/python app/manage.py test core
```

The sample accounts all use the password `fusscut`: `farhan@company.example` (employee),
`kamal@company.example` (admin) and `walid@company.example` (super admin).

To run your changes in a container: `docker compose up -d --build`.

- [`app/README.md`](app/README.md): code layout, CI and releases
- [`PRODUCT.md`](PRODUCT.md) and [`PLAN.md`](PLAN.md): purpose, scope and decisions
- [`GLOSSARY.md`](GLOSSARY.md): terms
- [`DESIGN.md`](DESIGN.md): visual system

## License

[AGPL-3.0](LICENSE)
