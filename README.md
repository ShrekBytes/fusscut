# Fusscut

[![CI](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml/badge.svg)](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml)

Fusscut is a self-hosted app for small offices: work log, tasks, attendance, leave and stationery. Each
person's records are private to them and the admins. Each office runs its own copy on its own server.

![The Overview: who is in, late or absent, each person's day on a timeline, open tasks and updates](docs/screenshots/overview.png)

## Contents

- [Features](#features)
- [Install](#install)
- [Screenshots](#screenshots)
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
- **Desktop notifications:** new updates on your computer while Fusscut is open in a tab, if you switch them on.
  They need [HTTPS](#https), and nothing goes through an outside service.
- **Three looks:** Standard, Colourful and Classic, picked by each person. Phones work too.
- **Your data:** one SQLite database, with safe backups, Excel reports and CSV export.

| Role | Can |
| --- | --- |
| Employee | Log their own work and see only that. |
| Admin | See everyone's work, comment, assign tasks and unlock days. |
| Super admin | Everything an admin can, plus manage people and settings. There is only one. |

## Install

Fusscut is published as `ghcr.io/shrekbytes/fusscut`. You can use `podman` in place of `docker` in every
command here.

Both methods need two settings:

- `PORTAL_SECRET_KEY`: a long random value. Make one with `openssl rand -hex 32` and keep it.
- `PORTAL_ORIGIN`: the address people will open, such as your server's address and port.

### Docker CLI

```sh
docker run --detach --name fusscut \
  --env PORTAL_SECRET_KEY="paste-your-secret-key" \
  --env PORTAL_ORIGIN="http://192.168.1.10:8000" \
  --volume fusscut-data:/data \
  --restart unless-stopped \
  --publish 8000:8000 \
  ghcr.io/shrekbytes/fusscut:latest
```

### Docker Compose

Create a `compose.yaml`:

```yaml
services:
  portal:
    image: ghcr.io/shrekbytes/fusscut:latest
    container_name: fusscut
    restart: unless-stopped
    environment:
      PORTAL_SECRET_KEY: "paste-your-secret-key"
      PORTAL_ORIGIN: "http://192.168.1.10:8000"
    volumes:
      - fusscut-data:/data
    ports:
      - "8000:8000"

volumes:
  fusscut-data:
    name: fusscut-data
```

Then run `docker compose up -d`.

### First sign-in

Create the super admin, the person who looks after Fusscut:

```sh
docker exec fusscut python manage.py superadmin create \
  --email it@example.com --name "Full Name" --office "Your Office" --time-zone Europe/London
```

Open your `PORTAL_ORIGIN` address, sign in with the temporary password it prints and choose your own. Then in
**Workspace**:

- **Office:** set the weekend, first day of the week, office hours and when entries lock.
- **People:** add everyone.
- **Leave:** pick a reviewer, set allowances and add holidays.
- **Stationery:** pick a storekeeper and an approver.

If the page does not open, `docker logs fusscut` says why.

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

## HTTPS

Plain HTTP is fine on a trusted office network, but browsers allow desktop notifications only over HTTPS. To reach Fusscut from outside it, put a reverse proxy or tunnel
in front that handles HTTPS, passes the original `Host` header and sets `X-Forwarded-Proto: https`. Then set
`PORTAL_ORIGIN` to the `https://` address. If the proxy is on the same server, publish the port as
`127.0.0.1:8000:8000` so only the proxy can reach it.

With [Caddy](https://caddyserver.com/docs/install), this is the whole `Caddyfile`:

```
portal.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

## Configuration

Environment variables of the container. Everything about the office itself is set in Workspace.

| Variable | Default | Meaning |
| --- | --- | --- |
| `PORTAL_SECRET_KEY` | required | At least 50 random characters. Changing it signs everyone out. |
| `PORTAL_ORIGIN` | required | The address people open. Separate several with commas. |
| `PORTAL_HOSTS` | from `PORTAL_ORIGIN` | Host names to answer to, comma-separated. |
| `PORTAL_WORKERS` | `3` | Web server processes. |

## Upgrading

[Back up](#backup-and-restore) first. With Docker Compose:

```sh
docker compose pull
docker compose up -d
```

With the Docker CLI, remove the container and run the install command again. Your data stays in the volume.

```sh
docker pull ghcr.io/shrekbytes/fusscut:latest
docker rm -f fusscut
```

To stay on one release, use a version tag such as `:0.8` instead of `:latest`. An upgraded database cannot be
used by an older version, so going back means restoring a backup.

## Backup and restore

Back up with this command, which is safe while Fusscut runs. Do not copy the database file instead.

```sh
docker exec fusscut python manage.py backup > fusscut-backup.sqlite3
```

For a nightly backup that keeps the last seven days, run `mkdir -p ~/fusscut-backups`, then add this line with
`crontab -e`:

```
30 2 * * * umask 077; f=$HOME/fusscut-backups/$(date +\%a).sqlite3; docker exec fusscut python manage.py backup > $f.part && mv $f.part $f
```

Backups hold everyone's records. Keep them private, and keep a copy on another machine.

To restore, which **replaces all current data**:

```sh
docker stop fusscut
docker run --rm -i --volume fusscut-data:/data \
  --env PORTAL_SECRET_KEY=restore --env PORTAL_ORIGIN=http://localhost \
  ghcr.io/shrekbytes/fusscut:latest python manage.py restore --yes < fusscut-backup.sqlite3
docker start fusscut
```

## Forgotten passwords

**An employee or admin:** the super admin opens **Workspace → People**, chooses **Reset password** and gives
the person the temporary password shown.

**The super admin:** nobody can reset this one in the app. Run this on the server:

```sh
docker exec fusscut python manage.py superadmin reset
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

To run your changes in a container, copy `.env.example` to `.env`, fill it in and run
`docker compose up -d --build` with the repository's `compose.yaml`.

- [`app/README.md`](app/README.md): code layout, CI and releases
- [`PRODUCT.md`](PRODUCT.md) and [`PLAN.md`](PLAN.md): purpose, scope and decisions
- [`GLOSSARY.md`](GLOSSARY.md): terms
- [`DESIGN.md`](DESIGN.md): visual system

## License

[AGPL-3.0](LICENSE)
