from decimal import Decimal

import pytest

from web import create_app
from web.extensions import db
from web.models.cafe import (
    Cafe,
    CafeAttribute,
    CafeOpeningHour,
    CafeReview,
)


@pytest.fixture
def app(monkeypatch, tmp_path):
    """Create an isolated application and SQLite database for each test."""
    monkeypatch.setattr("web.config.load_dotenv", lambda: None)

    monkeypatch.setenv("FLASK_KEY", "pytest-only-secret")
    monkeypatch.setenv(
        "DATABASE_URI",
        f"sqlite:///{tmp_path / 'cafe_test.db'}",
    )
    monkeypatch.setenv("TOMTOM_API_KEY", "pytest-only-api-key")
    monkeypatch.setenv("FLASK_DEBUG", "false")
    monkeypatch.setenv("RATELIMIT_STORAGE_URI", "memory://")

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
    """Return a Flask test client."""
    return app.test_client()


@pytest.fixture
def cafe_factory(app):
    """Create and commit a café; return its primary key.

    Committing is intentional: a later test-client request uses a different
    Flask application context and therefore a different scoped SQLAlchemy
    session. A mere flush would be rolled back when the setup context closes.
    """
    def create_cafe(**overrides):
        values = {
            "name": "Test Café",
            "img_url": "https://example.test/cafe.jpg",
            "location": "Soho",
            "seats": "10-20",
            "coffee_price": Decimal("2.50"),
        }
        values.update(overrides)

        with app.app_context():
            cafe = Cafe(**values)
            db.session.add(cafe)
            db.session.commit()
            return cafe.id

    return create_cafe


@pytest.fixture
def attribute_factory(app):
    """Create and commit an attribute; return its primary key."""
    def create_attribute(*, name, slug, category):
        with app.app_context():
            attribute = CafeAttribute(
                name=name,
                slug=slug,
                category=category,
            )
            db.session.add(attribute)
            db.session.commit()
            return attribute.id

    return create_attribute


@pytest.fixture
def attach_attributes(app):
    """Attach committed attribute IDs to a café and commit the association."""
    def attach(cafe_id, attribute_ids):
        with app.app_context():
            cafe = db.session.get(Cafe, cafe_id)
            assert cafe is not None

            for attribute_id in attribute_ids:
                attribute = db.session.get(
                    CafeAttribute,
                    attribute_id,
                )
                assert attribute is not None
                cafe.add_attribute(attribute)

            db.session.commit()

    return attach


@pytest.fixture
def review_factory(app):
    """Create and commit a review for a café; return its primary key."""
    def create_review(
        cafe_id,
        *,
        name="Test Reviewer",
        body="Good coffee.",
        rating=5,
    ):
        with app.app_context():
            review = CafeReview(
                cafe_id=cafe_id,
                name=name,
                body=body,
                rating=rating,
            )
            db.session.add(review)
            db.session.commit()
            return review.id

    return create_review


@pytest.fixture
def opening_hours_factory(app):
    """Create and commit one weekday schedule for a café."""
    def create_opening_hours(
        cafe_id,
        *,
        weekday,
        opens_at=None,
        closes_at=None,
    ):
        with app.app_context():
            hours = CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=weekday,
                opens_at=opens_at,
                closes_at=closes_at,
            )
            db.session.add(hours)
            db.session.commit()
            return hours.id

    return create_opening_hours