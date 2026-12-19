"""Serve the React app and local API together."""
from pathlib import Path

from fastapi.staticfiles import StaticFiles

from backend.main import app

dist = Path(__file__).resolve().parents[1] / "frontend/dist"
app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")
