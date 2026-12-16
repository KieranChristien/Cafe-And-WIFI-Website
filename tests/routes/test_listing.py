from datetime import datetime, time, timezone
from decimal import Decimal


def card_position(response, cafe_id):
    marker = f'data-cafe-id="{cafe_id}"'.encode()
    return response.data.index(marker)


def test_homepage_renders_and_lists_committed_cafes(
    client,
    cafe_factory,
):
    cafe_id = cafe_factory(name="The Roasted Bean")

    response = client.get("/")

    assert response.status_code == 200
    assert b"Find the good places" in response.data
    assert f'data-cafe-id="{cafe_id}"'.encode() in response.data
    assert b"The Roasted Bean" in response.data


def test_search_by_cafe_name_is_case_insensitive(
    client,
    cafe_factory,
):
    matching_id = cafe_factory(name="The Roasted Bean")
    excluded_id = cafe_factory(name="Harbour Coffee")

    response = client.get(
        "/",
        query_string={"name": "roasted"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{matching_id}"'.encode() in response.data
    assert f'data-cafe-id="{excluded_id}"'.encode() not in response.data


def test_search_escapes_like_wildcards(client, cafe_factory):
    literal_id = cafe_factory(name="A% Coffee")
    wildcard_lookalike_id = cafe_factory(name="ABC Coffee")

    response = client.get(
        "/",
        query_string={"name": "A%"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{literal_id}"'.encode() in response.data
    assert (
            f'data-cafe-id="{wildcard_lookalike_id}"'.encode()
            not in response.data
    )


def test_search_by_location_uses_a_valid_location_choice(
    client,
    cafe_factory,
):
    matching_id = cafe_factory(
        name="Camden Café",
        location="Camden",
    )
    excluded_id = cafe_factory(
        name="Soho Café",
        location="Soho",
    )

    response = client.get(
        "/",
        query_string={"location": "Camden"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{matching_id}"'.encode() in response.data
    assert f'data-cafe-id="{excluded_id}"'.encode() not in response.data


def test_invalid_location_choice_returns_400(
    client,
    cafe_factory,
):
    cafe_factory(location="Camden")

    response = client.get(
        "/",
        query_string={"location": "Not a location"},
    )

    assert response.status_code == 400


def test_invalid_short_search_returns_400(client):
    response = client.get(
        "/",
        query_string={"name": "x"},
    )

    assert response.status_code == 400


def test_amenity_filter_returns_matching_cafes(
    client,
    cafe_factory,
    attribute_factory,
    attach_attributes,
):
    wifi_id = attribute_factory(
        name="Wi-Fi",
        slug="wifi",
        category="amenity",
    )

    matching_id = cafe_factory(name="Wi-Fi Café")
    excluded_id = cafe_factory(name="No Wi-Fi Café")

    attach_attributes(matching_id, [wifi_id])

    response = client.get(
        "/",
        query_string=[("amenities", "wifi")],
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{matching_id}"'.encode() in response.data
    assert f'data-cafe-id="{excluded_id}"'.encode() not in response.data


def test_multiple_amenities_require_all_selected_attributes(
    client,
    cafe_factory,
    attribute_factory,
    attach_attributes,
):
    wifi_id = attribute_factory(
        name="Wi-Fi",
        slug="wifi",
        category="amenity",
    )
    power_id = attribute_factory(
        name="Power outlets",
        slug="power",
        category="amenity",
    )

    both_id = cafe_factory(name="Both amenities")
    wifi_only_id = cafe_factory(name="Wi-Fi only")

    attach_attributes(both_id, [wifi_id, power_id])
    attach_attributes(wifi_only_id, [wifi_id])

    response = client.get(
        "/",
        query_string=[
            ("amenities", "wifi"),
            ("amenities", "power"),
        ],
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{both_id}"'.encode() in response.data
    assert f'data-cafe-id="{wifi_only_id}"'.encode() not in response.data


def test_feature_and_payment_filters_use_their_own_categories(
    client,
    cafe_factory,
    attribute_factory,
    attach_attributes,
):
    quiet_id = attribute_factory(
        name="Quiet",
        slug="quiet",
        category="feature",
    )
    card_id = attribute_factory(
        name="Card payments",
        slug="cards",
        category="payment",
    )

    matching_id = cafe_factory(name="Quiet card café")
    excluded_id = cafe_factory(name="Quiet cash café")

    attach_attributes(matching_id, [quiet_id, card_id])
    attach_attributes(excluded_id, [quiet_id])

    response = client.get(
        "/",
        query_string=[
            ("features", "quiet"),
            ("payments", "cards"),
        ],
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{matching_id}"'.encode() in response.data
    assert f'data-cafe-id="{excluded_id}"'.encode() not in response.data


def test_unknown_attribute_slug_returns_400(client):
    response = client.get(
        "/",
        query_string={"amenities": "not-real"},
    )

    assert response.status_code == 400


def test_coffee_price_range_filters_inclusive_bounds(
    client,
    cafe_factory,
):
    cheap_id = cafe_factory(
        name="Cheap",
        coffee_price=Decimal("2.00"),
    )
    in_range_id = cafe_factory(
        name="In range",
        coffee_price=Decimal("3.50"),
    )
    expensive_id = cafe_factory(
        name="Expensive",
        coffee_price=Decimal("7.00"),
    )

    response = client.get(
        "/",
        query_string={
            "coffee_price_min": "2.00",
            "coffee_price_max": "3.50",
        },
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{cheap_id}"'.encode() in response.data
    assert f'data-cafe-id="{in_range_id}"'.encode() in response.data
    assert f'data-cafe-id="{expensive_id}"'.encode() not in response.data


def test_seating_filter(client, cafe_factory):
    matching_id = cafe_factory(
        name="Small café",
        seats="0-10",
    )
    excluded_id = cafe_factory(
        name="Large café",
        seats="40-50",
    )

    response = client.get(
        "/",
        query_string={"seats": "0-10"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{matching_id}"'.encode() in response.data
    assert f'data-cafe-id="{excluded_id}"'.encode() not in response.data


def test_rating_filter_excludes_cafes_below_minimum(
    client,
    cafe_factory,
    review_factory,
):
    high_id = cafe_factory(name="Highly rated")
    low_id = cafe_factory(name="Low rated")

    review_factory(high_id, rating=5)
    review_factory(high_id, rating=4)
    review_factory(low_id, rating=3)

    response = client.get(
        "/",
        query_string={"rating": "4"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{high_id}"'.encode() in response.data
    assert f'data-cafe-id="{low_id}"'.encode() not in response.data


def test_invalid_filter_ranges_return_400(client):
    response = client.get(
        "/",
        query_string={
            "coffee_price_min": "8.00",
            "coffee_price_max": "2.00",
        },
    )

    assert response.status_code == 400


def test_invalid_open_date_returns_400(client):
    response = client.get(
        "/",
        query_string={"open_date": "2024-01-01"},
    )

    assert response.status_code == 400


def test_open_date_filter_returns_cafes_with_hours_on_selected_weekday(
    client,
    cafe_factory,
    opening_hours_factory,
):
    monday_id = cafe_factory(name="Monday café")
    tuesday_id = cafe_factory(name="Tuesday café")
    manually_closed_id = cafe_factory(
        name="Manually closed",
        is_manually_closed=True,
    )

    opening_hours_factory(
        monday_id,
        weekday=0,
        opens_at=time(9),
        closes_at=time(17),
    )
    opening_hours_factory(
        tuesday_id,
        weekday=1,
        opens_at=time(9),
        closes_at=time(17),
    )
    opening_hours_factory(
        manually_closed_id,
        weekday=0,
        opens_at=time(9),
        closes_at=time(17),
    )

    response = client.get(
        "/",
        query_string={"open_date": "01/01/2024"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{monday_id}"'.encode() in response.data
    assert f'data-cafe-id="{tuesday_id}"'.encode() not in response.data
    assert (
            f'data-cafe-id="{manually_closed_id}"'.encode()
            not in response.data
    )


def test_open_now_filter_uses_cafe_local_time(
    client,
    cafe_factory,
    opening_hours_factory,
    monkeypatch,
):
    # 10:00 UTC on Monday 1 January 2024; London is also on UTC then.
    fixed_now = datetime(
        2024,
        1,
        1,
        10,
        0,
        tzinfo=timezone.utc,
    )

    monkeypatch.setattr(
        "web.models.cafe.get_current_time",
        lambda: fixed_now,
    )

    open_id = cafe_factory(
        name="Open now",
        timezone="Europe/London",
    )
    closed_id = cafe_factory(
        name="Not open",
        timezone="Europe/London",
    )
    manually_closed_id = cafe_factory(
        name="Manually closed",
        timezone="Europe/London",
        is_manually_closed=True,
    )

    opening_hours_factory(
        open_id,
        weekday=0,
        opens_at=time(9),
        closes_at=time(17),
    )
    opening_hours_factory(
        closed_id,
        weekday=0,
        opens_at=time(11),
        closes_at=time(17),
    )
    opening_hours_factory(
        manually_closed_id,
        weekday=0,
        opens_at=time(9),
        closes_at=time(17),
    )

    response = client.get(
        "/",
        query_string={"open_now": "1"},
    )

    assert response.status_code == 200
    assert f'data-cafe-id="{open_id}"'.encode() in response.data
    assert f'data-cafe-id="{closed_id}"'.encode() not in response.data
    assert (
            f'data-cafe-id="{manually_closed_id}"'.encode()
            not in response.data
    )


def test_top_rated_sort_orders_by_average_rating(
    client,
    cafe_factory,
    review_factory,
):
    low_id = cafe_factory(name="Low rating")
    high_id = cafe_factory(name="High rating")

    review_factory(low_id, rating=2)
    review_factory(high_id, rating=5)

    response = client.get(
        "/",
        query_string={"sort_by": "top-rated"},
    )

    assert response.status_code == 200
    assert card_position(response, high_id) < card_position(
        response,
        low_id,
    )


def test_most_reviewed_sort_uses_review_count_before_rating(
    client,
    cafe_factory,
    review_factory,
):
    few_reviews_id = cafe_factory(name="Few reviews")
    many_reviews_id = cafe_factory(name="Many reviews")

    review_factory(few_reviews_id, rating=5)
    review_factory(many_reviews_id, rating=2)
    review_factory(many_reviews_id, rating=2)
    review_factory(many_reviews_id, rating=2)

    response = client.get(
        "/",
        query_string={"sort_by": "most-reviewed"},
    )

    assert response.status_code == 200
    assert card_position(response, many_reviews_id) < card_position(
        response,
        few_reviews_id,
    )


def test_nearest_sort_uses_user_coordinates(client, cafe_factory):
    near_id = cafe_factory(
        name="Near café",
        latitude=Decimal("-33.9249"),
        longitude=Decimal("18.4241"),
    )
    far_id = cafe_factory(
        name="Far café",
        latitude=Decimal("-34.0000"),
        longitude=Decimal("18.5000"),
    )

    response = client.get(
        "/",
        query_string={
            "sort_by": "nearest",
            "user_latitude": "-33.9250",
            "user_longitude": "18.4240",
        },
    )

    assert response.status_code == 200
    assert card_position(response, near_id) < card_position(
        response,
        far_id,
    )


def test_nearest_sort_without_coordinates_falls_back_to_id(
    client,
    cafe_factory,
):
    first_id = cafe_factory(name="First café")
    second_id = cafe_factory(name="Second café")

    response = client.get(
        "/",
        query_string={"sort_by": "nearest"},
    )

    assert response.status_code == 200
    assert card_position(response, first_id) < card_position(
        response,
        second_id,
    )


def test_recently_added_sort_uses_descending_id(client, cafe_factory):
    older_id = cafe_factory(name="Older café")
    newer_id = cafe_factory(name="Newer café")

    response = client.get(
        "/",
        query_string={"sort_by": "recently-added"},
    )

    assert response.status_code == 200
    assert card_position(response, newer_id) < card_position(
        response,
        older_id,
    )


def test_invalid_sort_mode_falls_back_without_error(
    client,
    cafe_factory,
):
    cafe_factory(name="A café")

    response = client.get(
        "/",
        query_string={"sort_by": "invalid-sort"},
    )

    assert response.status_code == 200


def test_invalid_coordinates_are_ignored(client, cafe_factory):
    first_id = cafe_factory(name="First café")
    second_id = cafe_factory(name="Second café")

    response = client.get(
        "/",
        query_string={
            "sort_by": "nearest",
            "user_latitude": "999",
            "user_longitude": "NaN",
        },
    )

    assert response.status_code == 200
    assert card_position(response, first_id) < card_position(
        response,
        second_id,
    )


def test_pagination_returns_four_cafes_per_page(client, cafe_factory):
    ids = [
        cafe_factory(name=f"Cafe {number:02d}")
        for number in range(1, 7)
    ]

    page_one = client.get("/")
    page_two = client.get(
        "/",
        query_string={"page": "2"},
    )

    assert page_one.status_code == page_two.status_code == 200

    for cafe_id in ids[:4]:
        assert f'data-cafe-id="{cafe_id}"'.encode() in page_one.data

    for cafe_id in ids[4:]:
        assert f'data-cafe-id="{cafe_id}"'.encode() not in page_one.data
        assert f'data-cafe-id="{cafe_id}"'.encode() in page_two.data


def test_count_endpoint_returns_total_and_filtered_counts(
    client,
    cafe_factory,
):
    cafe_factory(
        name="Affordable One",
        coffee_price=Decimal("2.00"),
    )
    cafe_factory(
        name="Expensive",
        coffee_price=Decimal("7.00"),
    )
    cafe_factory(
        name="Affordable Two",
        coffee_price=Decimal("3.00"),
    )

    total = client.get("/cafes/count")
    filtered = client.get(
        "/cafes/count",
        query_string={
            "coffee_price_min": "0.00",
            "coffee_price_max": "3.00",
        },
    )

    assert total.status_code == filtered.status_code == 200
    assert total.get_json() == {"count": 3}
    assert filtered.get_json() == {"count": 2}


def test_count_endpoint_applies_name_search(client, cafe_factory):
    cafe_factory(name="Roasted Bean")
    cafe_factory(name="Other Place")

    response = client.get(
        "/cafes/count",
        query_string={"name": "Roasted"},
    )

    assert response.status_code == 200
    assert response.get_json() == {"count": 1}


def test_count_endpoint_rejects_invalid_search(client):
    response = client.get(
        "/cafes/count",
        query_string={"name": "x"},
    )

    assert response.status_code == 400
