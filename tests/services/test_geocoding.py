from decimal import Decimal

import pytest
import requests

from web.services import geocoding
from web.services.geocoding import (
    AddressNotFound,
    GeocodingUnavailable,
)


def test_address_and_postcode_normalisation():
    assert (
            geocoding.normalise_address("  12, MAIN Rd.  ")
            == "12 main rd"
    )
    assert (
            geocoding.normalise_postal_code("SW1A 1AA")
            == "sw1a1aa"
    )
    assert (
            geocoding.normalise_street_name("Goswell Rd.")
            == "goswell road"
    )


def test_split_address_extracts_building_number_and_street():
    assert geocoding.split_address(
        "160-164 Goswell Rd., London",
    ) == (
               "160-164",
               "Goswell Rd.",
           )

    assert geocoding.split_address(
        "12A Main Road",
    ) == ("12A", "Main Road")

    assert geocoding.split_address(
        "Montague Close",
    ) == (None, "Montague Close")


@pytest.mark.parametrize(
    "value",
    ["", "   ", None],
)
def test_split_address_rejects_empty_input(value):
    with pytest.raises(AddressNotFound):
        geocoding.split_address(value)


def test_house_number_matching_supports_exact_and_requested_ranges():
    assert geocoding.house_number_matches("12A", "12A") is True
    assert geocoding.house_number_matches("160-164", "162") is True
    assert geocoding.house_number_matches("160-164", "160-162") is True
    assert geocoding.house_number_matches("160-164", "170") is False
    assert geocoding.house_number_matches("12", "14") is False


def test_postcode_quality_classifies_exact_partial_and_different_values():
    assert geocoding._postcode_quality(
        "SW1A 1AA",
        ["SW1A 1AA"],
    ) == "exact"

    assert geocoding._postcode_quality(
        "SW1A",
        ["SW1A 1AA"],
    ) == "partial"

    assert geocoding._postcode_quality(
        "SW1A 1AA",
        ["E1 6AN"],
    ) == "different"

    assert geocoding._postcode_quality(
        None,
        ["SW1A 1AA"],
    ) == "not_supplied"

    assert geocoding._postcode_quality(
        "SW1A 1AA",
        [],
    ) == "not_returned"


def test_build_query_removes_empty_and_duplicate_components():
    query = geocoding._build_query(
        "12 Main Road",
        "Cape Town",
        "South Africa",
        "",
        "Cape Town",
    )

    assert query == "12 Main Road, Cape Town, South Africa"


def test_coordinates_from_result_validates_range_and_finite_values():
    result = {
        "position": {
            "coordinates": [18.4, -33.9],
        },
    }

    assert geocoding._coordinates_from_result(result) == (
        Decimal("-33.9"),
        Decimal("18.4"),
    )

    assert geocoding._coordinates_from_result({
        "position": {
            "coordinates": [181, 0],
        },
    }) is None

    assert geocoding._coordinates_from_result({
        "position": {
            "coordinates": ["x", 0],
        },
    }) is None

    assert geocoding._coordinates_from_result(None) is None


def test_geocode_rough_address_returns_first_usable_coordinate_result(
    monkeypatch,
    app,
):
    monkeypatch.setattr(
        geocoding,
        "_tomtom_results",
        lambda *args: [
            {
                "position": {
                    "coordinates": [181, 0],
                },
                "title": "Invalid",
            },
            {
                "position": {
                    "coordinates": [18.4, -33.9],
                },
                "title": "Cape Town",
            },
        ],
    )

    with app.app_context():
        result = geocoding.geocode_rough_address("  Cape Town  ")

    assert result == {
        "latitude": -33.9,
        "longitude": 18.4,
        "label": "Cape Town",
    }


def test_geocode_rough_address_rejects_empty_and_unusable_results(
    monkeypatch,
    app,
):
    with app.app_context():
        with pytest.raises(AddressNotFound):
            geocoding.geocode_rough_address(" ")

        monkeypatch.setattr(
            geocoding,
            "_tomtom_results",
            lambda *args: [],
        )

        with pytest.raises(AddressNotFound):
            geocoding.geocode_rough_address("Somewhere")

        monkeypatch.setattr(
            geocoding,
            "_tomtom_results",
            lambda *args: [{"title": "No coords"}],
        )

        with pytest.raises(GeocodingUnavailable):
            geocoding.geocode_rough_address("Somewhere")


