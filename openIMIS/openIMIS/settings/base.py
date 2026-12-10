"""
Django settings for openIMIS project.
"""
import ast
import json
import logging
import os
import sys

from ..openimisapps import openimis_apps, get_locale_folders
from datetime import timedelta
from .base_utils import locate_module_file
from .common import DEBUG, BASE_DIR, MODE, WEBSOCKETS_ENABLED
from .security import REMOTE_USER_AUTHENTICATION

# Makes openimis_apps available to other modules
OPENIMIS_APPS = openimis_apps()


def SITE_ROOT():
    root = os.environ.get("SITE_ROOT", "")
    if root == "":
        return root
    elif root.endswith("/"):
        return root
    else:
        return "%s/" % root


def SITE_URL():
    url = os.environ.get("SITE_URL", "")
    if url == "":
        return url
    elif url.endswith("/"):
        return url[:-1]
    else:
        return url


SITE_FRONT = os.environ.get("SITE_FRONT", "front")
FRONTEND_URL = (
    'https://' if 'https' in os.environ.get("PROTOS", '') else 'http://'
    ) + SITE_URL() + '/' + SITE_FRONT

# Application definition

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "graphene_django",
    "graphql_jwt.refresh_token.apps.RefreshTokenConfig",
    "test_without_migrations",
    "rest_framework",
    "rules",
    "health_check",  # templates; the checks are listed on the view in urls.py
    "django_apscheduler",
    *(["channels"] if WEBSOCKETS_ENABLED else []),  # WebSocket support
    "developer_tools",
    "drf_spectacular",  # Swagger UI for FHIR API
    "axes",
    # Second-factor device models only. django-otp's middleware, views and admin
    # integration all assume a Django session login; openIMIS logs in through the
    # tokenAuth GraphQL mutation, so core/auth/second_factor.py drives the models
    # directly. otp_totp is listed first so an authenticator code - the common
    # case - is tried before a recovery code.
    "django_otp",
    "django_otp.plugins.otp_totp",
    "django_otp.plugins.otp_static",
    "django_opensearch_dsl",
    "mptt",
    "hordak"
]
INSTALLED_APPS += OPENIMIS_APPS
INSTALLED_APPS += ["apscheduler_runner", "signal_binding", "receiver_binding"]  # Signal binding should be last installed module
IS_TESTING =  'test' in sys.argv

# Tests run without a provisioned keypair, so nothing would sign a token once
# the per-user signing key is gone, and core.auth.E001 fails the run before the
# first test. Ephemeral, never written to disk.
#
# globals(), not a plain name: split_settings execs every included file into one
# namespace, and security.py - included first - defines JWT_SIGNING_KEY on some
# trees and not others. This fills the gap without overwriting a real key.
if IS_TESTING and not globals().get("JWT_SIGNING_KEY"):
    JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY")
    if not JWT_SIGNING_KEY:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa

        JWT_SIGNING_KEY = (
            rsa.generate_private_key(public_exponent=65537, key_size=2048)
            .private_bytes(
                encoding=serialization.Encoding.PEM,
                format=serialization.PrivateFormat.PKCS8,
                encryption_algorithm=serialization.NoEncryption(),
            )
            .decode()
        )


_CORE_EXTENSIONS = {
    "graphql_jwt_backend": (
        "core.jwt_authentication.JSONWebTokenBackend",
        "graphql_jwt.backends.JSONWebTokenBackend",
    ),
    "basic_auth": (
        "core.auth.basic.SecondFactorBasicAuthentication",
        "rest_framework.authentication.BasicAuthentication",
    ),
    "graphql_jwt_middleware": (
        "core.middleware.CustomJSONWebTokenMiddleware",
        "graphql_jwt.middleware.JSONWebTokenMiddleware",
    ),
    "graphql_rate_limit": (
        "core.middleware.GraphQLRateLimitMiddleware",
        None,
    ),
    "graphql_enum_values": (
        "core.middleware.EnumValuesMiddleware",
        None,
    ),
    "default_axes_attributes": (
        "core.middleware.DefaultAxesAttributesMiddleware",
        None,
    ),
    "admin_logout": (
        "core.middleware.AdminLogoutMiddleware",
        None,
    ),
    "clear_user_context": (
        "core.middleware.ClearUserContextMiddleware",
        None,
    ),
    "security_headers": (
        "core.middleware.SecurityHeadersMiddleware",
        None,
    ),
    "remote_user": (
        "core.security.RemoteUserMiddleware",
        None,
    ),
}


def _core_module_classes(extensions):
    """Parse each core module source once; return {module_path: set(class_names)}."""
    module_paths = {
        core_path.rpartition(".")[0]
        for core_path, _ in extensions.values()
    }
    classes_by_module = {}
    for module_path in module_paths:
        module_file = locate_module_file(module_path)
        if module_file is None:
            classes_by_module[module_path] = set()
            continue
        try:
            source = module_file.read_text(encoding="utf-8")
            tree = ast.parse(source)
        except (OSError, UnicodeDecodeError, SyntaxError):
            classes_by_module[module_path] = set()
            continue
        classes_by_module[module_path] = {
            node.name
            for node in ast.walk(tree)
            if isinstance(node, ast.ClassDef)
        }
    return classes_by_module


