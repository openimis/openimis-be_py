import os
from .common import DEBUG, BASE_DIR, MODE
from datetime import timedelta


AUTH_USER_MODEL = "core.User"

# Password validation
# https://docs.djangoproject.com/en/2.1/ref/settings/#auth-password-validators

if not DEBUG:
    AUTH_PASSWORD_VALIDATORS = [
        {
            "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
        },
        {
            "NAME": "core.utils.CustomPasswordValidator",
        }
    ]

# SECURITY WARNING: don't run without row security in production!
# Row security is dedicated to filter the data result sets according to users' right
# Example: user registered at a Health Facility should only see claims recorded for that Health Facility
ROW_SECURITY = os.environ.get("ROW_SECURITY", "True").lower() == "true"

# Quick-start development settings - unsuitable for production
# See https://docs.djangoproject.com/en/2.1/howto/deployment/checklist/

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = os.environ.get(
    "SECRET_KEY", "chv^^7i_v3-04!rzu&qe#+h*a=%h(ib#5w9n$!f2q7%2$qp=zz"
)
REMOTE_USER_AUTHENTICATION = os.environ.get("REMOTE_USER_AUTHENTICATION", "false").lower() == "true"

# SECURITY WARNING: impersonation lets a superuser act as any other user for the
# duration of a request (X-Impersonate-User header). It is a development and
# support aid, so it defaults to on in dev mode and off everywhere else.
# Setting it explicitly wins, which is the only way to turn it on in production.
IMPERSONATION_ENABLED = os.environ.get(
    "IMPERSONATION_ENABLED", "true" if MODE == "dev" else "false"
).lower() == "true"

GRAPHQL_MAX_QUERY_DEPTH = int(os.environ.get("GRAPHQL_MAX_QUERY_DEPTH", 15))
GRAPHQL_MAX_QUERY_ALIASES = int(os.environ.get("GRAPHQL_MAX_QUERY_ALIASES", 30))
GRAPHQL_MAX_QUERY_FIELDS = int(os.environ.get("GRAPHQL_MAX_QUERY_FIELDS", 1000))
GRAPHQL_MAX_QUERY_DIRECTIVES = int(os.environ.get("GRAPHQL_MAX_QUERY_DIRECTIVES", 20))
GRAPHQL_MAX_QUERY_COMPLEXITY = int(os.environ.get("GRAPHQL_MAX_QUERY_COMPLEXITY", 250000))
GRAPHQL_NESTED_CONNECTION_SIZE = int(os.environ.get("GRAPHQL_NESTED_CONNECTION_SIZE", 10))
GRAPHQL_INTROSPECTION_ENABLED = os.environ.get(
    "GRAPHQL_INTROSPECTION_ENABLED", "true" if MODE == "dev" else "false"
).lower() == "true"


GRAPHQL_JWT = {
    "JWT_VERIFY_EXPIRATION": True,
    "JWT_EXPIRATION_DELTA": timedelta(days=1),
    "JWT_REFRESH_EXPIRATION_DELTA": timedelta(days=30),
    "JWT_AUTH_HEADER_PREFIX": "Bearer",
    # Setting either of these invalidates every token already in circulation; see .env.example.
    "JWT_ISSUER": os.environ.get("JWT_ISSUER") or None,
    "JWT_AUDIENCE": os.environ.get("JWT_AUDIENCE") or None,
    "JWT_ENCODE_HANDLER": "core.jwt.jwt_encode_user_key",
    # Newer core forwards this handler to its provider registry.
    "JWT_DECODE_HANDLER": "core.jwt.jwt_decode_user_key",
    # This can be used to expose some resources without authentication
    "JWT_ALLOW_ANY_CLASSES": [
        "graphql_jwt.mutations.ObtainJSONWebToken",
        "graphql_jwt.mutations.Verify",
        "graphql_jwt.mutations.Refresh",
        "graphql_jwt.mutations.Revoke",
        "graphql_jwt.mutations.DeleteJSONWebTokenCookie",
        "graphql_jwt.refresh_token.mutations.DeleteRefreshTokenCookie",
        # Logging out has to work once the access token has expired, which is
        # exactly when the front end calls it.
        "core.schema.LogoutMutation",
        "core.schema.ResetPasswordMutation",
        "core.schema.SetPasswordMutation",
    ],
}

