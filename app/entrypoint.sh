#!/bin/sh
# Starts the portal: checks the settings, brings the database up to date, then serves.
# Any other command (e.g. `python manage.py superadmin create ...`) runs as given.
set -e
if [ "$#" -eq 0 ]; then
    python manage.py check --deploy --fail-level WARNING
    python manage.py migrate --no-input
    exec gunicorn portal.wsgi --bind "0.0.0.0:${PORT:-8000}" --workers "${PORTAL_WORKERS:-3}" \
        --access-logfile - --forwarded-allow-ips '*' --no-control-socket
fi
exec "$@"
