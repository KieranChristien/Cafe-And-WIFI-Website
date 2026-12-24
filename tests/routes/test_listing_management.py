from decimal import Decimal
from importlib import import_module
from io import BytesIO

import pytest
from PIL import Image

from tests.factories import make_photo
from web.extensions import db
from web.models import CafePhoto
from web.models.cafe import (
    Cafe,
    CafeOpeningHour,
    CafeReview,
)
from web.services.geocoding import (
    AddressNotFound,
    GeocodingUnavailable,
)

listing_routes = import_module("web.routes.listing")


def valid_listing_data(**overrides):
    """Return a valid café listing submission."""

    data = {
        "name": "Test Café",
        "overview": "<p>A comfortable place to work.</p>",
        "description": "Coffee and Wi-Fi.",
        "seats": "10-20",
        "coffee_price": "3.50",
        "timezone": "Africa/Johannesburg",
        "image_url": "https://example.test/cover.jpg",
        "latitude": "-33.9249",
        "longitude": "18.4241",
        "manual_closed_message": "",
    }

    # Mark all seven days as closed.
    # Individual tests can replace these values.
    for weekday in range(7):
        data[f"opening_hours-{weekday}-is_closed"] = "y"

    data.update(overrides)

    return data


def mock_reverse_geocode(monkeypatch):
    """Mock TomTom reverse geocoding and return its recorded calls."""

    calls = []

    def fake_reverse_geocode(*, latitude, longitude):
        calls.append((latitude, longitude))

        return {
            "address_line_1": "12 Main Road",
            "address_line_2": None,
            "location": "Gardens",
            "postal_code": "8001",
            "city": "Cape Town",
            "country": "South Africa",
            "country_code": "ZA",
            "provider": "tomtom",
            "provider_id": "test-location-123",
        }

    monkeypatch.setattr(
        listing_routes,
        "reverse_geocode",
        fake_reverse_geocode,
    )

    return calls


def make_png(filename="test.png"):
    """Generate a real PNG file for upload tests."""

    image = BytesIO()

    Image.new(
        "RGB",
        (12, 12),
        "white",
    ).save(image, format="PNG")

    image.seek(0)

    return image, filename


@pytest.mark.parametrize(
    ("value", "minimum", "maximum", "expected"),
    [
        (
                "-33.9249",
                Decimal("-90"),
                Decimal("90"),
                Decimal("-33.9249000"),
        ),
        (
                "18.4241",
                Decimal("-180"),
                Decimal("180"),
                Decimal("18.4241000"),
        ),
        (
                "0",
                Decimal("-90"),
                Decimal("90"),
                Decimal("0E-7"),
        ),
        (
                "90",
                Decimal("-90"),
                Decimal("90"),
                Decimal("90.0000000"),
        ),
        (
                "-180",
                Decimal("-180"),
                Decimal("180"),
                Decimal("-180.0000000"),
        ),
    ],
)
def test_parse_coordinate_accepts_and_normalises_valid_values(
    value,
    minimum,
    maximum,
    expected,
):
    result = listing_routes.parse_coordinate(
        value,
        minimum=minimum,
        maximum=maximum,
    )

    assert result == expected


@pytest.mark.parametrize(
    "value",
    [
        None,
        "",
        " ",
        "NaN",
        "Infinity",
        "-Infinity",
        "91",
        "-91",
        "181",
        "-181",
        "1e2",
        "not-a-coordinate",
    ],
)
def test_parse_coordinate_rejects_invalid_values(value):

    with pytest.raises(ValueError):
        listing_routes.parse_coordinate(
            value,
            minimum=Decimal("-90"),
            maximum=Decimal("90"),
        )


def test_parse_coordinate_rounds_to_seven_decimal_places():

    result = listing_routes.parse_coordinate(
        "-33.92491235",
        minimum=Decimal("-90"),
        maximum=Decimal("90"),
    )

    assert result == Decimal("-33.9249124")


def test_address_preview_returns_geocoding_results(
    client,
    monkeypatch,
):

    expected = {
        "latitude": -33.9249,
        "longitude": 18.4241,
        "label": "12 Main Road, Cape Town",
    }

    calls = []

    def fake_geocode(address):
        calls.append(address)
        return expected

    monkeypatch.setattr(
        listing_routes,
        "geocode_rough_address",
        fake_geocode,
    )

    response = client.post(
        "/listing/address-preview",
        data={
            "address": "12 Main Road, Cape Town",
        },
    )

    assert response.status_code == 200
    assert response.get_json() == expected
    assert calls == ["12 Main Road, Cape Town"]


