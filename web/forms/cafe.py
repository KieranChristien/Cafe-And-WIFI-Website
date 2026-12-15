import re
from datetime import datetime
from decimal import Decimal

from flask_wtf import FlaskForm
from sqlalchemy import select, func
from wtforms import (
    BooleanField,
    FieldList,
    FileField,
    Form,
    FormField,
    SelectField,
    TimeField, SelectMultipleField, FloatField, DecimalField,
)
from wtforms.fields.simple import StringField, TextAreaField, SubmitField, HiddenField
from wtforms.validators import (
    DataRequired,
    Optional,
    ValidationError, NumberRange,
)
from wtforms.widgets import CheckboxInput

from web import db
from web.forms.helpers.common import strip_string
from web.forms.helpers.contact import phone_render_kw, phone_validators
from web.forms.helpers.files import file_render_kw, file_validators
from web.forms.helpers.numbers import range_render_kw, range_validators
from web.forms.helpers.strings import string_render_kw, string_validators
from web.forms.helpers.timezones import (
    TIMEZONE_CHOICES,
    timezone_render_kw,
    timezone_validators,
)
from web.forms.helpers.urls import (
    url_render_kw,
    url_validators,
    validate_image_url_scheme,
)
from web.models import Cafe, CafeAttribute

# ------------------------------------------------------------------------------------------------------
# CAFE FORM HELPERS
# ------------------------------------------------------------------------------------------------------
MANUAL_CLOSED_MESSAGE_REQUIRED = "Please select a closure reason."
PRICE_MIN = Decimal("0.00")
PRICE_MAX = Decimal("10.00")
PRICE_STEP = Decimal("0.05")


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
            "Enter an opening time or mark this day as closed.",
        )