def test_reverse_geocode_returns_structured_address(
    monkeypatch,
    app,
):
    payload = [
        {
            "type": "address",
            "id": "tt-123",
            "title": "12 Main Road, Cape Town",
            "address": {
                "municipalitySubdivision": "Gardens",
                "municipality": "Cape Town",
                "country": "South Africa",
                "countryCodeIso2": "ZA",
                "houseNumber": "12",
                "street": "Main Road",
                "postalCode": "8001",
                "countrySubdivision": "Western Cape",
            },
        },
    ]

    monkeypatch.setattr(
        geocoding,
        "_tomtom_results",
        lambda *args: payload,
    )

    with app.app_context():
        address = geocoding.reverse_geocode(
            Decimal("-33.9"),
            Decimal("18.4"),
        )

    assert address["address_line_1"] == "12 Main Road"
    assert address["location"] == "Gardens"
    assert address["city"] == "Cape Town"
    assert address["country_code"] == "ZA"
    assert address["provider"] == "tomtom"
    assert address["provider_id"] == "tt-123"


def test_reverse_geocode_rejects_missing_address_result(
    monkeypatch,
    app,
):
    monkeypatch.setattr(
        geocoding,
        "_tomtom_results",
        lambda *args: [],
    )

    with app.app_context(), pytest.raises(AddressNotFound):
        geocoding.reverse_geocode(
            Decimal("0"),
            Decimal("0"),
        )


def test_search_address_ranks_exact_building_and_postcode_match(
    monkeypatch,
    app,
):
    result = {
        "type": "address",
        "id": "tt-456",
        "title": "12 Main Road, Cape Town",
        "address": {
            "countryCodeIso2": "ZA",
            "street": "Main Road",
            "houseNumber": "12",
            "municipality": "Cape Town",
            "postalCode": "8001",
            "country": "South Africa",
        },
        "position": {
            "coordinates": [18.4241, -33.9249],
        },
    }

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"results": [result]}

    monkeypatch.setattr(
        geocoding.requests,
        "get",
        lambda *args, **kwargs: FakeResponse(),
    )

    with app.app_context():
        candidates = geocoding.search_address(
            "12 Main Road",
            "Cape Town",
            "ZA",
            postal_code="8001",
        )

    assert len(candidates) == 1
    assert candidates[0]["precision"] == "building"
    assert candidates[0]["postcode_quality"] == "exact"
    assert candidates[0]["exact_house_number_match"] is True
    assert candidates[0]["latitude"] == Decimal("-33.9249")


def test_search_address_rejects_invalid_country_and_missing_city(app):
    with app.app_context():
        with pytest.raises(ValueError, match="country code"):
            geocoding.search_address(
                "Main Road",
                "Cape Town",
                "ZZ",
            )

        with pytest.raises(ValueError, match="city"):
            geocoding.search_address(
                "Main Road",
                " ",
                "ZA",
            )


def test_get_directions_url_encodes_destination():
    result = geocoding.get_directions_url(
        Decimal("-33.9"),
        Decimal("18.4"),
    )

    assert result.startswith(
        "https://www.google.com/maps/dir/?api=1&",
    )
    assert "destination=-33.9%2C18.4" in result


def test_geocoding_timeout_raises_service_unavailable(
    app,
    monkeypatch,
):

    def fail_request(*args, **kwargs):
        raise requests.Timeout("TomTom timed out.")

    monkeypatch.setattr(
        geocoding.requests,
        "get",
        fail_request,
    )

    with app.app_context():
        with pytest.raises(
                GeocodingUnavailable,
                match="Unable to contact",
        ):
            geocoding.geocode_rough_address(
                "Cape Town",
            )


def test_geocoding_rejects_invalid_json(
    app,
    monkeypatch,
):

    class FakeResponse:

        def raise_for_status(self):
            pass

        def json(self):
            raise ValueError("Invalid JSON")

    monkeypatch.setattr(
        geocoding.requests,
        "get",
        lambda *args, **kwargs: FakeResponse(),
    )

    with app.app_context():
        with pytest.raises(
                GeocodingUnavailable,
                match="invalid JSON",
        ):
            geocoding.geocode_rough_address(
                "Cape Town",
            )


def test_geocoding_rejects_unexpected_response_structure(
    app,
    monkeypatch,
):

    class FakeResponse:

        def raise_for_status(self):
            pass

        def json(self):
            return {
                "unexpected": [],
            }

    monkeypatch.setattr(
        geocoding.requests,
        "get",
        lambda *args, **kwargs: FakeResponse(),
    )

    with app.app_context():
        with pytest.raises(
                GeocodingUnavailable,
                match="unexpected response",
        ):
            geocoding.geocode_rough_address(
                "Cape Town",
            )
