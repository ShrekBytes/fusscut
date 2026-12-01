"""The server's settings, read only from environment variables (see .env.example at the repo root).

Everything about the office itself is in its Workspace; this is only what the server needs to run.
"""
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.core.exceptions import ImproperlyConfigured


@dataclass(frozen=True)
class Server:
    debug: bool
    secret_key: str
    hosts: list
    origins: list


def _list(value):
    return [v.strip() for v in value.split(",") if v.strip()]


def read(environ) -> Server:
    debug = environ.get("PORTAL_DEBUG", "1") == "1"
    key = environ.get("PORTAL_SECRET_KEY", "")
    if not debug and not key:
        raise ImproperlyConfigured("Set PORTAL_SECRET_KEY to a long random value (see .env.example).")
    origins = _list(environ.get("PORTAL_ORIGIN", ""))
    if not debug and (not origins or any(urlsplit(o).scheme not in ("https", "http") for o in origins)):
        raise ImproperlyConfigured("Set PORTAL_ORIGIN to the address people open, e.g. https://portal.example.com")
    hosts = _list(environ.get("PORTAL_HOSTS", "")) or [urlsplit(o).hostname for o in origins]
    if debug and not hosts:
        hosts = ["localhost", "127.0.0.1"]
    return Server(debug=debug, secret_key=key or "dev-only-not-secret", hosts=hosts, origins=origins)
