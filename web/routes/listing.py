import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    url_for,
)

from web.extensions import db, limiter
from web.forms import (
    CafeAddForm,
    CafeAddressForm,
    CafeEditForm,
    CafeReviewForm,
)
from web.models.cafe import Cafe, CafeAttribute, CafeOpeningHour, CafePhoto, CafeReview
from web.services.cloudinary_storage import (
    delete_image_file,
    upload_image_file,
    validate_image_file,
)
from web.services.database import commit_session
from web.services.geocoding import (
    AddressNotFound,
    GeocodingUnavailable,
    geocode_rough_address,
    get_directions_url,
    reverse_geocode,
)
from web.services.overview import sanitize_overview
from web.services.phone_number import format_phone_number
from web.services.timezone import get_timezone_from_coordinates

listing = Blueprint("listing", __name__)

MAX_TOTAL_CAFE_PHOTOS = 20
MAX_PHOTO_SIZE_BYTES = 5 * 1024 * 1024

_COORDINATE_PATTERN = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)\Z")
COORDINATE_PRECISION = Decimal("0.0000001")


def parse_coordinate(
        raw_value: str | None,
        *,
        minimum: Decimal,
        maximum: Decimal,
) -> Decimal:
    """Validate and normalise a coordinate to seven decimal places."""
    if not isinstance(raw_value, str):
        raise ValueError("Coordinate is missing.")

    raw_value = raw_value.strip()
    if (
            not raw_value
            or len(raw_value) > 32
            or not _COORDINATE_PATTERN.fullmatch(raw_value)
    ):
        raise ValueError("Invalid coordinate format.")

    try:
        value = Decimal(raw_value)
    except InvalidOperation as exc:
        raise ValueError("Invalid coordinate.") from exc

    if not value.is_finite():
        raise ValueError("Coordinate must be finite.")
    if not minimum <= value <= maximum:
        raise ValueError("Coordinate is outside its permitted range.")

    try:
        return value.quantize(
            COORDINATE_PRECISION,
            rounding=ROUND_HALF_UP,
        )
    except InvalidOperation as exc:
        raise ValueError("Unable to normalise coordinate.") from exc


def _get_listing_attributes() -> tuple[list, list, list, list]:
    """Return sorted attribute groups and the selected attribute objects."""
    feature_attributes = sorted(
        CafeAttribute.get_by_category("feature"),
        key=lambda attribute: attribute.name.casefold(),
    )
    amenity_attributes = sorted(
        CafeAttribute.get_by_category("amenity"),
        key=lambda attribute: attribute.name.casefold(),
    )
    payment_attributes = sorted(
        CafeAttribute.get_by_category("payment"),
        key=lambda attribute: attribute.name.casefold(),
    )

    all_attributes = (
            feature_attributes + amenity_attributes + payment_attributes
    )
    valid_slugs = {attribute.slug for attribute in all_attributes}

    if request.method == "POST":
        selected_slugs = list(dict.fromkeys(
            slug
            for slug in request.form.getlist("attribute_slugs")
            if slug in valid_slugs
        ))
    else:
        selected_slugs = []

    selected_slug_set = set(selected_slugs)
    selected_attributes = [
        attribute
        for attribute in all_attributes
        if attribute.slug in selected_slug_set
    ]

    return (
        feature_attributes,
        amenity_attributes,
        payment_attributes,
        selected_attributes,
    )


