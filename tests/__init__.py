"""Unit tests. Run from the project folder with:  python -m unittest

The tests never read your personal .env (and never need real API keys or the internet)."""
import os

os.environ["TASTETRAIL_SKIP_DOTENV"] = "1"