def test_address_preview_rejects_invalid_form_data(
    client,
    monkeypatch,
):

    calls = []

    monkeypatch.setattr(
        listing_routes,
        "geocode_rough_address",
        lambda address: calls.append(address),
    )

    response = client.post(
        "/listing/address-preview",
        data={
            "address": "x",
        },
    )

    assert response.status_code == 400
    assert "errors" in response.get_json()
    assert calls == []


@pytest.mark.parametrize(
    ("exception", "expected_status", "expected_message"),
    [
        (
                AddressNotFound("No matching address."),
                404,
                "No matching address.",
        ),
        (
                GeocodingUnavailable("Provider unavailable."),
                503,
                "The location service is unavailable.",
        ),
    ],
)
def test_address_preview_handles_geocoding_errors(
    client,
    monkeypatch,
    exception,
    expected_status,
    expected_message,
):

    def fail_geocoding(address):
        raise exception

    monkeypatch.setattr(
        listing_routes,
        "geocode_rough_address",
        fail_geocoding,
    )

    response = client.post(
        "/listing/address-preview",
        data={
            "address": "12 Main Road",
        },
    )

    assert response.status_code == expected_status

    assert response.get_json() == {
        "errors": expected_message,
    }


def test_timezone_preview_returns_timezone(
    client,
    monkeypatch,
):

    calls = []

    def fake_timezone_lookup(latitude, longitude):
        calls.append((latitude, longitude))
        return "Africa/Johannesburg"

    monkeypatch.setattr(
        listing_routes,
        "get_timezone_from_coordinates",
        fake_timezone_lookup,
    )

    response = client.post(
        "/listing/timezone-preview",
        data={
            "latitude": "-33.9249",
            "longitude": "18.4241",
        },
    )

    assert response.status_code == 200

    assert response.get_json() == {
        "timezone": "Africa/Johannesburg",
    }

    assert calls == [
        (-33.9249, 18.4241),
    ]


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [
        ("91", "18"),
        ("-91", "18"),
        ("-33", "181"),
        ("-33", "-181"),
        ("NaN", "18"),
        ("invalid", "18"),
        ("", "18"),
        ("-33", ""),
    ],
)
def test_timezone_preview_rejects_invalid_coordinates(
    client,
    monkeypatch,
    latitude,
    longitude,
):

    calls = []

    monkeypatch.setattr(
        listing_routes,
        "get_timezone_from_coordinates",
        lambda **kwargs: calls.append(kwargs),
    )

    response = client.post(
        "/listing/timezone-preview",
        data={
            "latitude": latitude,
            "longitude": longitude,
        },
    )

    assert response.status_code == 400
    assert "errors" in response.get_json()
    assert calls == []


def test_timezone_preview_returns_422_when_timezone_is_unknown(
    client,
    monkeypatch,
):

    monkeypatch.setattr(
        listing_routes,
        "get_timezone_from_coordinates",
        lambda **kwargs: None,
    )

    response = client.post(
        "/listing/timezone-preview",
        data={
            "latitude": "0",
            "longitude": "0",
        },
    )

    assert response.status_code == 422
    assert "errors" in response.get_json()


def test_add_listing_page_loads(client):

    response = client.get("/listing/add")

    assert response.status_code == 200
    assert b"Add Caf" in response.data


def test_add_listing_rejects_invalid_form(client):

    response = client.post(
        "/listing/add",
        data={},
    )

    assert response.status_code == 200

    with client.application.app_context():
        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)),
        ) == 0


def test_add_listing_requires_cover_image(
    client,
    monkeypatch,
):

    calls = mock_reverse_geocode(monkeypatch)

    response = client.post(
        "/listing/add",
        data=valid_listing_data(
            image_url="",
        ),
    )

    assert response.status_code == 200

    # Image validation must happen before geocoding.
    assert calls == []

    with client.application.app_context():
        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)),
        ) == 0


def test_add_listing_rejects_unknown_attribute_slugs(
    client,
    monkeypatch,
):

    calls = mock_reverse_geocode(monkeypatch)

    data = valid_listing_data(
        attribute_slugs="this-attribute-does-not-exist",
    )

    response = client.post(
        "/listing/add",
        data=data,
    )

    assert response.status_code == 200

    # The request should fail before contacting TomTom.
    assert calls == []

    with client.application.app_context():
        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)),
        ) == 0


