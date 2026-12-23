"""Fusscut settings. Everything about one office lives in its Workspace; only the server is set here."""
import os
from pathlib import Path

from portal import env

BASE_DIR = Path(__file__).resolve().parent.parent
SERVER = env.read(os.environ)

SECRET_KEY = SERVER.secret_key
DEBUG = SERVER.debug
INTERNAL_IPS = ["127.0.0.1"]
ALLOWED_HOSTS = SERVER.hosts

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "core.middleware.SignInRequired",
    "core.middleware.OfficeSettings",
    "core.middleware.NoStore",
    "core.middleware.FirstPassword",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "portal.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.debug",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context.h12",
            ],
        },
    },
]
WSGI_APPLICATION = "portal.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": SERVER.db or BASE_DIR / "data" / "fusscut.sqlite3",
        # IMMEDIATE: a save waits its turn (up to `timeout` seconds) from its start. By default SQLite lets it read
        # first and then refuses it at once, "database is locked", if another worker saved meanwhile.
        "OPTIONS": {"init_command": "PRAGMA journal_mode=WAL;", "transaction_mode": "IMMEDIATE", "timeout": 20},
    }
}

AUTH_USER_MODEL = "core.User"
AUTH_PASSWORD_VALIDATORS = [{"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"}]
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "home"
LOGOUT_REDIRECT_URL = "login"
SESSION_COOKIE_AGE = 60 * 60 * 24 * 30

LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"  # storage; pages use the office's time zone from the Workspace
USE_I18N = False
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# PORTAL_ORIGIN is the address people open (several separated by commas): http:// on the office network, or
# https:// behind a reverse proxy or tunnel that terminates HTTPS.
CSRF_TRUSTED_ORIGINS = SERVER.origins
if not DEBUG:
    STORAGES = {"staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"}}
    STATIC_ROOT = BASE_DIR / "staticfiles"
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    if SERVER.https:
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SECURE_SSL_REDIRECT = True
        SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
        SECURE_HSTS_INCLUDE_SUBDOMAINS = True  # subdomains of the portal's own host name only
        SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
        # HSTS preload is a promise for a whole domain on browsers' built-in lists: each office decides that itself.
        SILENCED_SYSTEM_CHECKS = ["security.W021"]
    else:
        # Plain HTTP on the office network was chosen with an http:// origin: the HTTPS-only checks don't apply.
        SILENCED_SYSTEM_CHECKS = ["security.W004", "security.W008", "security.W012", "security.W016"]
    # Errors go to the container's log (docker compose logs), never by email.
    LOGGING = {
        "version": 1,
        "disable_existing_loggers": False,
        "handlers": {"console": {"class": "logging.StreamHandler"}},
        "root": {"handlers": ["console"], "level": "WARNING"},
    }
