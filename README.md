# AttendX

Multi-college attendance platform built with Flask. Runs in any modern browser on phones, tablets and laptops.

Roles: platform admin, college admin, teacher, student. Teachers start QR attendance sessions. Students scan the code and confirm. Duplicate marks are blocked by a database constraint. Reports export to CSV.

## Configuration

**All application settings are managed in the root `info.py` file.** Edit that file before running locally or deploying. AttendX does not require `info_local.py`, a `.env` file, or environment-variable configuration.

Set at least a strong, unique `SECRET_KEY` and secure `ADMIN_PASSWORD` in `info.py` before exposing the app publicly. Keep private configuration out of public repositories.

## Quick start (Windows, macOS, Linux, Termux)

    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    python wsgi.py

Open http://127.0.0.1:5000 and log in using `ADMIN_EMAIL` and `ADMIN_PASSWORD` from `info.py`.

Termux: `pkg install python`, then run the same commands. Use it for testing only.

## Using AttendX from phones

1. Put the computer and phones on the same Wi-Fi.
2. Find the computer's address (for example 192.168.1.20).
3. Set `PUBLIC_BASE_URL = "http://192.168.1.20:5000"` in `info.py`, then restart.
4. Phones open http://192.168.1.20:5000. QR codes then point to an address phones can reach.

## Workflow

1. A college registers at /register-college. The admin approves it on the dashboard.
2. The college admin adds teachers and students to the roster. Each person has an email and a registration number.
3. People activate their account at /activate with those two values and choose a password.
4. The college admin creates subjects, assigns teachers and enrolls students.
5. The teacher starts a session on a subject and shows the QR code. Students scan it, confirm, and see the result.
6. Teachers and college admins download attendance as CSV.

## Email and SMS notifications

Email uses SMTP and SMS uses Twilio. Configure these values in `info.py`:
- `MAIL_SERVER`, `MAIL_PORT`, `MAIL_USERNAME`, `MAIL_PASSWORD`, `MAIL_DEFAULT_SENDER`
- `MAIL_USE_TLS` / `MAIL_USE_SSL` (enable only the mode supported by your SMTP host)
- `SMS_ENABLED` (currently `False`), `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `TWILIO_FROM_NUMBER`

For Gmail, use `smtp.gmail.com`, port `587`, TLS enabled, and a Google App Password (not your regular Gmail password). Never commit real credentials to a public repository. SMS recipients are entered in international E.164 format (for example `+919876543210`) when a college admin adds a roster member. Twilio must be active and permitted to send to the destination country.

When configured, AttendX sends email/SMS account notifications, college status updates and attendance confirmations. Roster activation uses a six-digit OTP delivered by email and/or SMS; it expires after 10 minutes and allows at most five attempts. Password-reset links are delivered by email, expire after one hour, and become invalid after a successful password change. If a provider is not configured, its delivery is skipped and logged; local development can still activate accounts without OTP.

## Production

Update these settings directly in `info.py`:
- Set a long, random `SECRET_KEY`.
- Set a strong `ADMIN_PASSWORD`.
- Set `COOKIE_SECURE = True` when served over HTTPS.
- Set `TRUST_PROXY = True` when running behind a trusted Nginx reverse proxy.
- Set `DATABASE_URL` to your production database URL.
- Set `PUBLIC_BASE_URL` to the public HTTPS address.

Install the PostgreSQL driver if using PostgreSQL:

    pip install psycopg2-binary

Run with Gunicorn:

    gunicorn -w 2 -b 0.0.0.0:8000 wsgi:app

Use Nginx with HTTPS in front of Gunicorn.

## Docker

    docker build -t attendx .
    docker run -p 8000:8000 -v attendx-data:/app/instance attendx

## Tests

    python -m pytest -q

## Health check

GET /health returns 200 when the database responds and 503 otherwise.

## Security notes

- Use strong, unique production values for `SECRET_KEY` and `ADMIN_PASSWORD` in `info.py`.
- Do not publish private configuration values in a public repository.
- Scan tokens are random, expire, and are checked on the server. Attendance is recorded with a POST, never a GET.
