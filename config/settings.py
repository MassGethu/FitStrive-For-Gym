"""
Django settings for FitStrive Gym.

Every value that differs between your laptop and the server (secrets, database,
email, hosts) comes from environment variables. Locally they are read from a
`.env` file in the project root (copy `.env.example`); on the host you set them
in its dashboard. Nothing secret is ever written in this file.
"""

import datetime
import warnings
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

# django-environ reads env vars and converts them to the right Python type
# (bool, list, database dict). The defaults here are only for values that are
# safe to default; SECRET_KEY and DATABASE_URL have none on purpose, so a
# missing setting fails loudly at startup instead of silently using a bad value.
env = environ.Env(
    DEBUG=(bool, False),
)

# Only read .env when it exists: on the host, real env vars are used instead.
if (BASE_DIR / ".env").exists():
    environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])
# Needed for HTTPS form posts behind a host's proxy, e.g. https://gym.example.com
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])


# --- Applications -------------------------------------------------------------

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Our apps. Each one owns one area of the PRD (see AGENTS.md "Project layout").
    "core",
    "accounts",
    "gyms",
    "memberships",
    "training",
    "workouts",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # Serves /static/ files when DEBUG is off (see "Static files" below).
    # Must sit right after SecurityMiddleware so static requests skip the rest.
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        # Templates live inside each app (e.g. accounts/templates/accounts/).
        # The shared base layout is in core/templates/base.html.
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.nav",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# --- Database -----------------------------------------------------------------
# One URL holds host, port, user, password and name, which is how hosts like
# Render and Railway hand the database to the app:
#   postgres://user:password@localhost:5432/fitstrive
DATABASES = {
    "default": env.db("DATABASE_URL"),
}
# Reuse connections for 60 s instead of opening one per request.
# On Vercel set CONN_MAX_AGE=0: serverless functions are frozen between
# requests, so a kept connection just sits open on Neon until it times out.
DATABASES["default"]["CONN_MAX_AGE"] = env.int("CONN_MAX_AGE", default=60)
# Neon's pooled address (host contains "-pooler") runs PgBouncer in
# transaction mode, which can't keep the server-side cursors Django uses for
# .iterator(). Django's docs say to turn them off behind such a pooler.
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = env.bool(
    "DB_POOLED", default=False
)


# --- Users and login ------------------------------------------------------------

# Must be set before the first migration: every other table that points at a
# user (memberships, programs, workout sessions) points at this model.
AUTH_USER_MODEL = "accounts.User"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:home"
LOGOUT_REDIRECT_URL = "accounts:login"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Password reset links stop working after 1 day (Django's default is 3 days).
PASSWORD_RESET_TIMEOUT = 60 * 60 * 24


# --- Email ----------------------------------------------------------------------
# Locally the console backend prints emails (like password resets) in the
# terminal running `runserver`. On the host, switch to SMTP and point it at the
# transactional email service from PRD section 9.
EMAIL_BACKEND = env(
    "EMAIL_BACKEND", default="django.core.mail.backends.console.EmailBackend"
)
EMAIL_HOST = env("EMAIL_HOST", default="localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=True)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="FitStrive <no-reply@localhost>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
# Shown on the consent screen as where to ask for account deletion (PRD section 7).
SUPPORT_EMAIL = env("SUPPORT_EMAIL", default="")
# Where "Bring it to your gym" on the public landing page sends a gym owner.
# Both are shown to anyone, so use a number and address you're happy to publish.
# With both set the button offers a choice; with neither there's no button.
LANDING_WHATSAPP = env("LANDING_WHATSAPP", default="")
LANDING_EMAIL = env("LANDING_EMAIL", default="")
# First day of the pilot. The internal pilot page (/internal/pilot/) counts
# its weeks from here for the PRD section 1 measures.
PILOT_START = datetime.date.fromisoformat(env("PILOT_START", default="2026-12-20"))


# --- Language and time ---------------------------------------------------------

LANGUAGE_CODE = "en-in"
# Store datetimes in UTC (USE_TZ) and show them in India time.
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True


# --- Static files ---------------------------------------------------------------

STATIC_URL = "static/"
# `collectstatic` copies every app's static files here for the server.
STATIC_ROOT = BASE_DIR / "staticfiles"
# WhiteNoise normally serves the collected copy in STATIC_ROOT. Vercel has no
# step that runs `collectstatic` and keeps its output, so instead WhiteNoise
# finds files straight in each app's static/ folder, as runserver does.
# Trade-off: file names carry no content hash, so after a deploy a phone may
# use the old app.css/log.js for up to WHITENOISE_MAX_AGE seconds.
WHITENOISE_USE_FINDERS = True
WHITENOISE_MAX_AGE = 60


def cache_landing_films(headers, path, url):
    """
    The landing page's films are megabytes that rarely change. s-maxage lets
    Vercel's own cache answer for them instead of running Django each time (it
    starts empty on every deploy); phones keep them for a day.
    """
    if "/core/landing/film/" in url:
        headers["Cache-Control"] = "public, max-age=86400, s-maxage=31536000"


WHITENOISE_ADD_HEADERS_FUNCTION = cache_landing_films
# WhiteNoise also looks in STATIC_ROOT and warns on every start when it is
# missing, which it always is on Vercel. Hide only that one warning.
warnings.filterwarnings("ignore", message="No directory at: .*staticfiles")

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


# --- Logging ----------------------------------------------------------------------
# With DEBUG off, Django's default logging only emails errors to ADMINS, and
# we have none, so a crash would leave no trace. Sending warnings and errors
# to the console puts every traceback in Vercel's function logs instead.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
}


# --- HTTPS behind a proxy ---------------------------------------------------------
# Render/Railway, and a Cloudflare tunnel during phone testing, end HTTPS at
# their proxy and talk to Django over plain http, adding this header to say
# the visitor used https. Trusting it makes request.is_secure() and the links
# we build (invite links, emails) use https. Only safe when every request
# comes through such a proxy, which is true on the host; locally, faking the
# header changes nothing that matters.
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


# --- Production security -----------------------------------------------------------
# These only switch on when DEBUG is off, so local http://localhost still works.
if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=True)
    SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=0)
