from types import SimpleNamespace

import pytest
from wtforms import ValidationError

from web.forms.helpers.common import (
    lower_string,
    strip_string,
    validate_length_bounds,
)
from web.forms.helpers.contact import (
    normalize_phone_number,
    validate_phone_number,
)
from web.forms.helpers.numbers import (
    range_render_kw,
    validate_range_bounds,
)
from web.forms.helpers.strings import escape_like
from web.forms.helpers.timezones import validate_timezone
from web.forms.helpers.urls import validate_image_url_scheme


def test_string_helpers_handle_strings_and_none():
    assert strip_string("  Café  ") == "Café"
    assert strip_string(None) is None
    assert lower_string("Wi-Fi") == "wi-fi"
    assert lower_string(None) is None


def test_length_bound_validation_rejects_invalid_bounds():
    with pytest.raises(ValueError, match="cannot be negative"):
        validate_length_bounds(-1, 10)

    with pytest.raises(ValueError, match="cannot be negative"):
        validate_length_bounds(1, -1)

    with pytest.raises(ValueError, match="cannot be more"):
        validate_length_bounds(5, 4)

    validate_length_bounds(2, 5)


def test_range_bound_validation_rejects_non_finite_or_reversed_bounds():
    with pytest.raises(ValueError, match="finite"):
        validate_range_bounds(float("nan"), 5)

    with pytest.raises(ValueError, match="finite"):
        validate_range_bounds(0, float("inf"))

    with pytest.raises(ValueError, match="cannot be greater"):
        validate_range_bounds(5, 4)

    validate_range_bounds(0, 5)


def test_range_render_kwargs_include_accessible_validation_bounds():
    values = range_render_kw(
        min_value=0,
        max_value=5,
        step=0.5,
        required=True,
        required_message="Choose a rating.",
    )

    assert values["min"] == 0
    assert values["max"] == 5
    assert values["step"] == 0.5
    assert values["type"] == "range"
    assert values["required"] is True
    assert values["data-msg-required"] == "Choose a rating."


def test_escape_like_escapes_all_sql_like_wildcards():
    assert escape_like(
        r"50%_off\\today",
    ) == r"50\%\_off\\\\today"


def test_image_url_scheme_only_allows_http_and_https():
    field = SimpleNamespace(
        data="https://example.test/image.png",
    )

    validate_image_url_scheme(None, field)

    for value in (
            "javascript:alert(1)",
            "ftp://example.test/image.png",
            "https:///missing-host.png",
    ):
        with pytest.raises(ValidationError):
            validate_image_url_scheme(
                None,
                SimpleNamespace(data=value),
            )


def test_image_url_scheme_allows_empty_optional_value():
    validate_image_url_scheme(
        None,
        SimpleNamespace(data=""),
    )


def test_phone_number_validation_requires_international_prefix_without_region():
    with pytest.raises(
            ValidationError,
            match="international country code",
    ):
        validate_phone_number(
            SimpleNamespace(country_code=None),
            SimpleNamespace(data="020 7946 0018"),
        )


def test_phone_number_validation_normalises_valid_international_number():
    field = SimpleNamespace(
        data="+44 20 7946 0018",
    )

    validate_phone_number(
        SimpleNamespace(),
        field,
    )

    assert field.data == "+442079460018"


def test_phone_number_normalisation_uses_supplied_region():
    assert normalize_phone_number(
        "020 7946 0018",
        "GB",
    ) == "+442079460018"


def test_phone_number_validation_rejects_invalid_number():
    with pytest.raises(ValidationError):
        validate_phone_number(
            SimpleNamespace(),
            SimpleNamespace(data="+123"),
        )


def test_timezone_validator_accepts_valid_iana_name_and_rejects_invalid():
    validate_timezone(
        None,
        SimpleNamespace(data="Africa/Johannesburg"),
    )

    with pytest.raises(
            ValidationError,
            match="valid time zone",
    ):
        validate_timezone(
            None,
            SimpleNamespace(data="Mars/Olympus"),
        )
