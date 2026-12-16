from decimal import Decimal

import pytest

from tests.factories import (
    make_attribute,
    make_cafe,
    make_review,
)
from web import db


@pytest.mark.database
def test_homepage_loads(client):
    response = client.get("/")

    assert response.status_code == 200


@pytest.mark.database
def test_homepage_displays_saved_cafes(client, app):
    with app.app_context():
        make_cafe(name="Harbour Coffee")

        db.session.commit()

    response = client.get("/")

    assert response.status_code == 200
    assert b"Harbour Coffee" in response.data


@pytest.mark.database
def test_search_by_cafe_name(client, app):
    with app.app_context():
        make_cafe(name="The Roasted Bean")
        make_cafe(name="Quiet Corner")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"name": "Roasted"},
    )

    assert response.status_code == 200
    assert b"The Roasted Bean" in response.data
    assert b"Quiet Corner" not in response.data


@pytest.mark.database
def test_search_is_case_insensitive(client, app):
    with app.app_context():
        make_cafe(name="Coffee House")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"name": "COFFEE"},
    )

    assert response.status_code == 200
    assert b"Coffee House" in response.data


@pytest.mark.database
def test_search_escapes_like_wildcards(client, app):
    with app.app_context():
        make_cafe(name="Coffee % House")
        make_cafe(name="Coffee ordinary House")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"name": "Coffee %"},
    )

    assert response.status_code == 200
    assert b"Coffee % House" in response.data
    assert b"Coffee ordinary House" not in response.data


@pytest.mark.database
def test_search_by_location(client, app):
    with app.app_context():
        make_cafe(
            name="Cape Town Café",
            location="Cape Town",
        )
        make_cafe(
            name="Durban Café",
            location="Durban",
        )

        db.session.commit()

    response = client.get(
        "/",
        query_string={"location": "Cape Town"},
    )

    assert response.status_code == 200
    assert b"Cape Town Caf" in response.data
    assert b"Durban Caf" not in response.data


@pytest.mark.database
def test_location_search_trims_database_whitespace(client, app):
    with app.app_context():
        make_cafe(
            name="Cape Café",
            location="  Cape Town  ",
        )

        db.session.commit()

    response = client.get(
        "/",
        query_string={"location": "Cape Town"},
    )

    assert response.status_code == 200
    assert b"Cape Caf" in response.data


@pytest.mark.database
def test_search_rejects_single_character_name(client):
    response = client.get(
        "/",
        query_string={"name": "A"},
    )

    assert response.status_code == 400


@pytest.mark.database
def test_search_location_choices_are_deduplicated(client, app):
    with app.app_context():
        make_cafe(name="First", location="Cape Town")
        make_cafe(name="Second", location=" cape town ")
        make_cafe(name="Third", location="Durban")

        db.session.commit()

    response = client.get("/")

    assert response.status_code == 200
    assert response.data.count(b'data-bs-value="Cape Town"') == 1
    assert response.data.count(b'data-bs-value="Durban"') == 1


@pytest.mark.database
def test_coffee_price_filter_includes_minimum_and_maximum(
    client,
    app,
):
    with app.app_context():
        make_cafe(
            name="Below minimum",
            coffee_price=Decimal("2.99"),
        )
        make_cafe(
            name="Minimum",
            coffee_price=Decimal("3.00"),
        )
        make_cafe(
            name="Middle",
            coffee_price=Decimal("3.50"),
        )
        make_cafe(
            name="Maximum",
            coffee_price=Decimal("4.00"),
        )
        make_cafe(
            name="Above maximum",
            coffee_price=Decimal("4.01"),
        )

        db.session.commit()

    response = client.get(
        "/",
        query_string={
            "coffee_price_min": "3.00",
            "coffee_price_max": "4.00",
        },
    )

    assert response.status_code == 200

    assert b"Minimum" in response.data
    assert b"Middle" in response.data
    assert b"Maximum" in response.data

    assert b"Below minimum" not in response.data
    assert b"Above maximum" not in response.data