def test_add_listing_saves_cafe_and_redirects(
    client,
    monkeypatch,
):

    mock_reverse_geocode(monkeypatch)

    response = client.post(
        "/listing/add",
        data=valid_listing_data(
            name="Cape Town Coffee",
        ),
    )

    assert response.status_code == 303

    assert response.headers["Location"].endswith(
        "/listing/1",
    )

    with client.application.app_context():
        cafe = db.session.scalar(
            db.select(Cafe).where(
                Cafe.name == "Cape Town Coffee",
            ),
        )

        assert cafe is not None

        assert cafe.description == "Coffee and Wi-Fi."
        assert cafe.location == "Gardens"
        assert cafe.address_line_1 == "12 Main Road"
        assert cafe.postal_code == "8001"
        assert cafe.city == "Cape Town"
        assert cafe.country == "South Africa"

        assert cafe.latitude == Decimal("-33.9249000")
        assert cafe.longitude == Decimal("18.4241000")

        assert cafe.coffee_price == Decimal("3.50")

        assert cafe.is_manually_closed is False
        assert cafe.manual_closed_message is None

        assert cafe.img_url == (
            "https://example.test/cover.jpg"
        )

        assert cafe.img_public_id is None

        hours = db.session.scalars(
            db.select(CafeOpeningHour)
            .where(CafeOpeningHour.cafe_id == cafe.id)
            .order_by(CafeOpeningHour.weekday),
        ).all()

        assert len(hours) == 7

        assert [
                   hour.weekday for hour in hours
               ] == list(range(7))

        assert all(
            hour.is_closed for hour in hours
        )


def test_add_listing_uploads_cover_and_gallery_photos(
    client,
    monkeypatch,
):

    mock_reverse_geocode(monkeypatch)

    uploaded_assets = [
        {
            "secure_url": "https://example.test/cover.jpg",
            "public_id": "cover-123",
            "asset_id": "asset-cover-123",
        },
        {
            "secure_url": "https://example.test/gallery.jpg",
            "public_id": "gallery-123",
            "asset_id": "asset-gallery-123",
        },
    ]

    uploaded_filenames = []

    def fake_upload(file_storage):
        uploaded_filenames.append(
            file_storage.filename,
        )

        return (
            uploaded_assets[len(uploaded_filenames) - 1],
            None,
        )

    monkeypatch.setattr(
        listing_routes,
        "upload_image_file",
        fake_upload,
    )

    data = valid_listing_data(
        image_url="",
        image=make_png("cover.png"),
        photos=make_png("gallery.png"),
        name="Uploaded Café",
    )

    response = client.post(
        "/listing/add",
        data=data,
    )

    assert response.status_code == 303

    assert uploaded_filenames == [
        "cover.png",
        "gallery.png",
    ]

    with client.application.app_context():
        cafe = db.session.scalar(
            db.select(Cafe).where(
                Cafe.name == "Uploaded Café",
            ),
        )

        assert cafe is not None

        assert cafe.img_url == (
            "https://example.test/cover.jpg"
        )

        assert cafe.img_public_id == "cover-123"
        assert cafe.img_asset_id == "asset-cover-123"

        assert len(cafe.photos) == 1

        photo = cafe.photos[0]

        assert photo.img_url == (
            "https://example.test/gallery.jpg"
        )

        assert photo.img_public_id == "gallery-123"
        assert photo.img_asset_id == "asset-gallery-123"


def test_add_listing_cleans_up_uploaded_image_when_commit_fails(
    client,
    monkeypatch,
):

    mock_reverse_geocode(monkeypatch)

    uploaded_asset = {
        "secure_url": "https://example.test/cover.jpg",
        "public_id": "temporary-cover",
        "asset_id": "temporary-asset",
    }

    monkeypatch.setattr(
        listing_routes,
        "upload_image_file",
        lambda file: (uploaded_asset, None),
    )

    deleted_assets = []

    monkeypatch.setattr(
        listing_routes,
        "delete_image_file",
        lambda public_id: deleted_assets.append(public_id),
    )

    def failed_commit(**kwargs):
        db.session.rollback()
        return False

    monkeypatch.setattr(
        listing_routes,
        "commit_session",
        failed_commit,
    )

    response = client.post(
        "/listing/add",
        data=valid_listing_data(
            image_url="",
            image=make_png("cover.png"),
            name="Failed Café",
        ),
    )

    assert response.status_code == 200

    assert deleted_assets == [
        "temporary-cover",
    ]

    with client.application.app_context():
        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)).where(
                Cafe.name == "Failed Café",
            ),
        ) == 0