def _render_cafe_form(
        cafe: Cafe | None,
        form: CafeAddForm | CafeEditForm,
        address_form: CafeAddressForm,
):
    """Render the shared add/edit form and preserve submitted map state."""
    is_edit = cafe is not None

    if request.method == "POST":
        selected_address_query = (
            request.form.get("address_query", "").strip()[:300]
        )

        try:
            selected_latitude = parse_coordinate(
                request.form.get("latitude"),
                minimum=Decimal("-90"),
                maximum=Decimal("90"),
            )
            selected_longitude = parse_coordinate(
                request.form.get("longitude"),
                minimum=Decimal("-180"),
                maximum=Decimal("180"),
            )
        except ValueError:
            selected_latitude = None
            selected_longitude = None

        try:
            map_center_latitude = parse_coordinate(
                request.form.get("map_center_latitude"),
                minimum=Decimal("-90"),
                maximum=Decimal("90"),
            )
            map_center_longitude = parse_coordinate(
                request.form.get("map_center_longitude"),
                minimum=Decimal("-180"),
                maximum=Decimal("180"),
            )
        except ValueError:
            map_center_latitude = selected_latitude
            map_center_longitude = selected_longitude

        zoom_value = request.form.get("map_zoom", "")
        if re.fullmatch(r"\d{1,2}", zoom_value):
            map_zoom = int(zoom_value)
            if not 0 <= map_zoom <= 19:
                map_zoom = 18
        else:
            map_zoom = 18

    else:
        selected_address_query = ""
        selected_latitude = cafe.latitude if cafe else None
        selected_longitude = cafe.longitude if cafe else None
        map_center_latitude = selected_latitude
        map_center_longitude = selected_longitude
        map_zoom = 18

    # Never restore a viewport without a valid marker position.
    if selected_latitude is None or selected_longitude is None:
        map_center_latitude = None
        map_center_longitude = None
    elif map_center_latitude is None or map_center_longitude is None:
        map_center_latitude = selected_latitude
        map_center_longitude = selected_longitude

    (
        feature_attributes,
        amenity_attributes,
        payment_attributes,
        selected_attributes,
    ) = _get_listing_attributes()

    if request.method != "POST" and cafe is not None:
        selected_attributes = list(cafe.attributes)

    selected_attribute_slugs = [
        attribute.slug for attribute in selected_attributes
    ]

    return render_template(
        "./listing/form.html",
        cafe=cafe,
        is_edit=is_edit,
        cafe_form=form,
        address_form=address_form,
        form_action=(
            url_for("listing.edit", cafe_id=cafe.id)
            if is_edit
            else url_for("listing.add")
        ),
        website_title=cafe.name if is_edit else "Add Café Listing",
        overview_html=sanitize_overview(form.overview.data),
        feature_attributes=feature_attributes,
        amenity_attributes=amenity_attributes,
        payment_attributes=payment_attributes,
        selected_attribute_slugs=selected_attribute_slugs,
        selected_attributes=selected_attributes,
        selected_address_query=selected_address_query,
        selected_latitude=selected_latitude,
        selected_longitude=selected_longitude,
        map_center_latitude=map_center_latitude,
        map_center_longitude=map_center_longitude,
        map_zoom=map_zoom,
        existing_photo_count=len(cafe.photos) if cafe else 0,
    )


def _get_selected_attributes() -> list[CafeAttribute] | None:
    """Resolve submitted slugs; return None if any submitted slug is invalid."""
    slugs = list(dict.fromkeys(
        slug for slug in request.form.getlist("attribute_slugs") if slug
    ))
    if not slugs:
        return []

    attributes = db.session.scalars(
        db.select(CafeAttribute).where(CafeAttribute.slug.in_(slugs))
    ).all()
    by_slug = {attribute.slug: attribute for attribute in attributes}

    if len(by_slug) != len(slugs):
        return None

    # Preserve the order in which the user selected the attributes.
    return [by_slug[slug] for slug in slugs]


def _get_gallery_changes(
        cafe: Cafe | None,
        photo_files: list,
) -> tuple[list[CafePhoto], set[int], str | None]:
    """Validate gallery removals and the resulting gallery size."""
    raw_remove_ids = request.form.getlist("remove_photo_ids")
    try:
        remove_photo_ids = {int(photo_id) for photo_id in raw_remove_ids}
    except (TypeError, ValueError):
        return [], set(), "Invalid photo selection."

    existing_photos = {
        photo.id: photo for photo in cafe.photos
    } if cafe is not None else {}

    if not remove_photo_ids.issubset(existing_photos.keys()):
        return [], set(), "Invalid photo selection."

    photos_to_remove = [
        existing_photos[photo_id] for photo_id in remove_photo_ids
    ]

    final_count = (
            len(existing_photos) - len(remove_photo_ids) + len(photo_files)
    )
    if final_count > MAX_TOTAL_CAFE_PHOTOS:
        return [], set(), (
            f"A café can have a maximum of {MAX_TOTAL_CAFE_PHOTOS} photos. "
            "Remove some existing photos before adding more."
        )

    return photos_to_remove, remove_photo_ids, None


