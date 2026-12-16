from types import SimpleNamespace

from web.services.overview import sanitize_overview
from web.services.phone_number import format_phone_number
from web.services import timezone as timezone_service


def test_sanitize_overview_keeps_allowed_formatting_and_removes_script_content():
    cleaned = sanitize_overview(
        '<p>Hello <strong>world</strong>.</p>'
        '<script>alert("x")</script>',
    )

    assert "<p>" in cleaned
    assert "<strong>world</strong>" in cleaned
    assert "alert" not in cleaned
    assert "<script" not in cleaned


def test_sanitize_overview_removes_unsafe_attributes_and_urls():
    cleaned = sanitize_overview(
        '<a href="javascript:alert(1)" onclick="alert(2)">click</a>',
    )

    assert "onclick" not in cleaned
    assert "javascript:" not in cleaned


def test_sanitize_overview_handles_empty_input():
    assert sanitize_overview(None) == ""
    assert sanitize_overview("") == ""


def test_format_phone_number_formats_valid_international_number():
    assert format_phone_number(
        "+442079460018",
    ) == "+44 20 7946 0018"


def test_format_phone_number_returns_unparseable_or_invalid_value_unchanged():
    assert format_phone_number(None) == ""
    assert format_phone_number("") == ""
    assert format_phone_number(
        "not a phone number",
    ) == "not a phone number"
    assert format_phone_number("+123") == "+123"


def test_timezone_lookup_uses_timezonefinder_and_validates_zone(
    monkeypatch,
):
    calls = {}

    def fake_timezone_at(**kwargs):
        calls.update(kwargs)
        return "Africa/Johannesburg"

    monkeypatch.setattr(
        timezone_service,
        "_timezone_finder",
        SimpleNamespace(timezone_at=fake_timezone_at),
    )

    assert timezone_service.get_timezone_from_coordinates(
        -33.9,
        18.4,
    ) == "Africa/Johannesburg"

    assert calls == {
        "lat": -33.9,
        "lng": 18.4,
    }


def test_timezone_lookup_returns_none_when_finder_has_no_result(
    monkeypatch,
):
    monkeypatch.setattr(
        timezone_service,
        "_timezone_finder",
        SimpleNamespace(
            timezone_at=lambda **kwargs: None,
        ),
    )

    assert timezone_service.get_timezone_from_coordinates(
        0,
        0,
    ) is None


def test_timezone_lookup_rejects_coordinates_outside_world_bounds():
    import pytest

    with pytest.raises(ValueError, match="latitude"):
        timezone_service.get_timezone_from_coordinates(91, 0)

    with pytest.raises(ValueError, match="longitude"):
        timezone_service.get_timezone_from_coordinates(0, 181)
