from datetime import time
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from web.extensions import db
from web.models.cafe import (
    Cafe,
    CafeOpeningHour,
    CafeReview,
    add_attribute,
    remove_attribute,
    get_attributes_from_slugs,
    get_review_stats,
    join_review_stats,
    filter_by_attribute,
)
from tests.factories import (
    make_cafe,
    make_attribute,
    make_review, make_opening_hours,
)


@pytest.mark.database
def test_cafe_creation_and_persistence(app):
    with app.app_context():
        cafe = make_cafe(name="Persisted Café")
        cafe_id = cafe.id

        db.session.commit()

        saved = db.session.get(Cafe, cafe_id)

        assert saved is not None
        assert saved.name == "Persisted Café"


@pytest.mark.database
def test_cafe_attribute_relationship(app):
    with app.app_context():
        cafe = make_cafe()

        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        cafe.attributes.append(wifi)
        db.session.flush()

        assert wifi in cafe.attributes
        assert cafe in wifi.cafes


@pytest.mark.database
def test_cafe_attribute_categories(app):
    with app.app_context():
        cafe = make_cafe()

        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        quiet = make_attribute(
            name="Quiet",
            slug="quiet",
            category="feature",
        )

        cards = make_attribute(
            name="Card payments",
            slug="cards",
            category="payment",
        )

        cafe.attributes.extend([wifi, quiet, cards])

        assert cafe.amenities == [wifi]
        assert cafe.features == [quiet]
        assert cafe.payments == [cards]


@pytest.mark.database
def test_add_attribute_adds_attribute(app):
    with app.app_context():
        cafe = make_cafe()

        make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        result = add_attribute(cafe.id, "wifi")

        assert result is True
        assert len(cafe.attributes) == 1


@pytest.mark.database
def test_add_attribute_does_not_duplicate_attribute(app):
    with app.app_context():
        cafe = make_cafe()

        make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        assert add_attribute(cafe.id, "wifi") is True
        assert add_attribute(cafe.id, "wifi") is False


@pytest.mark.database
def test_remove_attribute_removes_attribute(app):
    with app.app_context():
        cafe = make_cafe()

        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        cafe.attributes.append(wifi)

        assert remove_attribute(cafe.id, "wifi") is True
        assert remove_attribute(cafe.id, "wifi") is False


@pytest.mark.database
def test_attribute_helpers_handle_missing_cafe(app):
    with app.app_context():
        with pytest.raises(LookupError):
            add_attribute(99999, "wifi")

        with pytest.raises(LookupError):
            remove_attribute(99999, "wifi")


@pytest.mark.database
def test_get_attributes_from_slugs(app):
    with app.app_context():
        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        make_attribute(
            name="Quiet",
            slug="quiet",
            category="feature",
        )

        result = get_attributes_from_slugs(
            "amenity",
            ["wifi", "unknown"],
        )

        assert result == [wifi]


@pytest.mark.database
def test_get_attributes_from_empty_slugs(app):
    with app.app_context():
        assert get_attributes_from_slugs("amenity", []) == []


@pytest.mark.database
def test_review_relationship(app):
    with app.app_context():
        cafe = make_cafe()

        review = make_review(
            cafe,
            rating=5,
        )

        assert review in cafe.reviews
        assert review.cafe_id == cafe.id


@pytest.mark.database
def test_review_statistics(app):
    with app.app_context():
        first = make_cafe(name="First Café")
        second = make_cafe(name="Second Café")

        make_review(first, rating=5)
        make_review(first, rating=3)
        make_review(second, rating=4)

        stats = get_review_stats([first.id, second.id])

        assert stats[first.id] == (4.0, 2)
        assert stats[second.id] == (4.0, 1)


@pytest.mark.database
def test_review_statistics_with_no_cafes(app):
    with app.app_context():
        assert get_review_stats([]) == {}


@pytest.mark.database
def test_join_review_stats_returns_review_data(app):
    with app.app_context():
        cafe = make_cafe()
        make_review(cafe, rating=5)

        statement, average, count = join_review_stats(
            db.select(Cafe),
        )

        result = db.session.execute(
            statement
            .add_columns(average, count)
            .where(Cafe.id == cafe.id),
        ).first()

        assert result is not None
        assert result[0].id == cafe.id
        assert result[1] == pytest.approx(5.0)
        assert result[2] == 1


@pytest.mark.database
def test_filter_by_attribute_requires_all_selected_attributes(app):
    with app.app_context():
        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        power = make_attribute(
            name="Power",
            slug="power",
            category="amenity",
        )

        matching = make_cafe(name="Both")
        matching.attributes.extend([wifi, power])

        wifi_only = make_cafe(name="Wi-Fi only")
        wifi_only.attributes.append(wifi)

        statement = filter_by_attribute(
            db.select(Cafe),
            ["wifi", "power"],
            "amenity",
        )

        results = db.session.scalars(statement).all()

        assert results == [matching]


@pytest.mark.database
def test_opening_hour_relationship(app):
    with app.app_context():
        cafe = make_cafe()

        entry = make_opening_hours(
            cafe,
            weekday=0,
            opens_at=time(9),
            closes_at=time(17),
        )

        assert entry in cafe.opening_hours
        assert entry.cafe_id == cafe.id


@pytest.mark.database
def test_opening_hour_closed_property(app):
    with app.app_context():
        closed = CafeOpeningHour(
            weekday=0,
            opens_at=None,
            closes_at=None,
        )

        assert closed.is_closed is True
        assert closed.is_overnight is False


@pytest.mark.database
def test_opening_hour_overnight_property(app):
    with app.app_context():
        overnight = CafeOpeningHour(
            weekday=0,
            opens_at=time(22),
            closes_at=time(2),
        )

        assert overnight.is_closed is False
        assert overnight.is_overnight is True


@pytest.mark.database
@pytest.mark.parametrize(
    "kwargs",
    [
        {"latitude": Decimal("91"), "longitude": Decimal("0")},
        {"latitude": Decimal("0"), "longitude": Decimal("181")},
        {"latitude": Decimal("1"), "longitude": None},
        {"latitude": None, "longitude": Decimal("1")},
        {"coffee_price": Decimal("-0.01")},
    ],
)
def test_cafe_database_constraints(kwargs, app):
    with app.app_context():
        cafe = Cafe(
            name="Invalid Café",
            img_url="https://example.com/image.jpg",
            location="Cape Town",
            seats="10-20",
            **kwargs,
        )

        db.session.add(cafe)

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


@pytest.mark.database
def test_review_rating_constraint(app):
    with app.app_context():
        cafe = make_cafe()

        review = CafeReview(
            cafe_id=cafe.id,
            name="Reviewer",
            body="Invalid rating",
            rating=0,
        )

        db.session.add(review)

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


@pytest.mark.database
def test_opening_hour_weekday_constraint(app):
    with app.app_context():
        cafe = make_cafe()

        entry = CafeOpeningHour(
            cafe_id=cafe.id,
            weekday=7,
        )

        db.session.add(entry)

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()