def test_edit_listing_page_loads(
    client,
    cafe_factory,
):

    cafe_id = cafe_factory(
        name="Existing Café",
    )

    response = client.get(
        f"/listing/{cafe_id}/edit",
    )

    assert response.status_code == 200
    assert b"Existing Caf" in response.data


def test_edit_listing_updates_existing_cafe_without_replacing_cover(
    client,
    cafe_factory,
    monkeypatch,
):

    cafe_id = cafe_factory(
        name="Original Café",
        img_url="https://example.test/original.jpg",
        img_public_id="original-cover",
        img_asset_id="original-asset",
    )

    mock_reverse_geocode(monkeypatch)

    deleted_assets = []

    monkeypatch.setattr(
        listing_routes,
        "delete_image_file",
        lambda public_id: deleted_assets.append(public_id),
    )

    response = client.post(
        f"/listing/{cafe_id}/edit",
        data=valid_listing_data(
            name="Updated Café",
            image_url="",
        ),
    )

    assert response.status_code == 303

    with client.application.app_context():
        cafe = db.session.get(Cafe, cafe_id)

        assert cafe is not None

        assert cafe.name == "Updated Café"

        # Original cover must remain intact.
        assert cafe.img_url == (
            "https://example.test/original.jpg"
        )

        assert cafe.img_public_id == "original-cover"
        assert cafe.img_asset_id == "original-asset"

        assert len(cafe.opening_hours) == 7

    # Do not delete an image that is still being used.
    assert deleted_assets == []


def test_edit_listing_replaces_cover_and_deletes_old_cloudinary_asset(
    client,
    cafe_factory,
    monkeypatch,
):

    cafe_id = cafe_factory(
        name="Original Café",
        img_url="https://example.test/original.jpg",
        img_public_id="old-cover",
        img_asset_id="old-asset",
    )

    mock_reverse_geocode(monkeypatch)

    deleted_assets = []

    monkeypatch.setattr(
        listing_routes,
        "delete_image_file",
        lambda public_id: deleted_assets.append(public_id),
    )

    response = client.post(
        f"/listing/{cafe_id}/edit",
        data=valid_listing_data(
            name="Rebranded Café",
            image_url="https://example.test/new-cover.jpg",
        ),
    )

    assert response.status_code == 303

    with client.application.app_context():
        cafe = db.session.get(Cafe, cafe_id)

        assert cafe.img_url == (
            "https://example.test/new-cover.jpg"
        )

        # Switching to an external image URL removes the old
        # Cloudinary identifiers.
        assert cafe.img_public_id is None
        assert cafe.img_asset_id is None

    assert deleted_assets == [
        "old-cover",
    ]


def test_edit_listing_cannot_remove_another_cafes_photo(
    client,
    cafe_factory,
    app,
    monkeypatch,
):

    target_id = cafe_factory(
        name="Target Café",
    )

    other_id = cafe_factory(
        name="Other Café",
    )

    with app.app_context():
        other_cafe = db.session.get(Cafe, other_id)

        photo = make_photo(other_cafe)
        photo_id = photo.id

        db.session.commit()

    reverse_calls = mock_reverse_geocode(monkeypatch)

    response = client.post(
        f"/listing/{target_id}/edit",
        data=valid_listing_data(
            image_url="",
            remove_photo_ids=str(photo_id),
        ),
    )

    assert response.status_code == 200

    # Invalid photo selections are rejected before geocoding.
    assert reverse_calls == []

    with app.app_context():
        photo = db.session.get(
            CafePhoto,
            photo_id,
        )

        assert photo is not None
        assert photo.cafe_id == other_id


def test_edit_listing_rejects_gallery_exceeding_twenty_photos(
    client,
    cafe_factory,
    app,
    monkeypatch,
):

    cafe_id = cafe_factory(
        name="Full Gallery Café",
    )

    with app.app_context():

        cafe = db.session.get(Cafe, cafe_id)

        for number in range(20):
            make_photo(
                cafe,
                img_url=(
                    f"https://example.test/photo-{number}.jpg"
                ),
            )

        db.session.commit()

    reverse_calls = mock_reverse_geocode(monkeypatch)

    upload_calls = []

    monkeypatch.setattr(
        listing_routes,
        "upload_image_file",
        lambda file: upload_calls.append(file.filename),
    )

    response = client.post(
        f"/listing/{cafe_id}/edit",
        data=valid_listing_data(
            name="Full Gallery Café",
            image_url="",
            photos=(
                BytesIO(b"placeholder"),
                "extra.png",
            ),
        ),
    )

    assert response.status_code == 200

    assert reverse_calls == []
    assert upload_calls == []

    with app.app_context():

        cafe = db.session.get(Cafe, cafe_id)

        assert len(cafe.photos) == 20


