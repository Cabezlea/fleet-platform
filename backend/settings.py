"""Local single-user development configuration."""
from pathlib import Path
import os
import secrets

DATA_DIR = Path(os.environ.get("FLEET_DATA_DIR", Path.home() / ".fleet-platform"))
DATA_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
key_path = DATA_DIR / "secret.key"
if not key_path.exists():
    try:
        with key_path.open("x") as key:
            key.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
SECRET_KEY = key_path.read_text().strip()
DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3",
                         "NAME": DATA_DIR / "purchasing.sqlite3"}}
ROOT_URLCONF = "backend.urls"
INSTALLED_APPS = [
    "django.contrib.admin", "django.contrib.auth", "django.contrib.contenttypes",
    "django.contrib.sessions", "django.contrib.messages", "django.contrib.staticfiles",
    "backend.purchasing",
    "backend.fleet",
    "backend.supply",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "APP_DIRS": True,
    "OPTIONS": {"context_processors": [
        "django.template.context_processors.request",
        "django.contrib.auth.context_processors.auth",
        "django.contrib.messages.context_processors.messages",
    ]},
}]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + validator}
    for validator in ("UserAttributeSimilarityValidator", "MinimumLengthValidator",
                      "CommonPasswordValidator", "NumericPasswordValidator")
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
