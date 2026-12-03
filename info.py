"""
AttendX single-source configuration.

Edit this file for local and production settings. Keep strong, private values
out of public repositories and never commit real credentials to a public repo.
"""
SECRET_KEY = "shiv"     # replace with a long random value before deployment
COOKIE_SECURE = False                 # True when served over HTTPS
FLASK_DEBUG = False
TRUST_PROXY = False                   # True behind trusted Nginx
SESSION_HOURS = 720

DATABASE_URL = "postgresql://neondb_owner:npg_zpfEPnlk5N2y@ep-nameless-sunset-azpqdzr2-pooler.c-3.ap-southeast-1.aws.neon.tech/neondb?sslmode=require&channel_binding=require"

ADMIN_EMAIL = "shivamnavinmishra5678@gmail.com"
ADMIN_PASSWORD = "shiv" # replace before deployment

QR_SESSION_EXPIRY_SECONDS = 300
PUBLIC_BASE_URL = "https://molecular-jemima-bob-bots-3abbcf9f.koyeb.app/"                  # e.g. https://attendx.example.com

# Email (SMTP). Gmail: smtp.gmail.com, port 587, TLS=True, SSL=False.
MAIL_SERVER = "smtp.gmail.com"
MAIL_PORT = 587
MAIL_USERNAME = "shivamnavinmishra5678@gmail.com"
MAIL_PASSWORD = "roft ppgu fdfi vkqj"                     # Gmail App Password, not your normal password
MAIL_DEFAULT_SENDER = "shivamnavinmishra5678@gmail.com"
MAIL_USE_TLS = True
MAIL_USE_SSL = False

# SMS is intentionally disabled for now. Set True only after configuring an SMS provider.
SMS_ENABLED = False
# SMS (Twilio). Use an E.164 sender number, e.g. +1... or your approved sender.
TWILIO_ACCOUNT_SID = ""
TWILIO_AUTH_TOKEN = ""
TWILIO_FROM_NUMBER = ""

LOGIN_MAX_ATTEMPTS = 5
LOGIN_WINDOW_SECONDS = 900
