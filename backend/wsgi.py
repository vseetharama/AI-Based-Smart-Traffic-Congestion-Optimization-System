"""WSGI entry point; importing the Flask app does not start background services."""

from app import app

__all__ = ["app"]
