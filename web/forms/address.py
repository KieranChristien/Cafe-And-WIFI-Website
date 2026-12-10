from flask_wtf import FlaskForm
from wtforms.fields.simple import StringField, SubmitField

from web.forms.helpers.common import strip_string
from web.forms.helpers.strings import string_render_kw, string_validators


# ------------------------------------------------------------------------------------------------------
# FORMS
# ------------------------------------------------------------------------------------------------------

class CafeAddressForm(FlaskForm):
    address = StringField(
        "Find the café's location",
        validators=string_validators(
            min_len=3,
            max_len=300,
            required=True,
        ),
        render_kw=string_render_kw(
            min_len=3,
            max_len=300,
            required=True,
            autocomplete=[
                "street-address"
            ],
        ),
        filters=[strip_string],
    )

    submit = SubmitField("Search")
