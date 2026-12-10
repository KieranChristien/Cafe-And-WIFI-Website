from flask_wtf import FlaskForm
from wtforms import (
    IntegerField,
)
from wtforms.fields.simple import StringField, TextAreaField, SubmitField

from web.forms.helpers.common import strip_string
from web.forms.helpers.numbers import range_render_kw, range_validators
from web.forms.helpers.strings import string_render_kw, string_validators


# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

# Create a form to submit café reviews
class CafeReviewForm(FlaskForm):
    name = StringField(
        "Name",
        validators=string_validators(
            max_len=50,
            required=True,
            required_message="Please enter your name."
        ),
        render_kw=string_render_kw(
            max_len=50, required=True,
            required_message="Please enter your name.",
            autocomplete=[
                "name"
            ]),
        filters=[strip_string],
    )

    rating = IntegerField(
        "Rating",
        default=5,
        validators=range_validators(
            min_value=1,
            max_value=5,
            required=True,
            required_message="Please rate the café.",
        ),
        render_kw=range_render_kw(
            min_value=1,
            max_value=5,
            step=1,
            required=True,
            required_message="Please rate the café.",
        ),
    )

    body = TextAreaField(
        "Your review",
        validators=string_validators(
            max_len=500,
            required=True,
            required_message="Tell people what it's like."
        ),
        render_kw=string_render_kw(
            max_len=500,
            required=True,
            required_message="Tell people what it's like."
        ),
        filters=[strip_string],
    )

    submit = SubmitField("Post review")
