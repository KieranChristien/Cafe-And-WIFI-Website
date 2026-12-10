import pytest

from web import create_app
from web.extensions import db


@pytest.fixture
def app(monkeypatch, tmp_path):
    """Create an isolated Flask application for testing."""

    # Do not load a developer's local .env file.
    monkeypatch.setattr(
        "web.config.load_dotenv",
        lambda: None,
    )

    # Required application settings.
    monkeypatch.setenv(
        "FLASK_KEY",
        "pytest-only-secret",
    )
    monkeypatch.setenv(
        "DATABASE_URI",
        f"sqlite:///{tmp_path / 'cafe_test.db'}",
    )
    monkeypatch.setenv(
        "TOMTOM_API_KEY",
        "pytest-only-api-key",
    )

    monkeypatch.setenv("FLASK_DEBUG", "false")
    monkeypatch.setenv(
        "RATELIMIT_STORAGE_URI",
        "memory://",
    )

    # Ensure the optional Cloudinary group is consistently empty.
    for name in (
            "CLOUDINARY_NAME",
            "CLOUDINARY_KEY",
            "CLOUDINARY_SECRET",
    ):
        monkeypatch.delenv(name, raising=False)

    flask_app = create_app()

    flask_app.config.update(
        TESTING=True,
        WTF_CSRF_ENABLED=False,
    )

    with flask_app.app_context():
        db.create_all()

    yield flask_app

    with flask_app.app_context():
        db.session.remove()
        db.drop_all()
        db.engine.dispose()


@pytest.fixture
def client(app):
    """Provide a Flask test client."""
    return app.test_client()