@pytest.mark.database
def test_coffee_price_filter_excludes_unknown_prices(
    client,
    app,
):
    with app.app_context():
        make_cafe(
            name="Known price",
            coffee_price=Decimal("3.00"),
        )
        make_cafe(
            name="Unknown price",
            coffee_price=None,
        )

        db.session.commit()

    response = client.get(
        "/",
        query_string={
            "coffee_price_min": "1.00",
            "coffee_price_max": "5.00",
        },
    )

    assert response.status_code == 200
    assert b"Known price" in response.data
    assert b"Unknown price" not in response.data


@pytest.mark.database
@pytest.mark.parametrize(
    "query",
    [
        {
            "coffee_price_min": "4.00",
            "coffee_price_max": "3.00",
        },
        {
            "coffee_price_min": "-1.00",
            "coffee_price_max": "5.00",
        },
        {
            "coffee_price_min": "0.00",
            "coffee_price_max": "11.00",
        },
        {
            "coffee_price_min": "invalid",
            "coffee_price_max": "5.00",
        },
    ],
)
def test_invalid_price_filters_return_400(client, query):
    response = client.get("/", query_string=query)

    assert response.status_code == 400


@pytest.mark.database
def test_rating_filter_uses_average_rating(client, app):
    with app.app_context():
        highly_rated = make_cafe(name="Highly Rated")
        poorly_rated = make_cafe(name="Poorly Rated")

        make_review(highly_rated, rating=5)
        make_review(highly_rated, rating=4)

        make_review(poorly_rated, rating=3)

        db.session.commit()

    response = client.get(
        "/",
        query_string={"rating": "4.5"},
    )

    assert response.status_code == 200
    assert b"Highly Rated" in response.data
    assert b"Poorly Rated" not in response.data


@pytest.mark.database
def test_amenity_filter_returns_matching_cafes(client, app):
    with app.app_context():
        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )

        matching = make_cafe(name="Wi-Fi Café")
        matching.attributes.append(wifi)

        make_cafe(name="No Wi-Fi Café")

        db.session.commit()

    response = client.get(
        "/",
        query_string=[("amenities", "wifi")],
    )

    assert response.status_code == 200
    assert b"Wi-Fi Caf" in response.data
    assert b"No Wi-Fi Caf" not in response.data


@pytest.mark.database
def test_multiple_amenities_require_all_selected_attributes(
    client,
    app,
):
    with app.app_context():
        wifi = make_attribute(
            name="Wi-Fi",
            slug="wifi",
            category="amenity",
        )
        power = make_attribute(
            name="Power outlets",
            slug="power",
            category="amenity",
        )

        matching = make_cafe(name="Both")
        matching.attributes.extend([wifi, power])

        wifi_only = make_cafe(name="Wi-Fi only")
        wifi_only.attributes.append(wifi)

        db.session.commit()

    response = client.get(
        "/",
        query_string=[
            ("amenities", "wifi"),
            ("amenities", "power"),
        ],
    )

    assert response.status_code == 200
    assert b"Both" in response.data
    assert b"Wi-Fi only" not in response.data


@pytest.mark.database
def test_seating_filter(client, app):
    with app.app_context():
        make_cafe(name="Small café", seats="0-10")
        make_cafe(name="Large café", seats="30-40")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"seats": "30-40"},
    )

    assert response.status_code == 200
    assert b"Large caf" in response.data
    assert b"Small caf" not in response.data


@pytest.mark.database
def test_recently_added_sort_is_newest_first(client, app):
    with app.app_context():
        make_cafe(name="First café")
        make_cafe(name="Second café")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"sort_by": "recently-added"},
    )

    assert response.status_code == 200
    assert response.data.index(b"Second caf") < response.data.index(
        b"First caf",
    )


@pytest.mark.database
def test_top_rated_sort_orders_by_rating(client, app):
    with app.app_context():
        low = make_cafe(name="Low rated")
        high = make_cafe(name="High rated")

        make_review(low, rating=2)
        make_review(high, rating=5)

        db.session.commit()

    response = client.get(
        "/",
        query_string={"sort_by": "top-rated"},
    )

    assert response.status_code == 200
    assert response.data.index(b"High rated") < response.data.index(
        b"Low rated",
    )