def validate_closing_time(form, field) -> None:
    if form.is_closed.data:
        return

    if field.data is None:
        raise ValidationError(
            "Enter a closing time or mark this day as closed.",
        )

    if field.data == form.opens_at.data:
        raise ValidationError(
            "Closing time must differ from opening time.",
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
                message="Please select the café's approximate seating capacity.",
            ),
        ],
        render_kw={
            "required": True,
            "data-msg-required": "Please select the café's approximate seating "
                                 "capacity.",
        },
        filters=[normalize_seating_value],
        validate_choice=True,
    )

    coffee_price = DecimalField(
        "Coffee Price",
        places=2,
        validators=range_validators(
            min_value=PRICE_MIN,
            max_value=PRICE_MAX,
            required=True,
            required_message="Please enter your average coffee price.",
        ),
        render_kw={
            **range_render_kw(
                min_value=PRICE_MIN,
                max_value=PRICE_MAX,
                step=Decimal("0.01"),
            ),
            "inputmode": "decimal",
        },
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
        "Manually Closed",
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


class CafeSearchForm(FlaskForm):
    class Meta:
        csrf = False

    name = StringField(
        "Cafe Name",
        validators=string_validators(
            min_len=2,
            max_len=50,
        ),
        render_kw=string_render_kw(
            min_len=2,
            max_len=50,
            placeholder="Enter café name...",
        ),
        filters=[strip_string],
    )

    location = SelectField(
        "Location",
        validators=[
            Optional(),
        ],
        render_kw={
            "aria-label": "Select a café location",
        },
        validate_choice=True,
    )

    submit = SubmitField("Search")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        locations = db.session.scalars(
            select(Cafe.location)
            .where(
                Cafe.location.is_not(None),
                func.trim(Cafe.location) != "",
            )
            .distinct(),
        ).all()

        # Remove whitespace and duplicate locations.
        locations_by_key = {}

        for location in locations:
            location = location.strip()

            if location:
                locations_by_key.setdefault(
                    location.casefold(),
                    location,
                )

        # Keep the dropdown alphabetically organised.
        sorted_locations = sorted(
            locations_by_key.values(),
            key=str.casefold,
        )

        self.location.choices = [
            ("", "Any area"),
            *[
                (location, location)
                for location in sorted_locations
            ],
        ]


def validate_filter_open_date(form, field) -> None:
    if not field.data:
        return

    try:
        datetime.strptime(field.data, "%d/%m/%Y")
    except ValueError as exc:
        raise ValidationError(
            "Please select a valid opening date.",
        ) from exc


class CheckboxSelectMultipleField(SelectMultipleField):
    option_widget = CheckboxInput()


class CafeFilterForm(FlaskForm):

    class Meta:
        csrf = False

    # --------------------------------------------------
    # Minimum rating
    # --------------------------------------------------

    rating = FloatField(
        "Minimum rating",
        default=0,
        validators=range_validators(
            min_value=0,
            max_value=5,
        ),
        render_kw=range_render_kw(
            min_value=0,
            max_value=5,
            step=0.5,
        ),
    )

    # --------------------------------------------------
    # Price
    # --------------------------------------------------

    coffee_price_min = DecimalField(
        "Minimum coffee price",
        places=2,
        default=PRICE_MIN,
        validators=range_validators(
            min_value=PRICE_MIN,
            max_value=PRICE_MAX,
        ),
        render_kw={
            **range_render_kw(
                min_value=PRICE_MIN,
                max_value=PRICE_MAX,
                step=PRICE_STEP,
            ),
            "inputmode": "decimal",
        },
    )

    coffee_price_max = DecimalField(
        "Maximum coffee price",
        places=2,
        default=PRICE_MAX,
        validators=range_validators(
            min_value=PRICE_MIN,
            max_value=PRICE_MAX,
        ),
        render_kw={
            **range_render_kw(
                min_value=PRICE_MIN,
                max_value=PRICE_MAX,
                step=PRICE_STEP,
            ),
            "inputmode": "decimal",
        },
    )

    # --------------------------------------------------
    # Seating
    # --------------------------------------------------

    seats = SelectField(
        "Seating Capacity",
        choices=SEATING_CHOICES,
        default="",
        validators=[Optional()],
        filters=[normalize_seating_value],
        validate_choice=True,
    )

    # --------------------------------------------------
    # Features
    # --------------------------------------------------

    features = CheckboxSelectMultipleField(
        "Features",
        choices=[],
        validators=[Optional()],
        validate_choice=True,
    )

    # --------------------------------------------------
    # Amenities
    # --------------------------------------------------

    amenities = CheckboxSelectMultipleField(
        "Amenities",
        choices=[],
        validators=[Optional()],
        validate_choice=True,
    )

    # --------------------------------------------------
    # Payment methods
    # --------------------------------------------------

    payments = CheckboxSelectMultipleField(
        "Payment",
        choices=[],
        validators=[Optional()],
        validate_choice=True,
    )

    # --------------------------------------------------
    # Opening hours
    # --------------------------------------------------

    open_now = BooleanField(
        "Open Now",
    )

    open_date = StringField(
        "Open Date",
        validators=[
            Optional(),
            validate_filter_open_date,
        ],
        filters=[strip_string],
        render_kw={
            "type": "text",
            "autocomplete": "off",
            "readonly": True,
            "placeholder": "Choose a date…",
            "data-bs-toggle": "datepicker",
        },
    )

    # --------------------------------------------------
    # Preserve existing search and page state
    # --------------------------------------------------

    filters_applied = HiddenField()

    sort_by = HiddenField()

    user_latitude = HiddenField()

    user_longitude = HiddenField()

    # --------------------------------------------------
    # Dynamic database choices
    # --------------------------------------------------

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        self.features.choices = self._get_attribute_choices(
            "feature",
        )

        self.amenities.choices = self._get_attribute_choices(
            "amenity",
        )

        self.payments.choices = self._get_attribute_choices(
            "payment",
        )

    @property
    def default_values(self) -> dict[str, str]:
        """Return the declared defaults for fields used in filter URLs."""
        field_names = (
            "sort_by",
            "rating",
            "coffee_price_min",
            "coffee_price_max",
        )

        defaults = {}

        for name in field_names:
            field = self._fields[name]
            value = field.default

            # WTForms permits callable defaults.
            if callable(value):
                value = value()

            defaults[name] = "" if value is None else str(value)

        return defaults

    @staticmethod
    def _get_attribute_choices(category: str) -> list[tuple[str, str]]:
        attributes = CafeAttribute.get_by_category(category)

        return [
            (attribute.slug, attribute.name)
            for attribute in sorted(
                attributes,
                key=lambda attribute: attribute.name.casefold(),
            )
        ]

    def validate(self, extra_validators=None):
        valid = super().validate(
            extra_validators=extra_validators,
        )

        minimum = self.coffee_price_min.data
        maximum = self.coffee_price_max.data

        if (
                minimum is not None
                and maximum is not None
                and maximum < minimum
        ):
            self.coffee_price_max.errors = [
                *self.coffee_price_max.errors,
                "Maximum coffee price must be greater than "
                "or equal to minimum coffee price.",
            ]
            valid = False

        return valid