def _validate_photo_file(photo_file) -> str | None:
    """Validate both the byte size and actual image contents of a gallery file."""
    try:
        photo_file.stream.seek(0, 2)
        photo_size = photo_file.stream.tell()
    except (OSError, ValueError):
        return f"{photo_file.filename} could not be read."
    finally:
        try:
            photo_file.stream.seek(0)
        except (OSError, ValueError):
            pass

    if not 0 < photo_size <= MAX_PHOTO_SIZE_BYTES:
        return f"{photo_file.filename} must be 5 MB or smaller."

    image_error = validate_image_file(photo_file)
    if image_error:
        return f"{photo_file.filename}: {image_error}"
    return None


def _get_verified_address() -> tuple[Decimal, Decimal, dict] | None:
    """Validate selected coordinates and reverse-geocode the marker."""
    try:
        latitude = parse_coordinate(
            request.form.get("latitude"),
            minimum=Decimal("-90"),
            maximum=Decimal("90"),
        )
        longitude = parse_coordinate(
            request.form.get("longitude"),
            minimum=Decimal("-180"),
            maximum=Decimal("180"),
        )
    except ValueError:
        flash("Please select a valid café location on the map.", "errors")
        return None

    try:
        address = reverse_geocode(
            latitude=latitude,
            longitude=longitude,
        )
    except AddressNotFound as exc:
        flash(str(exc), "errors")
        return None
    except GeocodingUnavailable:
        flash(
            "The address verification service is temporarily unavailable.",
            "errors",
        )
        return None

    return latitude, longitude, address


def _cleanup_uploaded_assets(assets: list[dict], *, context: str) -> None:
    """Remove assets uploaded by a request that did not commit."""
    for asset in assets:
        cleanup_error = delete_image_file(asset.get("public_id"))
        if cleanup_error:
            current_app.logger.error(
                "[%s] Failed to remove uncommitted image: %s",
                context,
                cleanup_error,
            )


def _upload_cafe_images(
        image_file,
        photo_files: list,
) -> tuple[dict | None, list[CafePhoto], list[dict], str | None]:
    """Upload the cover and gallery images, cleaning up partial uploads on errors."""
    uploaded_image = None
    uploaded_assets: list[dict] = []
    photo_records: list[CafePhoto] = []

    if image_file is not None:
        uploaded_image, upload_error = upload_image_file(image_file)
        if upload_error:
            return None, [], [], upload_error
        uploaded_assets.append(uploaded_image)

    for index, photo_file in enumerate(photo_files, start=1):
        uploaded_photo, upload_error = upload_image_file(photo_file)
        if upload_error:
            _cleanup_uploaded_assets(
                uploaded_assets,
                context="Photo cleanup",
            )
            return (
                None,
                [],
                [],
                f"Gallery photo {index} could not be uploaded: {upload_error}",
            )

        uploaded_assets.append(uploaded_photo)
        photo_records.append(
            CafePhoto(
                img_url=uploaded_photo["secure_url"],
                img_public_id=uploaded_photo["public_id"],
                img_asset_id=uploaded_photo["asset_id"],
            )
        )

    return uploaded_image, photo_records, uploaded_assets, None


