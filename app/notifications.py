"""Optional SMTP email and Twilio SMS delivery for AttendX.

Delivery is disabled until the corresponding credentials are configured in info.py.
"""
import base64
import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import current_app


def email_enabled():
    cfg = current_app.config
    return bool(cfg.get("MAIL_SERVER") and cfg.get("MAIL_USERNAME") and cfg.get("MAIL_PASSWORD")
                and cfg.get("MAIL_DEFAULT_SENDER"))


def sms_enabled():
    cfg = current_app.config
    return bool(cfg.get("SMS_ENABLED", False) and cfg.get("TWILIO_ACCOUNT_SID")
                and cfg.get("TWILIO_AUTH_TOKEN") and cfg.get("TWILIO_FROM_NUMBER"))


def send_email(to, subject, body):
    """Send plain-text email. Returns False when not configured or delivery fails."""
    if not email_enabled():
        current_app.logger.info("Email skipped: SMTP is not configured.")
        return False
    cfg = current_app.config
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = cfg["MAIL_DEFAULT_SENDER"]
    message["To"] = to
    message.set_content(body)
    try:
        host, port = cfg["MAIL_SERVER"], int(cfg.get("MAIL_PORT", 587))
        if cfg.get("MAIL_USE_SSL"):
            with smtplib.SMTP_SSL(host, port, timeout=15) as server:
                server.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                server.send_message(message)
        else:
            with smtplib.SMTP(host, port, timeout=15) as server:
                server.ehlo()
                if cfg.get("MAIL_USE_TLS", True):
                    server.starttls()
                    server.ehlo()
                server.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
                server.send_message(message)
        return True
    except Exception:
        current_app.logger.exception("Email delivery failed.")
        return False


def send_sms(to, body):
    """Send SMS through Twilio REST API. Phone numbers must be E.164 formatted."""
    if not sms_enabled():
        current_app.logger.info("SMS skipped: Twilio is not configured.")
        return False
    cfg = current_app.config
    sid = cfg["TWILIO_ACCOUNT_SID"]
    token = cfg["TWILIO_AUTH_TOKEN"]
    payload = urlencode({"To": to, "From": cfg["TWILIO_FROM_NUMBER"], "Body": body}).encode()
    credentials = base64.b64encode(f"{sid}:{token}".encode()).decode()
    request = Request(
        f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json",
        data=payload,
        headers={"Authorization": f"Basic {credentials}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            return 200 <= response.status < 300
    except Exception:
        current_app.logger.exception("SMS delivery failed.")
        return False


def notify_user(user, subject, body):
    """Deliver the same notification to email and, when present, SMS."""
    email_ok = send_email(user.email, subject, body)
    phone = getattr(user, "phone", None)
    sms_ok = send_sms(phone, body) if phone else False
    return email_ok or sms_ok
