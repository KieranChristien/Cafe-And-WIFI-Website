from werkzeug.datastructures import MultiDict

from tests.factories import make_attribute, make_cafe
from web.extensions import db
from web.forms.cafe import (
    CafeAddForm,
    CafeFilterForm,
    CafeSearchForm,
)
from web.forms.review import CafeReviewForm


def test_search_form_builds_sorted_deduplicated_location_choices(app):
    with app.app_context():
        make_cafe(name="A", location="  Shoreditch ")
        make_cafe(name="B", location="shoreditch")
        make_cafe(name="C", location="Camden")

        db.session.commit()

        form = CafeSearchForm(
            formdata=MultiDict(),
        )

        labels = [
            label
            for value, label in form.location.choices
        ]

        assert labels[0] == "Any area"
        assert labels[1:] == ["Camden", "Shoreditch"]


def test_filter_form_populates_attribute_choices(app):
    with app.app_context():
        make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )
        make_attribute(
            name="Quiet",
            slug="quiet",
            category="feature",
        )
        make_attribute(
            name="Cards",
            slug="cards",
            category="payment",
        )

        db.session.commit()

        form = CafeFilterForm(
            formdata=MultiDict(),
        )

        assert form.amenities.choices == [
            ("wifi", "Wi-Fi"),
        ]
        assert form.features.choices == [
            ("quiet", "Quiet"),
        ]
        assert form.payments.choices == [
            ("cards", "Cards"),
        ]


def test_filter_form_accepts_valid_ranges_and_attribute_slugs(app):
    with app.app_context():
        make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        db.session.commit()

        form = CafeFilterForm(
            formdata=MultiDict([
                ("rating", "4.5"),
                ("coffee_price_min", "2.50"),
                ("coffee_price_max", "6.00"),
                ("seats", "10-20"),
                ("amenities", "wifi"),
            ]),
        )

        assert form.validate(), form.errors
        assert form.rating.data == 4.5
        assert form.amenities.data == ["wifi"]


def test_filter_form_rejects_inverted_price_range(app):
    with app.app_context():
        form = CafeFilterForm(
            formdata=MultiDict({
                "coffee_price_min": "8.00",
                "coffee_price_max": "2.00",
            }),
        )

        assert form.validate() is False
        assert any(
            "greater than or equal" in error
                for error in form.coffee_price_max.errors
        )


def test_filter_form_rejects_invalid_values(app):
    with app.app_context():
        form = CafeFilterForm(
            formdata=MultiDict({
                "rating": "6",
                "coffee_price_min": "-1",
                "seats": "999",
                "open_date": "2024-01-01",
            }),
        )

        assert form.validate() is False
        assert form.rating.errors
        assert form.coffee_price_min.errors
        assert form.seats.errors
        assert form.open_date.errors


def test_filter_form_default_values_are_declared_defaults(app):
    with app.app_context():
        form = CafeFilterForm(
            formdata=MultiDict(),
        )

        assert form.default_values == {
            "sort_by": "",
            "rating": "0",
            "coffee_price_min": "0.00",
            "coffee_price_max": "10.00",
        }


def _valid_add_form_data(**overrides):
    values = {
        "name": "Test Café",
        "overview": "A quiet place to work.",
        "description": "Coffee and Wi-Fi.",
        "seats": "10-20",
        "coffee_price": "3.50",
        "timezone": "Africa/Johannesburg",
        "image_url": "https://example.test/cafe.jpg",
    }

    for weekday in range(7):
        values[
            f"opening_hours-{weekday}-is_closed"
        ] = "y"

    values.update(overrides)

    return MultiDict(values)


def test_add_form_accepts_seven_closed_days(app):
    with app.app_context():
        form = CafeAddForm(
            formdata=_valid_add_form_data(),
        )

        assert form.validate(), form.errors
        assert len(form.opening_hours.entries) == 7


def test_add_form_requires_manual_closure_reason(app):
    with app.app_context():
        form = CafeAddForm(
            formdata=_valid_add_form_data(
                is_manually_closed="y",
            ),
        )

        assert form.validate() is False
        assert form.manual_closed_message.errors


def test_add_form_accepts_manual_closure_reason_without_daily_times(app):
    with app.app_context():
        form = CafeAddForm(
            formdata=_valid_add_form_data(
                is_manually_closed="y",
                manual_closed_message="maintenance",
            ),
        )

        assert form.validate(), form.errors


def test_review_form_requires_name_body_and_valid_rating(app):
    with app.app_context():
        form = CafeReviewForm(
            formdata=MultiDict({
                "name": "  Alex  ",
                "body": "  Great coffee.  ",
                "rating": "5",
            }),
        )

        assert form.validate(), form.errors
        assert form.name.data == "Alex"
        assert form.body.data == "Great coffee."

        invalid = CafeReviewForm(
            formdata=MultiDict({
                "name": "Alex",
                "body": "Review",
                "rating": "6",
            }),
        )

        assert invalid.validate() is False
        assert invalid.rating.errors


def test_address_form_trims_and_validates_submitted_address(app):
    from web.forms.address import CafeAddressForm

    with app.app_context():
        valid = CafeAddressForm(
            formdata=MultiDict({
                "address": "  12 Main Road, Cape Town  ",
            }),
        )

        assert valid.validate(), valid.errors
        assert valid.address.data == "12 Main Road, Cape Town"

        invalid = CafeAddressForm(
            formdata=MultiDict({
                "address": "x",
            }),
        )

        assert invalid.validate() is False
        assert invalid.address.errors


def test_cafe_form_requires_open_and_close_times_for_non_closed_days(app):
    with app.app_context():
        data = _valid_add_form_data()

        # Make day 0 an ordinary (not closed) day.
        data.pop("opening_hours-0-is_closed", None)

        # Explicitly leave both times empty.
        data["opening_hours-0-opens_at"] = ""
        data["opening_hours-0-closes_at"] = ""

        # Ensure the café is not marked as manually closed.
        data["is_manually_closed"] = ""

        form = CafeAddForm(formdata=data)

        assert form.validate() is False

        day = form.opening_hours[0].form

        assert day.opens_at.errors
        assert day.closes_at.errors


def test_cafe_form_rejects_identical_opening_and_closing_times(app):
    with app.app_context():
        data = _valid_add_form_data()
        data.pop("opening_hours-0-is_closed")

        data.update({
            "opening_hours-0-opens_at": "09:00",
            "opening_hours-0-closes_at": "09:00",
        })

        form = CafeAddForm(formdata=data)

        assert form.validate() is False
        assert form.opening_hours.entries[0].form.closes_at.errors


def test_cafe_form_accepts_and_normalises_international_phone_number(app):
    with app.app_context():
        form = CafeAddForm(
            formdata=_valid_add_form_data(
                phone_number="  +44 20 7946 0018  ",
            ),
        )

        assert form.validate(), form.errors
        assert form.phone_number.data == "+442079460018"


def test_cafe_form_rejects_invalid_international_phone_number(app):
    with app.app_context():
        form = CafeAddForm(
            formdata=_valid_add_form_data(
                phone_number="+123",
            ),
        )

        assert form.validate() is False
        assert form.phone_number.errors
