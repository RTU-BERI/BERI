"Настройки Django для БЕРИ."

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent


env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("DJANGO_SECRET_KEY")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
PAYMENT_ADAPTER = env("PAYMENT_ADAPTER", default="disabled")
PAYMENT_TEST_SCENARIO = env("PAYMENT_TEST_SCENARIO", default="succeeded")

PAYMENT_PENDING_DELAY_SECONDS = env.int("PAYMENT_PENDING_DELAY_SECONDS", default=30)
PAYMENT_PENDING_RESULT = env("PAYMENT_PENDING_RESULT", default="succeeded")
if PAYMENT_PENDING_DELAY_SECONDS < 30 or PAYMENT_PENDING_RESULT not in {"succeeded", "failed"}:
    raise ValueError("Pending payments need a delay of at least 30 seconds and a final test result.")

if PAYMENT_ADAPTER not in {"disabled", "test"}:
    raise ValueError("Unsupported payment adapter configuration.")

if PAYMENT_TEST_SCENARIO not in {"succeeded", "failed", "pending"}:
    raise ValueError("Unsupported payment test scenario.")

if PAYMENT_ADAPTER == "test" and not DEBUG:
    raise ValueError("Test payment adapter is allowed only in DEBUG mode.")

ALLOWED_HOSTS = env.list(
    "DJANGO_ALLOWED_HOSTS",
    default=["localhost", "127.0.0.1"],
)


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "apps.accounts",
    "apps.catalog",
    "apps.pickup_points",
    "apps.inventory",
    "apps.reservations",
    "apps.rentals",
    "apps.payments",
    "apps.notifications",
]

AUTH_USER_MODEL = 'accounts.Account'

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# Database
# https://docs.djangoproject.com/en/5.2/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': env('DB_NAME'),
        'USER': env('DB_USER'),
        'PASSWORD': env('DB_PASSWORD'),
        'HOST': env('DB_HOST'),
        'PORT': env.int('DB_PORT'),
        'OPTIONS': {'connect_timeout': 5},
    }
}


# Password validation
# https://docs.djangoproject.com/en/5.2/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{validator}"}
    for validator in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]


LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True


STATIC_URL = 'static/'

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# S1-P4 local demo: the env flag alone cannot assert a safe server binding.
BERI_DEMO_REGISTRATION_ENABLED = env.bool("BERI_DEMO_REGISTRATION_ENABLED", default=False)
BERI_LOCAL_BIND_CONFIRMED = False  # set only by run_local_demo, or explicit tests
CACHES = {
    "default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"},
    "auth_demo": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "beri-auth-demo"},
}
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = not DEBUG or env.bool("DJANGO_COOKIE_SECURE", default=True)
CSRF_COOKIE_HTTPONLY = False
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE
