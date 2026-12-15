import math
from datetime import datetime
from typing import Literal, cast

from flask import Blueprint, jsonify, render_template, request, url_for, abort
from sqlalchemy import func

from web.extensions import db, limiter
from web.forms import CafeSearchForm
from web.forms.cafe import CafeFilterForm, PRICE_MIN, PRICE_MAX
from web.forms.helpers.strings import escape_like
from web.models.cafe import (
    Cafe,
    filter_by_attribute,
    get_attributes_from_slugs,
    get_review_stats,
    join_review_stats,
    filter_open_now,
    filter_open_on_date,
)

main = Blueprint('main', __name__)

SortTypes = Literal[
    "top-rated",
    "most-reviewed",
    "nearest",
    "recently-added",
]

SORT_LABELS = {
    "top-rated": "Top rated",
    "most-reviewed": "Most reviewed",
    "nearest": "Nearest",
    "recently-added": "Recently added",
}


def _apply_sort(
    stmt,
    sort_by: SortTypes,
    user_coordinates: tuple[float, float] | None = None,
):
    stmt = stmt.order_by(None)

    if bool(sort_by == "recently-added"):
        return stmt.order_by(Cafe.id.desc())

    stmt, average_rating, review_count = join_review_stats(stmt)

    if bool(sort_by == "top-rated"):
        return stmt.order_by(
            average_rating.desc(),
            review_count.desc(),
            Cafe.id.asc(),
        )
    elif bool(sort_by == "most-reviewed"):
        return stmt.order_by(
            review_count.desc(),
            average_rating.desc(),
            Cafe.id.asc(),
        )
    elif bool(sort_by == "nearest"):
        if user_coordinates is None:
            return stmt.order_by(Cafe.id.asc())

        user_latitude, user_longitude = user_coordinates

        longitude_scale = math.cos(
            math.radians(user_latitude),
        )

        latitude_delta = Cafe.latitude - user_latitude

        longitude_delta = (
                                  Cafe.longitude - user_longitude
                          ) * longitude_scale

        distance_squared = (
            latitude_delta * latitude_delta
            + longitude_delta * longitude_delta
        )

        return stmt.order_by(
            Cafe.latitude.is_(None).asc(),
            distance_squared.asc(),
            Cafe.id.asc(),
        )

    return stmt.order_by(Cafe.id.asc())


def _get_filtered_cafes(filters: dict):
    stmt = db.select(Cafe)

    # Search by café name.
    if filters["name"]:
        escaped_name = escape_like(filters["name"])

        stmt = stmt.where(
            Cafe.name.ilike(
                f"%{escaped_name}%",
                escape="\\",
            ),
        )

    # Filter by location.
    if filters["location"]:
        stmt = stmt.where(
            func.trim(Cafe.location) == filters["location"],
        )

    # Every selected attribute must match.
    stmt = filter_by_attribute(
        stmt, filters['amenity_slugs'], 'amenity',
    )
    stmt = filter_by_attribute(
        stmt, filters['payment_slugs'], 'payment',
    )
    stmt = filter_by_attribute(
        stmt, filters['feature_slugs'], 'feature',
    )

    rating = filters['rating']

    if rating is not None:
        stmt, average_rating, _ = join_review_stats(stmt)
        stmt = stmt.where(average_rating >= rating)

    # Filter by coffee price.
    price_min = filters["coffee_price_min"]
    price_max = filters["coffee_price_max"]

    if price_min is not None and price_min > PRICE_MIN:
        stmt = stmt.where(
            Cafe.coffee_price >= price_min,
        )

    if price_max is not None and price_max < PRICE_MAX:
        stmt = stmt.where(
            Cafe.coffee_price <= price_max,
        )

    if filters["seats"]:
        stmt = stmt.where(
            func.trim(Cafe.seats) == filters["seats"],
        )

    open_now = filters['open_now']

    if open_now:
        stmt = filter_open_now(stmt)

    elif not open_now and filters['parsed_open_date'] is not None:
        stmt = filter_open_on_date(
            stmt, filters['parsed_open_date'],
        )

    return stmt


