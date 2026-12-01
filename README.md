# Office Portal

A work log, task and attendance app for one office. Each office runs its own install on its own server, with
its own data. Free software under the AGPL-3.0 (`LICENSE`).

This guide takes you from nothing to a working portal served over HTTPS. You need a Linux server with
[Docker](https://docs.docker.com/engine/install/) (with the Compose plugin) and a host name people will open,
such as `portal.example.com`. Developing the app itself: see `app/README.md`.

## 1. First setup

```sh
git clone https://github.com/ShrekBytes/office-portal.git /opt/office-portal
cd /opt/office-portal
cp .env.example .env
```

Edit `.env`:

- `PORTAL_SECRET_KEY`: paste the output of `openssl rand -hex 32`. Keep it secret and keep it the same
  across upgrades (a new one signs everyone out).
- `PORTAL_ORIGIN`: the address people will open, e.g. `https://portal.example.com`.

Start it:

```sh
docker compose up -d --build
docker compose ps        # "healthy" after a few seconds
```

The portal refuses to start without a secret key or an address, or if Django's deployment checks fail;
`docker compose logs portal` says why.

Podman works too: use `podman compose` wherever this guide says `docker compose` (for `backup.sh`, install
`podman-docker`). After changing `.env`, run `podman compose down` before `up -d`, since Podman does not
recreate the container on its own.

Create the super admin (the person who sets the portal up). Use your office's name and
[time zone](https://en.wikipedia.org/wiki/List_of_tz_database_time_zones):

```sh
docker compose exec portal python manage.py superadmin create \
    --email it@example.com --name "Full Name" --office "Your Office" --time-zone Europe/London
```

It prints a temporary password. Set up HTTPS (next section), open the portal, sign in and choose your own
password. Then in **Workspace**, set the office's weekend days and first day of the week (a new install
assumes a Saturday and Sunday weekend and weeks from Monday), and add your people.

## 2. HTTPS

The portal speaks plain HTTP on `127.0.0.1:8000`, reachable only from the server itself. Put any reverse
proxy or tunnel that terminates HTTPS in front of it; it must pass the original `Host` and set
`X-Forwarded-Proto: https` (both examples below do). The portal redirects plain HTTP to HTTPS and tells
browsers to use HTTPS only (HSTS). So `curl http://127.0.0.1:8000` on the server answers with a redirect to
HTTPS (or 400 for a host name it doesn't know); check through the proxy instead, or with `docker compose ps`.

`PORTAL_ORIGIN` must be exactly the address people type, `https://` included (`https://portal.example.com`, or
with its port if it is not 443). The portal answers only to the host names in it; to add other names, list
them in `PORTAL_HOSTS` (comma-separated, no scheme). After changing `.env`, run `docker compose up -d`.

### Caddy

[Caddy](https://caddyserver.com/docs/install) on the same server gets and renews the certificate itself. With
the host name's DNS pointing at the server and ports 80 and 443 open, `/etc/caddy/Caddyfile`:

```
portal.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

then `sudo systemctl reload caddy`.

### Cloudflare Tunnel

No open ports needed. In the Cloudflare dashboard (Zero Trust → Networks → Tunnels), create a tunnel, copy
its token, and add a public host name `portal.example.com` with service `http://portal:8000`. Put the token
in `.env` as `CLOUDFLARE_TUNNEL_TOKEN=…` and add `compose.override.yaml` next to `compose.yaml`:

```yaml
services:
  tunnel:
    image: cloudflare/cloudflared:latest
    command: tunnel --no-autoupdate run
    environment:
      TUNNEL_TOKEN: ${CLOUDFLARE_TUNNEL_TOKEN}
    restart: unless-stopped
```

then `docker compose up -d`.

## 3. Upgrading

Back up first (section 5), then:

```sh
cd /opt/office-portal
git pull
docker compose up -d --build
```

The portal brings its database up to date when it starts. Your data stays in the `portal-data` volume.

## 4. A lost super admin password

```sh
docker compose exec portal python manage.py superadmin reset
```

It prints a new temporary password; the super admin chooses their own at the next sign-in. Admins and
employees who forget theirs ask the super admin, who issues a temporary password in Workspace.

## 5. Backups

Everything (people, work logs, tasks, attendance, profile photos and settings) is one SQLite database in the
`portal-data` volume. Do not copy the file while the portal runs: the copy can be inconsistent. Use the
portal's own backup, which is safe while it runs and checked before it is kept:

```sh
./backup.sh    # writes backups/portal-YYYY-MM-DD.sqlite3 and deletes copies older than 14 days
```

Run it nightly from the host's crontab (`crontab -e`):

```
30 2 * * * /opt/office-portal/backup.sh
```

Backups hold everyone's records: keep them as private as the server, and copy them off it as well (to
another machine or offline storage), or a lost server takes them too.

### Restoring

This replaces all current data with the backup:

```sh
cd /opt/office-portal
docker compose stop portal
docker compose run --rm -T portal python manage.py restore --yes < backups/portal-2026-12-01.sqlite3
docker compose start portal
```

The file is checked before anything is replaced. A backup from an older version is brought up to date when
the portal starts.

## Settings

All in `.env` (see `.env.example`); nothing about your office goes there. The office's name, time zone,
weekend, first day of the week and holidays are set by the super admin in Workspace.

| Variable | |
| --- | --- |
| `PORTAL_SECRET_KEY` | Required. At least 50 random characters. |
| `PORTAL_ORIGIN` | Required. The address people open, e.g. `https://portal.example.com`. Several: comma-separated. |
| `PORTAL_HOSTS` | Host names the portal answers to. Default: those in `PORTAL_ORIGIN`. |
| `PORTAL_PORT` | The port on `127.0.0.1` the proxy forwards to. Default `8000`. |
| `PORTAL_WORKERS` | Gunicorn worker processes. Default `3`. |
