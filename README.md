# Fusscut

[![CI](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml/badge.svg)](https://github.com/ShrekBytes/fusscut/actions/workflows/ci.yml)

A private, self-hosted work log, task and attendance app for a small office. Everyone records their own day;
only they and the admins can see it, and the server enforces that. Each office runs its own install on its own
server, with its own data. Free software under the [AGPL-3.0](LICENSE).

![The admins' Overview: who is in, late or absent, each person's day on a timeline, open tasks and updates](docs/screenshots/overview.png)

## Contents

- [Features](#features)
- [Screenshots](#screenshots)
- [Install](#install)
- [HTTPS](#https-optional)
- [Settings](#settings)
- [Upgrading](#upgrading)
- [Backups](#backups)
- [A lost password](#a-lost-password)
- [Development](#development)
- [License](#license)

## Features

- **My day:** log what you worked on, link entries to tasks and type your office in and out times.
- **Tasks:** assign tasks or add your own, with status, progress, time logged and a conversation on each.
- **Overview and Team log** (admins): who is in, late or absent, and anyone's day, with comments.
- **Attendance:** a month at a time, for yourself or, as an admin, for everyone.
- **Leave:** apply with attachments; review and approval, balances and holidays.
- **Stationery:** request items; approval, handing over, stock and who took what.
- **Your office's rules:** time zone, weekend, first day of the week, holidays and when entries lock are set in
  the app, not in code.
- **Private by design:** no outside accounts, and the browser makes no third-party requests.
- **Three looks:** each person picks Standard, Colourful or Classic. Works on phones too.
- **Your data stays yours:** one SQLite database, safe online backups and CSV export.

There are three roles. **Employees** see their own work. **Admins** see everyone's, comment, assign tasks and
unlock days. The one **super admin** also manages people and the office's settings.
[`GLOSSARY.md`](GLOSSARY.md) defines the terms.

## Screenshots

All names and entries shown are sample data.

### My day

![My day: the day's entries, a day note, office time and a calendar](docs/screenshots/my-day.png)

| Tasks | Attendance |
| --- | --- |
| ![Everyone's open tasks with status, progress and due date](docs/screenshots/tasks.png) | ![A month's attendance summary for everyone](docs/screenshots/attendance.png) |
| **Leave** | **Stationery** |
| ![Requests waiting, a month of everyone's leave and balances](docs/screenshots/leave.png) | ![Request an item and follow your requests](docs/screenshots/stationery.png) |
| **Colourful look** | **Classic look** |
| ![My day in the Colourful look](docs/screenshots/skin-colourful.png) | ![My day in the Classic look](docs/screenshots/skin-classic.png) |

## Install

You need a server (any Linux machine in the office will do) with
[Docker](https://docs.docker.com/engine/install/) and its Compose plugin.

```sh
git clone https://github.com/ShrekBytes/fusscut.git /opt/fusscut
cd /opt/fusscut
cp .env.example .env
```

Edit `.env`:

- `PORTAL_SECRET_KEY`: paste the output of `openssl rand -hex 32`. Keep it secret and keep it the same
  across upgrades (a new one signs everyone out).
- `PORTAL_ORIGIN`: the address people will open: the server's address on the network and the port, e.g.
  `http://192.168.1.10:8000` (or a name your network knows, such as `http://portal.lan:8000`).

Start it:

```sh
docker compose up -d   # downloads the published image
docker compose ps        # "healthy" after a few seconds
```

To build the image from your checkout instead (to run changes of your own), add `--build`.

Fusscut refuses to start without a secret key or an address, or if Django's deployment checks fail;
`docker compose logs portal` says why.

Podman works too: use `podman compose` wherever this guide says `docker compose` (for `backup.sh`, install
`podman-docker`). After changing `.env`, run `podman compose down` before `up -d`, since Podman does not
recreate the container on its own.

Create the super admin (the person who sets Fusscut up). Use your office's name and
[time zone](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones):

```sh
docker compose exec portal python manage.py superadmin create \
    --email it@example.com --name "Full Name" --office "Your Office" --time-zone Europe/London
```

It prints a temporary password. Open Fusscut at your `PORTAL_ORIGIN`, sign in and choose your own
password. Then in **Workspace**, set the office's weekend days and first day of the week (a new install
assumes a Saturday and Sunday weekend and weeks from Monday), and add your people.

## HTTPS (optional)

On a trusted office network, plain HTTP is enough. If Fusscut will be reachable beyond it, serve it over
HTTPS: put any reverse proxy or tunnel that terminates HTTPS in front of it. The proxy must pass the original
`Host` and set `X-Forwarded-Proto: https` (Caddy, nginx, Traefik and Cloudflare Tunnel all can). Then, in
`.env`:

- `PORTAL_ORIGIN=https://portal.example.com`: an `https://` address turns on the HTTPS protections
  (redirect to HTTPS, secure cookies, HSTS).
- `PORTAL_PORT=127.0.0.1:8000` if the proxy runs on the same server, so only the proxy can reach Fusscut.

and run `docker compose up -d`. For example, [Caddy](https://caddyserver.com/docs/install) on the same
server gets and renews the certificate itself; with the host name's DNS pointing at the server and ports 80
and 443 open, `/etc/caddy/Caddyfile` is:

```
portal.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Fusscut answers only to the host names in `PORTAL_ORIGIN`; to add others, list them in `PORTAL_HOSTS`
(comma-separated, no scheme).

## Settings

All in `.env` (see `.env.example`); nothing about your office goes there. The office's name, time zone,
weekend, first day of the week and holidays are set by the super admin in Workspace.

| Variable | |
| --- | --- |
| `PORTAL_SECRET_KEY` | Required. At least 50 random characters. |
| `PORTAL_ORIGIN` | Required. The address people open: `http://192.168.1.10:8000` on the office network, or `https://…` behind an HTTPS proxy. Several: comma-separated. |
| `PORTAL_HOSTS` | Host names Fusscut answers to. Default: those in `PORTAL_ORIGIN`. |
| `PORTAL_PORT` | The port people (or the proxy) connect to. Default `8000`, open to the network; `127.0.0.1:8000` for a proxy on the same server. |
| `PORTAL_WORKERS` | Gunicorn worker processes. Default `3`. |
| `PORTAL_VERSION` | The image version to run, e.g. `1.2` (that release and its fixes). Default `latest`, the newest release. `edge` is the newest `main`, for trying changes before a release. |

## Upgrading

[Back up](#backups) first, then:

```sh
cd /opt/fusscut
git pull
docker compose pull
docker compose up -d
```

`latest` only moves when a release is published, not when `main` changes. With `PORTAL_VERSION` set, change it in `.env` to the new version first. Migrations only go forward, so to go back to an older version restore the backup you took before upgrading. Fusscut brings its database up to date when it starts. Your data stays in the `fusscut-data` volume.

## Backups

Everything (people, work logs, tasks, attendance, profile photos and settings) is one SQLite database in the
`fusscut-data` volume. Do not copy the file while Fusscut runs: the copy can be inconsistent. Use
Fusscut's own backup, which is safe while it runs and checked before it is kept:

```sh
./backup.sh    # writes backups/fusscut-YYYY-MM-DD.sqlite3 and deletes copies older than 14 days
```

Run it nightly from the host's crontab (`crontab -e`):

```
30 2 * * * /opt/fusscut/backup.sh
```

Backups hold everyone's records: keep them as private as the server, and copy them off it as well (to
another machine or offline storage), or a lost server takes them too.

### Restoring

This replaces all current data with the backup:

```sh
cd /opt/fusscut
docker compose stop portal
docker compose run --rm -T portal python manage.py restore --yes < backups/fusscut-2026-12-01.sqlite3
docker compose start portal
```

The file is checked before anything is replaced. A backup from an older version is brought up to date when
Fusscut starts.

## A lost password

```sh
docker compose exec portal python manage.py superadmin reset
```

It prints a new temporary password; the super admin chooses their own at the next sign-in. Admins and
employees who forget theirs ask the super admin, who issues a temporary password in Workspace.

## Development

Django and htmx, with SQLite. Use the Python version in [`.python-version`](.python-version).

```sh
python -m venv .venv && .venv/bin/pip install -r app/requirements.txt
.venv/bin/python app/manage.py migrate
.venv/bin/python app/manage.py seed        # sample data; wipes the development database
.venv/bin/python app/manage.py runserver 127.0.0.1:8765
.venv/bin/python app/manage.py test core
```

Sign in as `farhan@company.example` (employee), `kamal@company.example` (admin) or `walid@company.example`
(super admin), all with the password `fusscut`.

- [`app/README.md`](app/README.md): how the code is laid out, CI and releases.
- [`PRODUCT.md`](PRODUCT.md) and [`PLAN.md`](PLAN.md): what Fusscut is for, its scope and decisions.
- [`DESIGN.md`](DESIGN.md): the visual system.

## License

[AGPL-3.0](LICENSE).