@pytest.mark.database
def test_most_reviewed_sort_orders_by_review_count(client, app):
    with app.app_context():
        few = make_cafe(name="Few reviews")
        many = make_cafe(name="Many reviews")

        make_review(few, rating=5)

        make_review(many, rating=3)
        make_review(many, rating=4)
        make_review(many, rating=5)

        db.session.commit()

    response = client.get(
        "/",
        query_string={"sort_by": "most-reviewed"},
    )

    assert response.status_code == 200
    assert response.data.index(b"Many reviews") < response.data.index(
        b"Few reviews",
    )


@pytest.mark.database
def test_nearest_sort_uses_user_coordinates(client, app):
    with app.app_context():
        make_cafe(
            name="Near café",
            latitude=Decimal("-33.9249"),
            longitude=Decimal("18.4241"),
        )

        make_cafe(
            name="Far café",
            latitude=Decimal("-34.0000"),
            longitude=Decimal("18.5000"),
        )

        db.session.commit()

    response = client.get(
        "/",
        query_string={
            "sort_by": "nearest",
            "user_latitude": "-33.9250",
            "user_longitude": "18.4240",
        },
    )

    assert response.status_code == 200
    assert response.data.index(b"Near caf") < response.data.index(
        b"Far caf",
    )


@pytest.mark.database
def test_nearest_sort_without_coordinates_falls_back_to_id(client, app):
    with app.app_context():
        make_cafe(name="First café")
        make_cafe(name="Second café")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"sort_by": "nearest"},
    )

    assert response.status_code == 200
    assert response.data.index(b"First caf") < response.data.index(
        b"Second caf",
    )


@pytest.mark.database
def test_invalid_sort_mode_uses_default(client, app):
    with app.app_context():
        make_cafe(name="Test café")

        db.session.commit()

    response = client.get(
        "/",
        query_string={"sort_by": "invalid"},
    )

    assert response.status_code == 200


@pytest.mark.database
def test_invalid_coordinates_are_ignored(client, app):
    with app.app_context():
        make_cafe(name="First café")
        make_cafe(name="Second café")

        db.session.commit()

    response = client.get(
        "/",
        query_string={
            "sort_by": "nearest",
            "user_latitude": "91",
            "user_longitude": "181",
        },
    )

    assert response.status_code == 200


@pytest.mark.database
def test_pagination_returns_four_cafes_per_page(client, app):
    with app.app_context():
        for number in range(1, 7):
            make_cafe(name=f"Cafe {number:02d}")

        db.session.commit()

    first_page = client.get(
        "/",
        query_string={
            "sort_by": "recently-added",
            "page": 1,
        },
    )

    second_page = client.get(
        "/",
        query_string={
            "sort_by": "recently-added",
            "page": 2,
        },
    )

    assert first_page.status_code == 200
    assert second_page.status_code == 200

    assert b"Cafe 06" in first_page.data
    assert b"Cafe 03" in first_page.data
    assert b"Cafe 02" not in first_page.data

    assert b"Cafe 02" in second_page.data
    assert b"Cafe 01" in second_page.data


@pytest.mark.database
def test_count_endpoint_returns_total_cafe_count(client, app):
    with app.app_context():
        make_cafe(name="First")
        make_cafe(name="Second")
        make_cafe(name="Third")

        db.session.commit()

    response = client.get("/cafes/count")

    assert response.status_code == 200
    assert response.get_json() == {"count": 3}


@pytest.mark.database
def test_count_endpoint_applies_search_filters(client, app):
    with app.app_context():
        make_cafe(
            name="Affordable",
            coffee_price=Decimal("2.00"),
        )
        make_cafe(
            name="Expensive",
            coffee_price=Decimal("7.00"),
        )
        make_cafe(
            name="Also affordable",
            coffee_price=Decimal("3.00"),
        )

        db.session.commit()

    response = client.get(
        "/cafes/count",
        query_string={
            "coffee_price_min": "0.00",
            "coffee_price_max": "3.00",
        },
    )

    assert response.status_code == 200
    assert response.get_json() == {"count": 2}


@pytest.mark.database
def test_count_endpoint_rejects_invalid_search(client):
    response = client.get(
        "/cafes/count",
        query_string={"name": "x"},
    )

    assert response.status_code == 400


@pytest.mark.database
def test_invalid_open_date_returns_400(client):
    response = client.get(
        "/",
        query_string={"open_date": "31/02/2026"},
    )

    assert response.status_code == 400