def _get_filters(
    filter_form: CafeFilterForm | None = None,
    search_form: CafeSearchForm | None = None,
) -> dict:
    if search_form is None:
        search_form = CafeSearchForm(
            formdata=request.args,
        )

    if filter_form is None:
        filter_form = CafeFilterForm(
            formdata=request.args,
        )

    if not search_form.validate():
        abort(400, description="Invalid search parameters.")

    if not filter_form.validate():
        abort(400, description="Invalid filter parameters.")

    amenity_slugs = filter_form.amenities.data or []
    payment_slugs = filter_form.payments.data or []
    feature_slugs = filter_form.features.data or []

    open_date: str | None = filter_form.open_date.data or None

    parsed_open_date = (
        datetime.strptime(open_date, "%d/%m/%Y").date()
        if open_date is not None else None
    )

    rating = filter_form.rating.data

    if rating is not None and rating <= 0:
        rating = None

    return {
        # Search form.
        "name": search_form.name.data or "",
        "location": search_form.location.data or "",

        # Filter state.
        "applied": filter_form.filters_applied.data in {
            "1", "true", "yes", "on",
        },

        # Resolved attributes for displaying selected filters.
        "amenities": get_attributes_from_slugs(
            "amenity", amenity_slugs,
        ),
        "payments": get_attributes_from_slugs(
            "payment", payment_slugs,
        ),
        "features": get_attributes_from_slugs(
            "feature", feature_slugs,
        ),

        # Raw slugs for database filtering.
        "amenity_slugs": amenity_slugs,
        "payment_slugs": payment_slugs,
        "feature_slugs": feature_slugs,

        # Other filters.
        "rating": rating,
        "coffee_price_min": filter_form.coffee_price_min.data,
        "coffee_price_max": filter_form.coffee_price_max.data,
        "seats": filter_form.seats.data or "",

        "open_date": open_date,
        "parsed_open_date": parsed_open_date,
        "open_now": filter_form.open_now.data,
    }


def _get_sort_by() -> SortTypes:
    value = request.args.get("sort_by", "top-rated")

    if value not in SORT_LABELS:
        return "top-rated"

    return cast(SortTypes, value)


def _get_user_coordinates() -> tuple[float, float] | None:
    latitude = request.args.get("user_latitude", type=float)
    longitude = request.args.get("user_longitude", type=float)

    if latitude is None or longitude is None:
        return None

    if not (
            math.isfinite(latitude)
            and math.isfinite(longitude)
            and -90 <= latitude <= 90
            and -180 <= longitude <= 180
    ):
        return None

    return latitude, longitude


@main.route('/')
def home():
    search_form = CafeSearchForm(
        formdata=request.args,
    )

    filter_form = CafeFilterForm(
        formdata=request.args,
    )

    page = request.args.get('page', 1, type=int)
    per_page = 4

    sort_by = _get_sort_by()
    user_coordinates = _get_user_coordinates()

    filters = _get_filters(
        filter_form=filter_form,
        search_form=search_form,
    )

    stmt = _get_filtered_cafes(filters)
    stmt = _apply_sort(
        stmt,
        sort_by,
        user_coordinates,
    )

    pagination = db.paginate(
        stmt,
        page=page,
        per_page=per_page,
        error_out=False,
    )

    review_stats = get_review_stats(
        [cafe.id for cafe in pagination.items],
    )

    cafes = []

    for cafe in pagination.items:
        average_rating, review_count = review_stats.get(
            cafe.id,
            (None, 0),
        )

        cafes.append({
            "cafe": cafe,
            "average_rating": average_rating,
            "review_count": review_count,
        })

    # Build map locations from the current page only.
    map_locations = []

    for item in cafes:
        cafe = item["cafe"]

        if cafe.latitude is None or cafe.longitude is None:
            continue

        latitude = float(cafe.latitude)
        longitude = float(cafe.longitude)

        # Exclude invalid or non-finite coordinates.
        if not (
                math.isfinite(latitude)
                and math.isfinite(longitude)
                and -90 <= latitude <= 90
                and -180 <= longitude <= 180
        ):
            continue

        map_locations.append({
            "id": cafe.id,
            "name": cafe.name,
            "latitude": latitude,
            "longitude": longitude,
        })

    return render_template(
        "index.html",
        total_cafes=Cafe.get_total_count(),
        cafes=cafes,
        map_locations=map_locations,
        pagination=pagination,
        search_form=search_form,
        filter_form=filter_form,
        filters=filters,
    )


@main.route('/cafes/count')
@limiter.limit("120 per minute; 1000 per hour")
def cafe_count():
    search_form = CafeSearchForm(
        formdata=request.args,
    )

    filter_form = CafeFilterForm(
        formdata=request.args,
    )

    filters = _get_filters(
        filter_form=filter_form,
        search_form=search_form,
    )

    stmt = _get_filtered_cafes(filters)

    count = db.session.scalar(
        db.select(db.func.count()).select_from(stmt.subquery()),
    )

    return jsonify({'count': count})
