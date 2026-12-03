"""
AttendX single-source configuration.

Edit this file for local and production settings. Keep strong, private values
out of public repositories and never commit real credentials to a public repo.
"""
SECRET_KEY = "dev-only-change-me"     # replace with a long random value before deployment
COOKIE_SECURE = False                 # True when served over HTTPS
FLASK_DEBUG = False
TRUST_PROXY = False                   # True behind trusted Nginx
SESSION_HOURS = 12

DATABASE_URL = "sqlite:///attendx.db"

ADMIN_EMAIL = "admin@attendx.local"
ADMIN_PASSWORD = "ChangeMe123!"       # replace before deployment

QR_SESSION_EXPIRY_SECONDS = 300
PUBLIC_BASE_URL = ""                  # e.g. https://attendx.example.com

LOGIN_MAX_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 900