def _apply_opening_hours(
        cafe: Cafe,
        form: CafeAddForm | CafeEditForm,
        *,
        is_new: bool,
) -> bool:
    """Create or update weekly opening hours; leave them untouched when manually closed."""
    if form.is_manually_closed.data:
        return False

    existing_by_weekday = {
        hour.weekday: hour for hour in cafe.opening_hours
    } if not is_new else {}
    changed = False

    for weekday, entry in enumerate(form.opening_hours.entries):
        day_form = entry.form
        opens_at = None if day_form.is_closed.data else day_form.opens_at.data
        closes_at = None if day_form.is_closed.data else day_form.closes_at.data

        existing = existing_by_weekday.get(weekday)
        if existing is None:
            cafe.opening_hours.append(
                CafeOpeningHour(
                    weekday=weekday,
                    opens_at=opens_at,
                    closes_at=closes_at,
                )
            )
            changed = True
        elif (
                existing.opens_at != opens_at
                or existing.closes_at != closes_at
        ):
            existing.opens_at = opens_at
            existing.closes_at = closes_at
            changed = True

    return changed


def _save_cafe(
        cafe: Cafe | None,
        form: CafeAddForm | CafeEditForm,
        address_form: CafeAddressForm,
):
    """Shared create/update pipeline for café data, hours and Cloudinary images."""
    is_new = cafe is None
    target = cafe if cafe is not None else Cafe()

    def render_error(message: str):
        flash(message, "errors")
        return _render_cafe_form(None if is_new else target, form, address_form)

    # 1. Resolve attributes and reject forged/unknown slugs.
    selected_attributes = _get_selected_attributes()
    if selected_attributes is None:
        return render_error("Please choose valid café attributes.")

    current_attribute_ids = {item.id for item in target.attributes} if not is_new else set()
    selected_attribute_ids = {item.id for item in selected_attributes}
    attributes_changed = is_new or current_attribute_ids != selected_attribute_ids

    # 2. Validate the cover-image source.
    image_file = form.image.data
    has_upload = bool(image_file and image_file.filename)
    image_url = (form.image_url.data or "").strip()

    if has_upload and image_url:
        return render_error(
            "Please upload an image or enter an image URL, not both."
        )
    if is_new and not has_upload and not image_url:
        return render_error("Please upload a cover image or provide an image URL.")
    if has_upload:
        image_error = validate_image_file(image_file)
        if image_error:
            return render_error(image_error)

    # 3. Validate gallery additions and removals.
    photo_files = [
        photo
        for photo in request.files.getlist("photos")
        if photo and photo.filename
    ]
    photos_to_remove, _remove_ids, gallery_error = _get_gallery_changes(
        cafe,
        photo_files,
    )
    if gallery_error:
        return render_error(gallery_error)

    for photo_file in photo_files:
        photo_error = _validate_photo_file(photo_file)
        if photo_error:
            return render_error(photo_error)

    # 4. Validate the marker and verify its address before uploading anything.
    verified_location = _get_verified_address()
    if verified_location is None:
        return _render_cafe_form(
            None if is_new else target,
            form,
            address_form,
        )
    latitude, longitude, address = verified_location

    # 5. Upload images only after all request validation has passed.
    uploaded_image, uploaded_photo_records, uploaded_assets, upload_error = (
        _upload_cafe_images(
            image_file if has_upload else None,
            photo_files,
        )
    )
    if upload_error:
        return render_error(upload_error)

    old_public_id = target.img_public_id if not is_new else None

    # 6. Build updates for fields shared by create and edit.
    updates = {
        "name": (form.name.data or "").strip(),
        "description": (form.description.data or "").strip() or None,
        "overview": sanitize_overview(form.overview.data),
        # The existing model column is String(250); persist the slider's integer as text.
        "seats": form.seats.data,
        # Keep the currency with the amount because the model has no currency column.
        "coffee_price": (form.coffee_price.data or "").strip() or None,
        "phone_number": (form.phone_number.data or "").strip() or None,
        "address_line_1": address["address_line_1"],
        "address_line_2": address["address_line_2"],
        "location": address["location"],
        "postal_code": address["postal_code"],
        "city": address["city"],
        "country": address["country"],
        "latitude": latitude,
        "longitude": longitude,
        "timezone": (form.timezone.data or "").strip() or None,
        "is_manually_closed": form.is_manually_closed.data,
        "manual_closed_message": (
            form.manual_closed_message.data
            if form.is_manually_closed.data
            else None
        ),
        "location_provider": address["provider"],
        "location_provider_id": address["provider_id"],
    }

    # A new café must receive a cover URL. An edit keeps the old one unless
    # the user selected a new upload or supplied a replacement URL.
    if uploaded_image:
        updates.update({
            "img_url": uploaded_image["secure_url"],
            "img_public_id": uploaded_image["public_id"],
            "img_asset_id": uploaded_image["asset_id"],
        })
    elif image_url:
        updates.update({
            "img_url": image_url,
            "img_public_id": None,
            "img_asset_id": None,
        })

    # 7. Apply opening hours and gallery mutations.
    opening_hours_changed = _apply_opening_hours(
        target,
        form,
        is_new=is_new,
    )

    for photo in uploaded_photo_records:
        target.photos.append(photo)

    for photo in photos_to_remove:
        db.session.delete(photo)

    gallery_changed = bool(uploaded_photo_records or photos_to_remove)
    removed_photo_public_ids = [
        photo.img_public_id
        for photo in photos_to_remove
        if photo.img_public_id
    ]

    # 8. Assign only changed scalar values for edits. New objects get all values.
    if is_new:
        for key, value in updates.items():
            setattr(target, key, value)
        changed = updates
    else:
        changed = {
            key: value
            for key, value in updates.items()
            if getattr(target, key) != value
        }
        for key, value in changed.items():
            setattr(target, key, value)

    if attributes_changed:
        target.attributes = selected_attributes

    needs_commit = bool(
        is_new
        or changed
        or attributes_changed
        or opening_hours_changed
        or gallery_changed
    )

    # 9. Commit. Uploaded assets are rolled back in Cloudinary if DB saving fails.
    if needs_commit:
        action = "add" if is_new else "update"
        saved = commit_session(
            success_message=(
                "Cafe added successfully!"
                if is_new
                else "Cafe updated successfully!"
            ),
            error_message=(
                "Unable to add the cafe. Please try again."
                if is_new
                else "Unable to update the cafe. Please try again."
            ),
            integrity_error_message=(
                "The submitted cafe information conflicts with existing data."
            ),
            debug_message=f"Failed to {action} café.",
            integrity_debug_message=f"Integrity violation while trying to {action} café.",
        )

        if not saved:
            _cleanup_uploaded_assets(
                uploaded_assets,
                context="Image cleanup",
            )
            return _render_cafe_form(
                None if is_new else target,
                form,
                address_form,
            )

    # 10. Delete removed/replaced Cloudinary assets only after the DB commit.
    for public_id in removed_photo_public_ids:
        cleanup_error = delete_image_file(public_id)
        if cleanup_error:
            current_app.logger.warning(
                "[Photo cleanup] Database removal succeeded, "
                "but Cloudinary deletion failed: %s",
                cleanup_error,
            )
            flash(
                "Some removed photos could not be deleted from image storage.",
                "warning",
            )

    new_public_id = (
        uploaded_image["public_id"]
        if uploaded_image
        else None if image_url else old_public_id
    )
    if old_public_id and old_public_id != new_public_id:
        cleanup_error = delete_image_file(old_public_id)
        if cleanup_error:
            current_app.logger.warning(
                "[Image cleanup] Café was saved, but the previous image "
                "could not be deleted: %s",
                cleanup_error,
            )
            flash(
                "Your café was saved, but the previous cover image "
                "could not be removed from storage.",
                "warning",
            )

    return redirect(
        url_for("listing.view", cafe_id=target.id),
        303,
    )


