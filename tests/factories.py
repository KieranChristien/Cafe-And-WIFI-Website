"""Small model factories for tests that already have an app context."""

from decimal import Decimal

from web.extensions import db
from web.models.cafe import (
    Cafe,
    CafeAttribute,
    CafeOpeningHour,
    CafePhoto,
    CafeReview,
)


def make_cafe(**overrides) -> Cafe:
    values = {
        "name": "Test Café",
        "img_url": "https://example.test/cafe.jpg",
        "location": "Soho",
        "seats": "10-20",
        "coffee_price": Decimal("2.50"),
    }
    values.update(overrides)

    cafe = Cafe(**values)
    db.session.add(cafe)
    db.session.flush()

    return cafe


def make_attribute(
    *,
    name: str,
    slug: str,
    category: str,
) -> CafeAttribute:
    attribute = CafeAttribute(
        name=name,
        slug=slug,
        category=category,
    )
    db.session.add(attribute)
    db.session.flush()

    return attribute


def make_review(
    cafe: Cafe,
    *,
    name="Test Reviewer",
    body="Good coffee.",
    rating=5,
) -> CafeReview:
    review = CafeReview(
        name=name,
        body=body,
        rating=rating,
    )

    assert cafe.add_review(review)

    db.session.flush()

    return review


def make_opening_hours(
    cafe: Cafe,
    *,
    weekday: int,
    opens_at=None,
    closes_at=None,
) -> CafeOpeningHour:
    hours = CafeOpeningHour(
        weekday=weekday,
        opens_at=opens_at,
        closes_at=closes_at,
    )

    cafe.opening_hours.append(hours)
    db.session.flush()

    return hours


def make_photo(
    cafe: Cafe,
    *,
    img_url="https://example.test/gallery.jpg",
) -> CafePhoto:
    photo = CafePhoto(img_url=img_url)

    cafe.photos.append(photo)
    db.session.flush()

    return photo
