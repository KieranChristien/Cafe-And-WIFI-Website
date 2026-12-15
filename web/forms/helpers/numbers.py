from decimal import Decimal
from math import isfinite
from typing import Literal, Sequence

from wtforms.validators import InputRequired, NumberRange, Optional

from web.forms.helpers.common import required_render_kw, required_validators
from web.forms.helpers.types import AutocompletePart

# ------------------------------------------------------------------------------------------------------
# RANGE VALIDATION
# ------------------------------------------------------------------------------------------------------
RATING_RANGE_INVALID = "Please choose a rating between 1 and 5."
RangeNumber = int | float | Decimal


def validate_range_bounds(
    min_value: RangeNumber | None = None,
    max_value: RangeNumber | None = None,
) -> None:
    """Validate numeric range boundaries."""

    if min_value is not None and not isfinite(min_value):
        raise ValueError("`min_value` must be finite.")

    if max_value is not None and not isfinite(max_value):
        raise ValueError("`max_value` must be finite.")

    if (
            min_value is not None
            and max_value is not None
            and max_value < min_value
    ):
        raise ValueError(
            "`min_value` cannot be greater than `max_value`.",
        )


def range_validators(
    min_value: RangeNumber | None = None,
    max_value: RangeNumber | None = None,
    required: bool = False,
    required_message: str | None = None,
) -> list:
    validate_range_bounds(min_value, max_value)

    validators: list = (
        required_validators(InputRequired, required_message)
        if required
        else [Optional()]
    )

    if min_value is not None:
        validators.append(
            NumberRange(
                min=min_value,
                message=f"Please choose a value of at least {min_value}.",
            ),
        )

    if max_value is not None:
        validators.append(
            NumberRange(
                max=max_value,
                message=f"Please choose a value of {max_value} or less.",
            ),
        )

    return validators


def range_render_kw(
    min_value: RangeNumber | None = None,
    max_value: RangeNumber | None = None,
    step: RangeNumber | None = None,
    required: bool = False,
    required_message: str | None = None,
    autocomplete: Sequence[AutocompletePart] | Literal["on", "off"] | None = None,
) -> dict:
    validate_range_bounds(min_value, max_value)

    if step is not None and step <= 0:
        raise ValueError("`step` must be greater than zero.")

    render_kw: dict = (
        required_render_kw(required_message)
        if required
        else {}
    )

    if min_value is not None:
        render_kw["min"] = min_value
        render_kw["data-msg-range-underflow"] = (
            f"Range must be {min_value} or more."
        )

    if max_value is not None:
        render_kw["max"] = max_value
        render_kw["data-msg-range-overflow"] = (
            f"Range must be {max_value} or less."
        )

    if step is not None:
        render_kw["step"] = step

    if autocomplete is not None:
        render_kw["autocomplete"] = (
            autocomplete
            if isinstance(autocomplete, str)
            else " ".join(map(str, autocomplete))
        )

    render_kw["type"] = "range"

    return render_kw
