"""One isolated deployment per company."""

from pathlib import Path
import os
import secrets

DATA_DIR = Path(os.environ.get("FLEET_DATA_DIR", Path.home() / ".fleet-platform"))
DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
BASE_DIR = Path(__file__).resolve().parent.parent
USE_POSTGRES = os.getenv("FLEET_POSTGRES") == "1"
LOCAL = os.getenv("FLEET_LOCAL") == "1"
DEBUG = not USE_POSTGRES
SECRET_KEY = os.getenv("FLEET_SECRET", "")
if USE_POSTGRES and not LOCAL and len(SECRET_KEY) < 50:
    raise RuntimeError("Provide a per-company FLEET_SECRET of at least 50 characters")
if not SECRET_KEY:
    key_path = DATA_DIR / "secret.key"
    if not key_path.exists():
        with key_path.open("x") as key:
            key.write(secrets.token_urlsafe(64))
    SECRET_KEY = key_path.read_text().strip()
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
if USE_POSTGRES:
    DATABASES = {
        "default": {
            "ENGINE": "backend.postgres",
            "NAME": os.environ["PGDATABASE"],
            "USER": os.environ["PGUSER"],
            "PASSWORD": os.getenv("PGPASSWORD", ""),
            "HOST": os.environ["PGHOST"],
            "PORT": os.getenv("PGPORT", "5432"),
            "CONN_MAX_AGE": 60,
            "CONN_HEALTH_CHECKS": True,
            "OPTIONS": {
                "connect_timeout": 8,
                "options": "-c lock_timeout=8000 -c statement_timeout=90000",
            },
        }
    }
    if not LOCAL:
        ALLOWED_HOSTS = [os.environ["FLEET_DOMAIN"]]
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SECURE_SSL_REDIRECT = True
        SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = True
        SECURE_HSTS_SECONDS = 86400
        SECURE_HSTS_INCLUDE_SUBDOMAINS = False
        SESSION_COOKIE_NAME = "__Host-fleet"
        CSRF_COOKIE_NAME = "__Host-fleet-csrf"
else:
    DATABASES = {
        "default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA_DIR / "purchasing.sqlite3"}
    }
SESSION_COOKIE_AGE = 28800
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SECURE_REFERRER_POLICY = "same-origin"
STATIC_ROOT = BASE_DIR / "staticfiles"
ROOT_URLCONF = "backend.urls"
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "backend.purchasing",
    "backend.fleet",
    "backend.supply",
    "backend.console",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "backend.console.middleware.LoginThrottle",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + validator}
    for validator in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
STATIC_URL = "static/"
TIME_ZONE = "America/Chicago"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Local trusted CAD intake. Keep source files off public media routes.
CAD_MAX_MIB = int(os.environ.get("FLEET_CAD_MAX_MIB", "100"))
CAD_TIMEOUT = int(os.environ.get("FLEET_CAD_TIMEOUT", "120"))
CAD_WORKER = os.environ.get("FLEET_CAD_WORKER", "local")

SHOP_NAME = os.environ.get("FLEET_SHOP_NAME", "South Trailers LLC")

UI_ROOT = BASE_DIR / "frontend" / "dist"
WHITENOISE_ROOT = UI_ROOT if UI_ROOT.exists() else None

if USE_POSTGRES and LOCAL:
    instance = os.getenv("FLEET_INSTANCE", "")
    if instance:
        SESSION_COOKIE_NAME = "fleet_" + instance
        CSRF_COOKIE_NAME = "fleet_csrf_" + instance
