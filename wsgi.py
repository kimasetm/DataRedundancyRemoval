"""Production entry point used by Gunicorn: gunicorn -c gunicorn.conf.py wsgi:app"""

from dotenv import load_dotenv

load_dotenv()  # no-op on Render, where settings come from the dashboard

from app import create_app  # noqa: E402

app = create_app()
