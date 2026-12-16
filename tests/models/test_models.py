from datetime import time
from decimal import Decimal

import pytest
from sqlalchemy.exc import IntegrityError

from tests.factories import (
    make_attribute,
    make_cafe,
    make_opening_hours,
    make_photo,
    make_review,
)
from web.extensions import db
from web.models.cafe import (
    Cafe,
    CafeAttribute,
    CafeOpeningHour,
    CafePhoto,
    CafeReview,
    add_attribute,
    filter_by_attribute,
    get_attributes_from_slugs,
    get_review_stats,
    join_review_stats,
    remove_attribute,
)


def test_cafe_attribute_category_properties(app):
    with app.app_context():
        cafe = make_cafe()

        amenity = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )
        feature = make_attribute(
            name="Quiet",
            slug="quiet",
            category="feature",
        )
        payment = make_attribute(
            name="Cash",
            slug="cash",
            category="payment",
        )

        cafe.attributes.extend([
            amenity,
            feature,
            payment,
        ])

        db.session.commit()

        assert cafe.amenities == [amenity]
        assert cafe.features == [feature]
        assert cafe.payments == [payment]


def test_add_and_remove_attribute_methods_are_idempotent(app):
    with app.app_context():
        cafe = make_cafe()

        attribute = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        assert cafe.add_attribute(attribute) is True
        assert cafe.add_attribute(attribute) is False
        assert cafe.remove_attribute(attribute) is True
        assert cafe.remove_attribute(attribute) is False


def test_add_review_and_remove_review_methods(app):
    with app.app_context():
        cafe = make_cafe()

        review = CafeReview(
            name="Alex",
            body="Excellent.",
            rating=5,
        )

        assert cafe.add_review(review) is True
        assert cafe.add_review(review) is False
        assert cafe.remove_review(review) is True
        assert cafe.remove_review(review) is False


def test_add_review_rejects_review_owned_by_another_cafe(app):
    with app.app_context():
        cafe_a = make_cafe(name="Cafe A")
        cafe_b = make_cafe(name="Cafe B")

        review = make_review(cafe_a)

        db.session.commit()

        with pytest.raises(
                ValueError,
                match="another cafe",
        ):
            cafe_b.add_review(review)


def test_add_review_returns_false_for_same_persisted_cafe_id(app):
    with app.app_context():
        cafe = make_cafe()

        db.session.flush()

        review = CafeReview(
            cafe_id=cafe.id,
            name="Alex",
            body="Good.",
            rating=4,
        )

        assert cafe.add_review(review) is False


def test_global_attribute_helpers(app):
    with app.app_context():
        cafe = make_cafe()

        make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        db.session.commit()

        assert add_attribute(cafe.id, "wifi") is True
        assert add_attribute(cafe.id, "wifi") is False
        assert remove_attribute(cafe.id, "wifi") is True
        assert remove_attribute(cafe.id, "wifi") is False

        with pytest.raises(
                LookupError,
                match="Cafe not found",
        ):
            add_attribute(9999, "wifi")

        with pytest.raises(
                LookupError,
                match="Attribute not found",
        ):
            add_attribute(cafe.id, "missing")

        with pytest.raises(
                LookupError,
                match="Attribute not found",
        ):
            remove_attribute(cafe.id, "missing")


def test_get_attributes_from_slugs_preserves_requested_order_and_deduplicates(
    app,
):
    with app.app_context():
        first = make_attribute(
            name="Power",
            slug="power",
            category="amenity",
        )
        second = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        make_attribute(
            name="Cash",
            slug="cash",
            category="payment",
        )

        db.session.commit()

        found = get_attributes_from_slugs(
            "amenity",
            ["wifi", "power", "wifi", "missing"],
        )

        assert [item.id for item in found] == [
            second.id,
            first.id,
        ]

        assert get_attributes_from_slugs("amenity", []) == []


def test_filter_by_attribute_requires_every_selected_slug(app):
    with app.app_context():
        cafe_both = make_cafe(name="Both")
        cafe_wifi = make_cafe(name="Wi-Fi only")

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

        cafe_both.attributes.extend([wifi, power])
        cafe_wifi.attributes.append(wifi)

        db.session.commit()

        stmt = filter_by_attribute(
            db.select(Cafe),
            ["wifi", "power"],
            "amenity",
        )

        results = db.session.scalars(stmt).all()

        assert {item.id for item in results} == {
            cafe_both.id,
        }


def test_get_review_stats_and_join_review_stats(app):
    with app.app_context():
        cafe_a = make_cafe(name="Reviewed")
        cafe_b = make_cafe(name="Unreviewed")

        make_review(cafe_a, rating=5)
        make_review(cafe_a, rating=3)

        db.session.commit()

        stats = get_review_stats([
            cafe_a.id,
            cafe_b.id,
        ])

        assert stats[cafe_a.id][0] == pytest.approx(4.0)
        assert stats[cafe_a.id][1] == 2
        assert cafe_b.id not in stats
        assert get_review_stats([]) == {}

        stmt, average, count = join_review_stats(
            db.select(Cafe),
        )

        rows = db.session.execute(
            stmt.add_columns(average, count),
        ).all()

        values = {
            row[0].id: (row[1], row[2])
            for row in rows
        }

        assert values[cafe_a.id][0] == pytest.approx(4.0)
        assert values[cafe_a.id][1] == 2
        assert values[cafe_b.id] == (0, 0)


