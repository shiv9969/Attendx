"""
AttendX central configuration. Private values go in info_local.py (never commit it).
Load order: info.py -> info_local.py -> environment variables (optional, for hosting).
"""
SECRET_KEY = "dev-only-change-me"     # required: long random value in production
COOKIE_SECURE = False                 # True when served over HTTPS
FLASK_DEBUG = False
TRUST_PROXY = False                   # True behind Nginx: reads X-Forwarded-For/Proto/Host
SESSION_HOURS = 12                    # how long a login lasts

DATABASE_URL = "sqlite:///attendx.db"

ADMIN_EMAIL = "admin@attendx.local"
ADMIN_PASSWORD = "ChangeMe123!"

QR_SESSION_EXPIRY_SECONDS = 300       # how long a QR code stays valid
PUBLIC_BASE_URL = ""                  # e.g. http://192.168.1.20:5000 so phones can reach the QR link

LOGIN_MAX_ATTEMPTS = 5                # failed logins per IP+email...
LOGIN_WINDOW_SECONDS = 900            # ...within this many seconds