def _resolve_core_extensions(extensions):
    """
    Resolve {name: (core_path, fallback)} to {name: resolved_path}.

    Uses AST inspection instead of import: base.py loads before CACHES and
    importing core at this stage would fail. Each core module source is parsed
    once and reused for every class lookup.
    """
    logger = logging.getLogger(__name__)
    classes_by_module = _core_module_classes(extensions)
    resolved = {}
    for name, (core_path, fallback) in extensions.items():
        module_path, _, class_name = core_path.rpartition(".")
        if class_name in classes_by_module.get(module_path, set()):
            resolved[name] = core_path
        elif fallback:
            logger.warning(
                "core is missing %s (%s); using fallback %s.",
                name,
                core_path,
                fallback,
            )
            resolved[name] = fallback
        else:
            logger.warning(
                "core is missing %s (%s); skipping.",
                name,
                core_path,
            )
            resolved[name] = None
    return resolved


_RESOLVED_CORE = _resolve_core_extensions(_CORE_EXTENSIONS)


def _middleware_stack(*entries):
    return [entry for entry in entries if entry]

AUTHENTICATION_BACKENDS = []

if os.environ.get("REMOTE_USER_AUTHENTICATION", "false").lower() == "true":
    AUTHENTICATION_BACKENDS += ["django.contrib.auth.backends.RemoteUserBackend"]

AUTHENTICATION_BACKENDS += [
    "axes.backends.AxesStandaloneBackend",
    "rules.permissions.ObjectPermissionBackend",
    _RESOLVED_CORE["graphql_jwt_backend"],
    "django.contrib.auth.backends.ModelBackend",
]

ANONYMOUS_USER_NAME = None

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "core.jwt_authentication.JWTAuthentication",
        _RESOLVED_CORE["basic_auth"],
        "rest_framework.authentication.SessionAuthentication",
    ],
    "EXCEPTION_HANDLER": "openIMIS.ExceptionHandlerDispatcher.dispatcher",
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}
if REMOTE_USER_AUTHENTICATION: 
    REST_FRAMEWORK["DEFAULT_AUTHENTICATION_CLASSES"].insert(
        0,
        "rest_framework.authentication.RemoteUserAuthentication",
    )

SPECTACULAR_SETTINGS = {
    'TITLE': 'FHIR R4',
    'DESCRIPTION': 'openIMIS FHIR R4 API',
    'VERSION': '1.0.0',
    'AUTHENTICATION_WHITELIST': [
        'core.jwt_authentication.JWTAuthentication',
        'api_fhir_r4.views.CsrfExemptSessionAuthentication'
    ],
}

MIDDLEWARE = _middleware_stack(
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    _RESOLVED_CORE["graphql_rate_limit"],
    "axes.middleware.AxesMiddleware",
    _RESOLVED_CORE["default_axes_attributes"],
    _RESOLVED_CORE["admin_logout"],
    "django.contrib.sessions.middleware.SessionMiddleware",
    _RESOLVED_CORE["clear_user_context"],
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
    _RESOLVED_CORE["security_headers"],
    "csp.middleware.CSPMiddleware",
)

if DEBUG:
    # Attach profiler middleware
    MIDDLEWARE.append(
        "django_cprofile_middleware.middleware.ProfilerMiddleware"
    )
    DJANGO_CPROFILE_MIDDLEWARE_REQUIRE_STAFF = False

if REMOTE_USER_AUTHENTICATION:
    MIDDLEWARE += _middleware_stack(_RESOLVED_CORE["remote_user"])
MIDDLEWARE += [
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "openIMIS.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "openIMIS.wsgi.application"

GRAPHENE = {
    "SCHEMA": "openIMIS.schema.schema",
    "RELAY_CONNECTION_MAX_LIMIT": 100,
    "GRAPHIQL_HEADER_EDITOR_ENABLED": True,
    # Keep the graphene-django 2 names of the enums generated from model choices
    # (e.g. PolicyStatus, not PolicyPolicyStatusChoices): clients may name them
    # in query variables.
    "DJANGO_CHOICE_FIELD_ENUM_V2_NAMING": True,
    "MIDDLEWARE": [
        # graphene 3 passes enum arguments as Python enum members; modules expect values.
        *([_RESOLVED_CORE["graphql_enum_values"]] if _RESOLVED_CORE.get("graphql_enum_values") else []),
        "openIMIS.tracer.TracerMiddleware",
        "openIMIS.schema.GQLUserLanguageMiddleware",
        _RESOLVED_CORE["graphql_jwt_middleware"],
    ],
}

if DEBUG:
    GRAPHENE['MIDDLEWARE'] += [
        "graphene_django.debug.DjangoDebugMiddleware"  # adds a _debug query to graphQL with sql debug info
    ]


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/2.1/howto/static-files/

STATIC_ROOT = os.path.join(BASE_DIR, "staticfiles")
STATIC_URL = "/%sstatic/" % SITE_ROOT()

MEDIA_URL = "/file_storage/"
MEDIA_ROOT = os.path.join(BASE_DIR, "file_storage/")

if not os.path.exists(MEDIA_ROOT):
    os.makedirs(MEDIA_ROOT)

STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    'staticfiles': {
        'BACKEND': "whitenoise.storage.CompressedManifestStaticFilesStorage",
    },
}


if WEBSOCKETS_ENABLED:
    ASGI_APPLICATION = "openIMIS.asgi.application"


# Django email settings
EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = os.environ.get("EMAIL_HOST", "localhost")
EMAIL_PORT = os.environ.get("EMAIL_PORT", "1025")
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.environ.get("EMAIL_USE_TLS", False)
EMAIL_USE_SSL = os.environ.get("EMAIL_USE_SSL", False)

# By default, the maximum upload size is 2.5Mb, which is a bit short for base64 picture upload
DATA_UPLOAD_MAX_MEMORY_SIZE = int(os.environ.get('DATA_UPLOAD_MAX_MEMORY_SIZE', 10 * 1024 * 1024))
