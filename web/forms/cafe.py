import re

from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    FieldList,
    FileField,
    Form,
    FormField,
    SelectField,
    TimeField,
)
from wtforms.fields.simple import StringField, TextAreaField, SubmitField
from wtforms.validators import (
    DataRequired,
    ValidationError
)

from web.forms.helpers.common import strip_string
from web.forms.helpers.contact import phone_render_kw, phone_validators
from web.forms.helpers.files import file_render_kw, file_validators
from web.forms.helpers.strings import string_render_kw, string_validators
from web.forms.helpers.timezones import TIMEZONE_CHOICES, timezone_render_kw, timezone_validators
from web.forms.helpers.urls import url_render_kw, url_validators, validate_image_url_scheme

# ------------------------------------------------------------------------------------------------------
# CAFE FORM HELPERS
# ------------------------------------------------------------------------------------------------------
MANUAL_CLOSED_MESSAGE_REQUIRED = "Please select a closure reason."


def validate_manual_closed_message(form, field) -> None:
    if form.is_manually_closed.data and not field.data:
        raise ValidationError(MANUAL_CLOSED_MESSAGE_REQUIRED)


SEATING_CHOICES = [
    ("", "Select a seating range"),
    ("0-10", "0–10 Seats"),
    ("10-20", "10–20 Seats"),
    ("20-30", "20–30 Seats"),
    ("30-40", "30–40 Seats"),
    ("40-50", "40–50 Seats"),
    ("50+", "50+ Seats"),
]

SEATING_VALUES = {
    value
    for value, _label in SEATING_CHOICES
    if value
}


def normalize_seating_value(value: str | None) -> str:
    """Normalise stored seating ranges to one of the supported choices."""
    if not value:
        return ""

    normalized = re.sub(r"\s+", "", str(value))
    normalized = normalized.replace("–", "-").replace("—", "-")

    return normalized if normalized in SEATING_VALUES else ""


# ------------------------------------------------------------------------------------------------------
# OPENING HOURS
# ------------------------------------------------------------------------------------------------------

def validate_opening_time(form, field) -> None:
    if form.is_closed.data:
        return

    if field.data is None:
        raise ValidationError(
            "Enter an opening time or mark this day as closed."
        )


def validate_closing_time(form, field) -> None:
    if form.is_closed.data:
        return

    if field.data is None:
        raise ValidationError(
            "Enter a closing time or mark this day as closed."
        )

    if field.data == form.opens_at.data:
        raise ValidationError(
            "Closing time must differ from opening time."
        )


class OpeningHoursDayForm(Form):
    opens_at = TimeField(
        "Opens",
        format="%H:%M",
        validators=[validate_opening_time],
        render_kw={
            "type": "time",
            "step": 60,
        },
    )

    closes_at = TimeField(
        "Closes",
        format="%H:%M",
        validators=[validate_closing_time],
        render_kw={
            "type": "time",
            "step": 60,
        },
    )

    is_closed = BooleanField("Closed")


# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

class CafeForm(FlaskForm):
    name = StringField(
        "Cafe Name",
        validators=string_validators(
            min_len=2,
            max_len=50,
            required=True,
            required_message="Please enter the café name.",
        ),
        render_kw=string_render_kw(
            min_len=2,
            max_len=50,
            required=True,
            required_message="Please enter the café name.",
            placeholder="Your Cafe Name",
        ),
        filters=[strip_string],
    )

    overview = TextAreaField(
        "Overview",
        validators=string_validators(
            max_len=20_000,
            required=True,
            required_message="Please give the café an overview.",
        ),
        render_kw=string_render_kw(
            max_len=20_000,
            required=True,
            required_message="Please give the café an overview.",
        ),
        filters=[strip_string],
    )

    description = TextAreaField(
        "Short Description",
        validators=string_validators(
            max_len=240,
            required=True,
            required_message="Please give the café a description.",
        ),
        render_kw=string_render_kw(
            max_len=240,
            required=True,
            required_message="Please give the café a description.",
            placeholder="Write a short description of this café...",
        ),
        filters=[strip_string],
    )

    seats = SelectField(
        "Seating Capacity",
        choices=SEATING_CHOICES,
        default="",
        validators=[
            DataRequired(
                message="Please select the café's approximate seating capacity."
            )
        ],
        render_kw={
            "required": True,
            "data-msg-required": "Please select the café's approximate seating capacity.",
        },
        filters=[normalize_seating_value],
        validate_choice=True,
    )

    coffee_price = StringField(
        "Coffee Price",
        validators=string_validators(max_len=40),
        render_kw=string_render_kw(
            max_len=40,
            placeholder="£ 2.50",
        ),
        filters=[strip_string],
    )

    phone_number = StringField(
        "Phone Number (Optional)",
        validators=phone_validators(),
        render_kw=phone_render_kw(placeholder="Enter the café's phone number"),
        filters=[strip_string],
    )

    timezone = SelectField(
        "Time Zone",
        choices=TIMEZONE_CHOICES,
        validators=timezone_validators(required=True),
        render_kw=timezone_render_kw(required=True),
        validate_choice=True,
    )

    is_manually_closed = BooleanField(
        "Manually Closed"
    )

    manual_closed_message = SelectField(
        "Reason",
        choices=[
            ("", "Select a reason"),
            ("event", "Event"),
            ("private_function", "Private Function"),
            ("maintenance", "Maintenance"),
            ("renovations", "Renovations"),
            ("staffing_issues", "Staffing Issues"),
            ("stock_issues", "Stock Issues"),
            ("power_outage", "Power Outage"),
            ("water_outage", "Water Outage"),
            ("technical_issues", "Technical Issues"),
            ("health_safety", "Health & Safety"),
            ("security", "Security"),
            ("weather", "Weather"),
            ("inspection", "Inspection"),
            ("emergency", "Emergency"),
            ("permanent", "Permanently Closed"),
            ("other", "Other"),
        ],
        default="",
        validators=[validate_manual_closed_message],
        render_kw={
            "data-msg-required": MANUAL_CLOSED_MESSAGE_REQUIRED,
        },
    )

    opening_hours = FieldList(
        FormField(OpeningHoursDayForm),
        min_entries=7,
        max_entries=7,
    )

    # Cover image upload
    image = FileField(
        "Upload cover photo",
        validators=file_validators(
            max_size_mb=5,
            is_image=True,
        ),
        render_kw=file_render_kw(
            max_size_mb=5,
            is_image=True,
        ),
    )

    # Optional external image URL
    image_url = StringField(
        "Image URL",
        validators=[
            *url_validators(max_len=500),
            validate_image_url_scheme,
        ],
        render_kw=url_render_kw(max_len=500),
        filters=[strip_string],
    )

    def validate(self, extra_validators=None):
        manually_closed = self.is_manually_closed.data
        self.manual_closed_message.validate_choice = manually_closed

        if manually_closed:
            for entry in self.opening_hours.entries:
                entry.form.opens_at.validators = []
                entry.form.closes_at.validators = []

        return super().validate(extra_validators=extra_validators)


class CafeAddForm(CafeForm):
    submit = SubmitField("Add Cafe")


class CafeEditForm(CafeForm):
    submit = SubmitField("Save Changes")
