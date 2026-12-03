"""Entry point. Local: `python wsgi.py`. Production: `gunicorn wsgi:app`.
(Named wsgi.py because the app/ package would shadow an app.py module.)"""
import os

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)),
            debug=bool(app.config.get("FLASK_DEBUG")))
