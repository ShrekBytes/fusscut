# Office Portal: one install per office. See README.md for setup, HTTPS, upgrades and backups.
FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore \
    PORTAL_DEBUG=0 \
    PORTAL_DB=/data/portal.sqlite3 \
    PORT=8000

WORKDIR /app
COPY app/requirements.txt .
RUN pip install -r requirements.txt

COPY app/ .
# Static files are collected at build time and served by the app (WhiteNoise); the key and address here
# exist only for this step.
RUN PORTAL_SECRET_KEY=build-only PORTAL_ORIGIN=https://build.invalid python manage.py collectstatic --no-input \
    && useradd --uid 10001 --no-create-home --home-dir /app --shell /usr/sbin/nologin portal \
    && mkdir /data && chown portal:portal /data

USER portal
VOLUME /data
EXPOSE 8000
# Also in compose.yaml, since OCI-format images (Podman's default) drop this line.
HEALTHCHECK --interval=30s --timeout=6s --start-period=30s --retries=3 CMD ["python", "portal/healthcheck.py"]
ENTRYPOINT ["./entrypoint.sh"]