def _handle_cafe_form(
        cafe: Cafe | None,
        form: CafeAddForm | CafeEditForm,
):
    """Dispatch a valid form to the shared save pipeline; otherwise render it."""
    address_form = CafeAddressForm()
    if form.validate_on_submit():
        return _save_cafe(cafe, form, address_form)
    return _render_cafe_form(cafe, form, address_form)


@listing.route("/listing/address-preview", methods=["POST"])
@limiter.limit("10 per minute", methods=["POST"])
def address_preview():
    form = CafeAddressForm()
    if not form.validate_on_submit():
        return jsonify({
            "errors": "Please enter a valid address.",
            "errors": form.errors,
        }), 400

    try:
        location = geocode_rough_address(form.address.data)
    except AddressNotFound as exc:
        return jsonify({"errors": str(exc)}), 404
    except GeocodingUnavailable:
        return jsonify({
            "errors": "The location service is unavailable."
        }), 503

    return jsonify(location)


@listing.route("/listing/timezone-preview", methods=["POST"])
@limiter.limit("30 per minute", methods=["POST"])
def timezone_preview():
    """Determine the time zone for the submitted coordinates."""
    try:
        latitude = parse_coordinate(
            request.form.get("latitude"),
            minimum=Decimal("-90"),
            maximum=Decimal("90"),
        )
        longitude = parse_coordinate(
            request.form.get("longitude"),
            minimum=Decimal("-180"),
            maximum=Decimal("180"),
        )
    except ValueError:
        return jsonify({
            "errors": "Please provide valid coordinates."
        }), 400

    timezone_name = get_timezone_from_coordinates(
        latitude=float(latitude),
        longitude=float(longitude),
    )
    if timezone_name is None:
        return jsonify({
            "errors": "Could not determine the time zone for this location."
        }), 422

    return jsonify({"timezone": timezone_name})


