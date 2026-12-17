"""
Django settings for Couch Owl.

All configuration comes from environment variables (see .env.example).
Without a .env file, safe-ish development defaults are used.
"""

from datetime import timedelta
from pathlib import Path

import environ

from config.mail import mailer_from_url
from config.security import check_secret_key, security_settings
from config.version import get_version

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
# Read .env if present (local development). In Docker, variables come from compose.
environ.Env.read_env(BASE_DIR / ".env")

# The product name, shown in the page title, navigation, footer, PWA manifest and as the
# default e-mail sender. Code and templates use APP_NAME instead of spelling it out.
APP_NAME = "Couch Owl"
VERSION = get_version()

# --- Core ---------------------------------------------------------------------

DEBUG = env.bool("DEBUG", default=False)
SECRET_KEY = env("SECRET_KEY", default="django-insecure-dev-only-change-me" if DEBUG else None)
check_secret_key(SECRET_KEY, DEBUG)

# --- Address, reverse proxy and HTTPS (rules: config/security.py) ------------------
# SITE_URL: the public address, e.g. https://couchowl.example.com. Determines the allowed
# host, trusted origin for forms, secure cookies and HSTS, and the links in e-mails.
# TRUSTED_PROXY_COUNT: number of reverse proxies in front of Couch Owl (like Express's
# "trust proxy"). Only then are X-Forwarded-For/-Proto believed.
TRUSTED_PROXY_COUNT = env.int("TRUSTED_PROXY_COUNT", default=0)
_security = security_settings(
    env("SITE_URL", default=""),
    TRUSTED_PROXY_COUNT,
    env.int("HSTS_SECONDS", default=None),
)
SITE_URL = _security.site_url
# localhost is always allowed so the container healthcheck works with any configuration
ALLOWED_HOSTS = [
    *_security.allowed_hosts,
    *env.list("ALLOWED_HOSTS", default=[]),
    "localhost",
    "127.0.0.1",
]
CSRF_TRUSTED_ORIGINS = [
    *_security.csrf_trusted_origins,
    *env.list("CSRF_TRUSTED_ORIGINS", default=[]),
]
SECURE_PROXY_SSL_HEADER = _security.proxy_ssl_header
# Cookies only travel over https (if SITE_URL uses https)
SESSION_COOKIE_SECURE = _security.https
CSRF_COOKIE_SECURE = _security.https
# HSTS: browsers remember to use only https for this host. Not for subdomains (they may
# belong to other services) and no preload list (hard to undo).
SECURE_HSTS_SECONDS = _security.hsts_seconds
# No http -> https redirect (SECURE_SSL_REDIRECT): the reverse proxy does that, and the
# container's healthcheck talks plain http.
# `manage.py check --deploy` warns about these deliberate choices:
SILENCED_SYSTEM_CHECKS = [
    "security.W005",  # HSTS without subdomains
    "security.W021",  # HSTS without preload
    "security.W008",  # no SSL redirect
]

# Directory for all runtime data: database, poster cache, backups.
# In Docker this is a volume mounted at /data.
DATA_DIR = Path(env("DATA_DIR", default=str(BASE_DIR / "data")))
DATA_DIR.mkdir(parents=True, exist_ok=True)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "axes",
    "core",
    "accounts",
    "catalog",
    "imports",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # Every page requires login unless the view is marked with @login_not_required
    "django.contrib.auth.middleware.LoginRequiredMiddleware",
    # Must come after AuthenticationMiddleware: applies the user's profile language
    "accounts.middleware.UserLanguageMiddleware",
    # Must come after AuthenticationMiddleware: moves the login's expiry once a day
    "accounts.middleware.SessionRenewalMiddleware",
    # Cookie with the time of the last change, for pages restored by the back button
    "core.middleware.DataVersionMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Should be last: turns axes lockouts into a proper "locked out" response
    "axes.middleware.AxesMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.template.context_processors.i18n",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.app",
            ],
        },
    },
]

# Form fields in Pico's order: label, input, errors, help text (core/templates/forms/)
FORM_RENDERER = "core.forms.FormRenderer"

# --- Database -----------------------------------------------------------------
# SQLite by default; PostgreSQL via e.g. DATABASE_URL=postgres://user:pass@db:5432/couchowl

DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{DATA_DIR / 'db.sqlite3'}"),
}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Auth ---------------------------------------------------------------------

AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "core:dashboard"
LOGOUT_REDIRECT_URL = "accounts:login"
# Users stay logged in until they haven't visited for SESSION_DAYS days
# (renewed at most once a day by accounts.middleware.SessionRenewalMiddleware)
SESSION_COOKIE_AGE = env.int("SESSION_DAYS", default=90) * 24 * 3600

