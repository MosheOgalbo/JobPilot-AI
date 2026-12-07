"""HTTP adapter. Import ``create_app`` from here in tests."""

from app.api.main import create_app

__all__ = ["create_app"]