def test_view_listing_displays_cafe_information(
    client,
    cafe_factory,
):

    cafe_id = cafe_factory(
        name="The Roasted Bean",
        overview=(
            '<p>Excellent coffee.</p>'
            '<script>alert("unsafe")</script>'
        ),
        phone_number="+442079460018",
        address_line_1="12 Main Road",
        city="Cape Town",
        country="South Africa",
        latitude=Decimal("-33.9249"),
        longitude=Decimal("18.4241"),
        location_provider="tomtom",
        timezone="Africa/Johannesburg",
    )

    response = client.get(
        f"/listing/{cafe_id}",
    )

    assert response.status_code == 200

    assert b"The Roasted Bean" in response.data
    assert b"Excellent coffee." in response.data

    # Unsafe HTML must not reach the rendered page.
    assert b'alert("unsafe")' not in response.data


def test_view_listing_redirects_for_nonexistent_cafe(client):

    response = client.get(
        "/listing/99999",
    )

    assert response.status_code == 302

    assert response.headers["Location"].endswith("/")


def test_edit_listing_redirects_for_nonexistent_cafe(client):

    response = client.get(
        "/listing/99999/edit",
    )

    assert response.status_code == 302

    assert response.headers["Location"].endswith("/")


def test_submit_review_saves_review_and_redirects(
    client,
    cafe_factory,
):

    cafe_id = cafe_factory(
        name="Review Test Café",
    )

    response = client.post(
        f"/listing/{cafe_id}",
        data={
            "name": "Alex",
            "rating": "5",
            "body": "Excellent coffee and a comfortable workspace.",
        },
    )

    assert response.status_code == 303

    assert response.headers["Location"].endswith(
        f"/listing/{cafe_id}",
    )

    with client.application.app_context():
        reviews = db.session.scalars(
            db.select(CafeReview).where(
                CafeReview.cafe_id == cafe_id,
            ),
        ).all()

        assert len(reviews) == 1

        review = reviews[0]

        assert review.name == "Alex"
        assert review.rating == 5

        assert review.body == (
            "Excellent coffee and a comfortable workspace."
        )


def test_invalid_review_is_not_saved(
    client,
    cafe_factory,
):

    cafe_id = cafe_factory(
        name="Review Test Café",
    )

    response = client.post(
        f"/listing/{cafe_id}",
        data={
            "name": "",
            "rating": "6",
            "body": "",
        },
    )

    assert response.status_code == 200

    with client.application.app_context():
        assert db.session.scalar(
            db.select(db.func.count(CafeReview.id)).where(
                CafeReview.cafe_id == cafe_id,
            ),
        ) == 0


def test_example_listing_page_loads(client):

    response = client.get("/listing/example")

    assert response.status_code == 200


def test_add_listing_rejects_post_without_csrf_token(
    app,
    client,
    monkeypatch,
):

    app.config.update(
        WTF_CSRF_ENABLED=True,
        SESSION_COOKIE_SECURE=False,
    )

    reverse_calls = mock_reverse_geocode(monkeypatch)

    response = client.post(
        "/listing/add",
        data=valid_listing_data(),
    )

    # Invalid forms are re-rendered rather than automatically
    # returning HTTP 400.
    assert response.status_code == 200

    # CSRF validation must prevent the application from
    # proceeding to address verification.
    assert reverse_calls == []

    with app.app_context():
        assert db.session.scalar(
            db.select(db.func.count(Cafe.id)),
        ) == 0


def test_address_preview_enforces_rate_limit(
    client,
    monkeypatch,
):

    monkeypatch.setattr(
        listing_routes,
        "geocode_rough_address",
        lambda address: {
            "latitude": -33.9,
            "longitude": 18.4,
            "label": "Cape Town",
        },
    )

    for _ in range(10):

        response = client.post(
            "/listing/address-preview",
            data={
                "address": "Cape Town",
            },
        )

        assert response.status_code == 200

    response = client.post(
        "/listing/address-preview",
        data={
            "address": "Cape Town",
        },
    )

    assert response.status_code == 429