AUTHENTICATION_BACKENDS = [
    # Must be first: rejects logins while a username/IP combination is locked out
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

# How long an invitation link stays valid
INVITATION_EXPIRY_DAYS = env.int("INVITATION_EXPIRY_DAYS", default=7)
# How long a password reset link stays valid (Django setting, in seconds)
PASSWORD_RESET_TIMEOUT = env.int("PASSWORD_RESET_TIMEOUT_HOURS", default=24) * 3600
# Max. "forgot password" requests per IP address and hour
PASSWORD_RESET_RATE_LIMIT = 5
# Max. attempts to confirm "Reset my data" with the password, per user and hour
RESET_DATA_RATE_LIMIT = 5
# Max. wrong current passwords when changing the password, per user and hour
PASSWORD_CHANGE_RATE_LIMIT = 5

# --- Brute-force protection (django-axes) ---------------------------------------
# After AXES_FAILURE_LIMIT failed logins, the combination of username and IP address
# is locked for AXES_COOLOFF_TIME. Admins can unlock early: manage.py axes_reset
AXES_FAILURE_LIMIT = env.int("AXES_FAILURE_LIMIT", default=5)
AXES_COOLOFF_TIME = timedelta(minutes=env.int("AXES_COOLOFF_MINUTES", default=60))
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
AXES_LOCKOUT_TEMPLATE = "accounts/locked_out.html"
# The real client address behind reverse proxies (TRUSTED_PROXY_COUNT), same as for
# Couch Owl's own rate limits
AXES_CLIENT_IP_CALLABLE = "accounts.throttle.client_ip"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# --- Internationalization -----------------------------------------------------
# UI texts live in locale/<lang>/LC_MESSAGES/django.po. Source strings are English.

# Language names in their own language, so everyone finds theirs
LANGUAGES = [
    ("en", "English"),
    ("de", "Deutsch"),
]
# Fallback interface language: for visitors whose browser language has no translation,
# and for users whose region's main language has none
LANGUAGE_CODE = env("DEFAULT_LANGUAGE", default="en")
LOCALE_PATHS = [BASE_DIR / "locale"]
USE_I18N = True

TIME_ZONE = env("TIME_ZONE", default="Europe/Berlin")
USE_TZ = True

# Region for new users whose browser doesn't reveal a country (empty: US).
# Languages for movie/show texts are derived from the region (accounts/regions.py).
DEFAULT_REGION = env("DEFAULT_REGION", default="")

# --- TMDB -----------------------------------------------------------------------
# "API Read Access Token" from https://www.themoviedb.org/settings/api (sent as Bearer header)

TMDB_API_TOKEN = env("TMDB_API_TOKEN", default="")
# Movie/show data older than this is reloaded from TMDB when someone opens it
TMDB_MAX_AGE = timedelta(hours=24)
# How long search results are reused for the same query and language
TMDB_SEARCH_CACHE_SECONDS = 3600
# Max. searches per user and minute (protects the TMDB quota; live search is debounced)
SEARCH_RATE_LIMIT = 60
# Downloaded posters (see catalog/posters.py)
POSTER_CACHE_DIR = DATA_DIR / "posters"

# --- Dashboard ------------------------------------------------------------------
# New seasons of followed shows that start within this many months are announced
ANNOUNCEMENT_MONTHS = env.int("ANNOUNCEMENT_MONTHS", default=3)

# --- About page and legal links ----------------------------------------------------
# Source code link on the About page. The AGPL requires that users of a modified version
# can get its source code: whoever runs a changed copy points this to their own code.
SOURCE_URL = env("SOURCE_URL", default="https://github.com/okoetter/couchowl")
# Optional links to the operator's legal notice and privacy policy (footer, About page)
IMPRINT_URL = env("IMPRINT_URL", default="")
PRIVACY_URL = env("PRIVACY_URL", default="")

# --- Backups --------------------------------------------------------------------
# `manage.py backup` (nightly in the container) writes a consistent copy of the SQLite
# database here and keeps the newest BACKUP_KEEP. The host backs up this directory.

BACKUP_DIR = Path(env("BACKUP_DIR", default=str(DATA_DIR / "backups")))
BACKUP_KEEP = env.int("BACKUP_KEEP", default=3)

# --- Cache ----------------------------------------------------------------------
# File-based, so all gunicorn worker processes share it (rate limits, TMDB search results).

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.filebased.FileBasedCache",
        "LOCATION": DATA_DIR / "cache",
    }
}

# --- Static files -------------------------------------------------------------

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

# --- E-mail -------------------------------------------------------------------
# Optional. Without EMAIL_URL, features that need e-mail are hidden.
# Development: EMAIL_URL=consolemail://  (mails are printed to the terminal)

EMAIL_ENABLED = "EMAIL_URL" in env
MAILERS = {"default": mailer_from_url(env("EMAIL_URL"))} if EMAIL_ENABLED else {}
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default=f"{APP_NAME} <couchowl@localhost>")

# --- Logging ------------------------------------------------------------------

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", default="INFO")},
    # httpx logs every request at INFO level; only show problems
    "loggers": {"httpx": {"level": "WARNING"}, "httpcore": {"level": "WARNING"}},
}