@listing.route("/listing/add", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def add():
    return _handle_cafe_form(
        cafe=None,
        form=CafeAddForm(),
    )


@listing.route("/listing/<int:cafe_id>/edit", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def edit(cafe_id: int):
    cafe = db.session.get(Cafe, cafe_id)
    if cafe is None:
        flash("Cafe not found.", "errors")
        return redirect(url_for("main.home"))

    return _handle_cafe_form(
        cafe=cafe,
        form=CafeEditForm(obj=cafe),
    )


@listing.route("/listing/<int:cafe_id>", methods=["GET", "POST"])
@limiter.limit("5 per minute", methods=["POST"])
def view(cafe_id: int):
    cafe = db.session.get(Cafe, cafe_id)

    if cafe is None:
        flash("Cafe not found.", "errors")
        return redirect(url_for("main.home"))

    overview_html = sanitize_overview(cafe.overview)
    phone_number = (
        format_phone_number(cafe.phone_number)
        if cafe.phone_number is not None
        else None
    )

    address = {
        "line1": (
            f"{cafe.address_line_1}"
            + (
                f", {cafe.address_line_2}"
                if cafe.address_line_2 is not None
                else ""
            )
            if cafe.location_provider is not None
            else "No Address"
        ),
        "line2": (
            f"{cafe.postal_code} {cafe.city}, {cafe.country}"
            if cafe.location_provider is not None
            else ""
        ),
        "directions": (
            get_directions_url(cafe.latitude, cafe.longitude)
            if cafe.location_provider is not None
            else "#"
        ),
    }

    form = CafeReviewForm()
    if form.validate_on_submit():
        review = CafeReview(
            name=form.name.data,
            body=form.body.data,
            rating=form.rating.data,
        )
        cafe.add_review(review)

        if not commit_session(
                success_message="Your review has been posted!",
                error_message="Unable to post your review. Please try again.",
                integrity_error_message=(
                        "Unable to post your review because the submitted information "
                        "conflicts with database constraints."
                ),
                debug_message=f"Failed to save review for cafe {cafe_id}.",
                integrity_debug_message=(
                        f"Integrity violation saving review for cafe {cafe_id}."
                ),
        ):
            return render_template(
                "./listing/view.html",
                cafe=cafe,
                form=form,
                website_title=cafe.name,
            )

        return redirect(
            url_for("listing.view", cafe_id=cafe_id),
            303,
        )

    today_weekday = None
    if cafe.timezone:
        try:
            today_weekday = datetime.now(ZoneInfo(cafe.timezone)).weekday()
        except (ZoneInfoNotFoundError, ValueError):
            pass

    return render_template(
        "./listing/view.html",
        cafe=cafe,
        form=form,
        overview_html=overview_html,
        phone_number=phone_number,
        address=address,
        today_weekday=today_weekday,
        website_title=cafe.name,
    )


@listing.route("/listing/example")
def example():
    return render_template("./listing/example.html")