def test_cafe_properties_total_count_average_rating_and_serialization(
    app,
):
    with app.app_context():
        cafe = make_cafe(
            timezone="Invalid/Timezone",
        )

        make_review(cafe, rating=4)
        make_review(cafe, rating=2)

        make_opening_hours(
            cafe,
            weekday=0,
            opens_at=time(9),
            closes_at=time(17),
        )

        make_photo(cafe)

        db.session.commit()

        assert Cafe.get_total_count() == 1
        assert cafe.average_rating == pytest.approx(3.0)
        assert cafe.operating_status == "unknown"

        data = cafe.to_dict()

        assert data["name"] == "Test Café"
        assert len(data["reviews"]) == 2
        assert len(data["opening_hours"]) == 1
        assert data["opening_hours"][0]["opens_at"].startswith("09:00")

        # Cafe.to_dict intentionally serialises reviews and opening hours,
        # but leaves photos as a normal relationship (not a JSON key).
        assert len(cafe.photos) == 1


def test_opening_hour_closed_overnight_and_serialization(app):
    with app.app_context():
        cafe = make_cafe()

        closed = make_opening_hours(
            cafe,
            weekday=0,
        )

        overnight = make_opening_hours(
            cafe,
            weekday=1,
            opens_at=time(18),
            closes_at=time(2),
        )

        db.session.commit()

        assert closed.is_closed is True
        assert closed.is_overnight is False
        assert overnight.is_closed is False
        assert overnight.is_overnight is True
        assert overnight.to_dict()["is_overnight"] is True


def test_photo_and_review_to_dict(app):
    with app.app_context():
        cafe = make_cafe()

        photo = make_photo(
            cafe,
            img_url="https://example.test/photo.jpg",
        )

        review = make_review(
            cafe,
            name="Sam",
            body="Nice.",
            rating=4,
        )

        db.session.commit()

        assert photo.to_dict()["img_url"] == (
            "https://example.test/photo.jpg"
        )
        assert review.to_dict()["name"] == "Sam"
        assert review.to_dict()["rating"] == 4


@pytest.mark.parametrize(
    "values",
    [
        {
            "latitude": Decimal("91"),
            "longitude": Decimal("10"),
        },
        {
            "latitude": Decimal("10"),
            "longitude": Decimal("181"),
        },
        {
            "latitude": Decimal("10"),
            "longitude": None,
        },
        {
            "latitude": None,
            "longitude": Decimal("10"),
        },
        {
            "coffee_price": Decimal("-0.01"),
        },
    ],
)
def test_cafe_check_constraints_reject_invalid_values(app, values):
    with app.app_context():
        cafe_values = {
            "name": "Invalid Café",
            "img_url": "https://example.test/cafe.jpg",
            "location": "Soho",
            "seats": "10-20",
        }

        cafe_values.update(values)

        db.session.add(Cafe(**cafe_values))

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


@pytest.mark.parametrize(
    "rating",
    [0, 6],
)
def test_review_check_constraint_rejects_invalid_rating(app, rating):
    with app.app_context():
        cafe = make_cafe()

        db.session.flush()

        db.session.add(
            CafeReview(
                cafe_id=cafe.id,
                name="A",
                body="B",
                rating=rating,
            ),
        )

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


def test_attribute_category_check_constraint(app):
    with app.app_context():
        db.session.add(
            CafeAttribute(
                name="Invalid",
                slug="invalid",
                category="other",
            ),
        )

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


def test_opening_hour_check_constraints_and_unique_weekday(app):
    with app.app_context():
        cafe = make_cafe()

        db.session.commit()

        cafe_id = cafe.id

        invalid_hours = [
            CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=7,
            ),
            CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=0,
                opens_at=time(9),
                closes_at=time(9),
            ),
            CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=1,
                opens_at=time(9),
                closes_at=None,
            ),
        ]

        for invalid_hour in invalid_hours:
            db.session.add(invalid_hour)

            with pytest.raises(IntegrityError):
                db.session.flush()

            db.session.rollback()

        cafe = db.session.get(Cafe, cafe_id)

        db.session.add(
            CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=2,
            ),
        )

        db.session.commit()

        db.session.add(
            CafeOpeningHour(
                cafe_id=cafe_id,
                weekday=2,
            ),
        )

        with pytest.raises(IntegrityError):
            db.session.flush()

        db.session.rollback()


def test_deleting_cafe_cascades_its_dependent_records_but_not_attributes(
    app,
):
    with app.app_context():
        cafe = make_cafe()

        attribute = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        cafe.add_attribute(attribute)

        review = make_review(cafe)

        hours = make_opening_hours(
            cafe,
            weekday=0,
            opens_at=time(9),
            closes_at=time(17),
        )

        photo = make_photo(cafe)

        db.session.commit()

        cafe_id = cafe.id
        review_id = review.id
        hours_id = hours.id
        photo_id = photo.id
        attribute_id = attribute.id

        db.session.delete(cafe)
        db.session.commit()

        assert db.session.get(Cafe, cafe_id) is None
        assert db.session.get(CafeReview, review_id) is None
        assert db.session.get(CafeOpeningHour, hours_id) is None
        assert db.session.get(CafePhoto, photo_id) is None
        assert db.session.get(CafeAttribute, attribute_id) is not None