# Provisioning this key is the switch to deployment-key signing; there is no mode setting.
JWT_SIGNING_KEY = os.environ.get("JWT_SIGNING_KEY") or None


# Lockout mechanism configuration
AXES_FAILURE_LIMIT = int(os.getenv("LOGIN_LOCKOUT_FAILURE_LIMIT", 5))
AXES_COOLOFF_TIME = timedelta(minutes=int(os.getenv("LOGIN_LOCKOUT_COOLOFF_TIME", 5)))
AXES_ENABLED = True if os.environ.get("AXES_ENABLED", "true").lower() == "true" else False
AXES_CACHE = "default"

RATELIMIT_CACHE = os.getenv('RATELIMIT_CACHE', 'default')
RATELIMIT_KEY = os.getenv('RATELIMIT_KEY', 'ip')
RATELIMIT_RATE = os.getenv('RATELIMIT_RATE', '150/m')
RATELIMIT_METHOD = os.getenv('RATELIMIT_METHOD', 'ALL')
RATELIMIT_GROUP = os.getenv('RATELIMIT_GROUP', 'graphql')
RATELIMIT_SKIP_TIMEOUT = os.getenv('RATELIMIT_SKIP_TIMEOUT', 'False')


# session cookie validity = 8 hours
SESSION_COOKIE_AGE = 28800
SESSION_COOKIE_NAME = "openimis_session"
SESSION_COOKIE_SECURE = True
# CORS settings
CORS_ALLOW_CREDENTIALS = True


SESSION_COOKIE_SAMESITE = 'Lax'  # or 'None' if cross-site
USER_AGENT_CSRF_BYPASS = [bypass.strip() for bypass in os.getenv("USER_AGENT_CSRF_BYPASS", '').split(',') if bypass != '']
# Adjust other settings as needed for your specific application
# ...

# If using GraphQL, ensure the CSRF_EXEMPT_LIST includes your GraphQL endpoint
# CSRF_EXEMPT_LIST = ['/graphql/']  # Adjust as needed

# There used to be a default password for zip files but for security reasons, it was removed. Trying to export
# without a password defined is going to fail
MASTER_DATA_PASSWORD = os.environ.get("MASTER_DATA_PASSWORD", None)

# The label an authenticator app shows next to the account, from TOTPDevice's
# config_url. Deployment-specific, so it is read from the environment; the
# default keeps a fresh install from showing a bare username.
OTP_TOTP_ISSUER = os.environ.get("OTP_TOTP_ISSUER", "openIMIS")

# Installing the device apps registers them on the Django admin site, and
# django-otp defaults this to False - which puts the TOTP shared key and a QR
# link on every device's admin page. A superuser could then clone another
# user's authenticator, which is quieter than the password reset they can
# already do: the victim notices a reset, not a copied seed. The list view
# stays useful for spotting and deleting a lost device.
OTP_ADMIN_HIDE_SENSITIVE_DATA = True

PASSWORD_MIN_LENGTH = int(os.getenv('PASSWORD_MIN_LENGTH', 8))
PASSWORD_UPPERCASE = int(os.getenv('PASSWORD_UPPERCASE', 1))
PASSWORD_LOWERCASE = int(os.getenv('PASSWORD_LOWERCASE', 1))
PASSWORD_DIGITS = int(os.getenv('PASSWORD_DIGITS', 1))
PASSWORD_SYMBOLS = int(os.getenv('PASSWORD_SYMBOLS', 1))

CSP_DEFAULT_SRC = ["'self'"]
CSP_SCRIPT_SRC = ["'self'"]
CSP_STYLE_SRC = ["'self'"]
CSP_IMG_SRC = ["'self'", "data:"]  # Allows images from the same origin and base64 encoded images
CSP_FRAME_ANCESTORS = ["'self'"]
