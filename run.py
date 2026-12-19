"""Local development entry point.

Usage:
    python run.py
Then open http://127.0.0.1:5000
"""

from dotenv import load_dotenv

load_dotenv()  # read .env before the app reads its settings

from app import create_app  # noqa: E402

app = create_app()

if __name__ == "__main__":
    app.run(debug=True)
