"""Input validation. Every form value passes through here before it reaches the database."""
import re

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(\.[A-Za-z0-9-]{1,63})+$")
CODE_RE = re.compile(r"^[A-Z0-9][A-Z0-9_-]{1,29}$")
REG_RE = re.compile(r"^[A-Za-z0-9/_-]{1,40}$")
PASSWORD_MIN, PASSWORD_MAX = 8, 128
MAX_DB_ID = 2147483647


def get_text(form, key, max_len):
    """Trimmed non-empty text, no control characters, within max_len. Returns None if invalid."""
    value = (form.get(key) or "").strip()
    if not value or len(value) > max_len or any(ord(ch) < 32 for ch in value):
        return None
    return value


def get_email(form, key="email"):
    value = get_text(form, key, 254)
    if value is None:
        return None
    value = value.lower()
    return value if EMAIL_RE.match(value) else None


def get_code(form, key="code", max_len=30):
    value = get_text(form, key, max_len)
    if value is None:
        return None
    value = value.upper()
    return value if CODE_RE.match(value) else None


def get_reg(form, key="reg_no"):
    value = get_text(form, key, 40)
    return value if value and REG_RE.match(value) else None


def get_password(form, key="password"):
    value = form.get(key) or ""  # passwords are not stripped
    return value if PASSWORD_MIN <= len(value) <= PASSWORD_MAX else None


def get_choice(form, key, allowed):
    value = form.get(key)
    return value if value in allowed else None


def get_id(raw):
    """Parse a database id from user input. Returns None for anything out of range."""
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if 1 <= value <= MAX_DB_ID else None
