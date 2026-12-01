#!/bin/sh
# Nightly backup of an Office Portal install, safe while it runs. Keeps the last 14 days in ./backups.
# Run from cron on the host, e.g.:  30 2 * * *  /opt/office-portal/backup.sh
set -eu
cd "$(dirname "$0")"
umask 077  # backups hold everyone's records: readable by this user only
mkdir -p backups
name="backups/portal-$(date +%Y-%m-%d).sqlite3"
trap 'rm -f "$name.part"' EXIT  # a failed run leaves no half-written copy
docker compose exec -T portal python manage.py backup > "$name.part"
mv "$name.part" "$name"
find backups -name 'portal-*.sqlite3' -mtime +13 -delete
