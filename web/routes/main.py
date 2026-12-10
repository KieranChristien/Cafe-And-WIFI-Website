import math
from datetime import datetime
from typing import Literal, cast

from flask import Blueprint, jsonify, render_template, request, url_for, abort

from web.extensions import db, limiter
from web.models.cafe import (
    Cafe,
    CafeAttribute,
    filter_by_attribute,
    get_attributes_from_slugs,
    get_review_stats,
    join_review_stats,
    filter_open_now,
    filter_open_on_date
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
            math.radians(user_latitude)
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

    # Every selected attribute must match.
    stmt = filter_by_attribute(
        stmt, filters['amenity_slugs'], 'amenity'
    )
    stmt = filter_by_attribute(
        stmt, filters['payment_slugs'], 'payment'
    )
    stmt = filter_by_attribute(
        stmt, filters['feature_slugs'], 'feature'
    )

    rating = filters['rating']

    if rating is not None:
        stmt, average_rating, _ = join_review_stats(stmt)
        stmt = stmt.where(average_rating >= rating)

    open_now = filters['open_now']

    if open_now:
        stmt = filter_open_now(stmt)

    elif not open_now and filters['parsed_open_date'] is not None:
        stmt = filter_open_on_date(
            stmt, filters['parsed_open_date']
        )

    return stmt


def _get_filters() -> dict:
    amenity_slugs = request.args.getlist('amenities')
    payment_slugs = request.args.getlist('payments')
    feature_slugs = request.args.getlist('features')

    open_date = request.args.get('open_date', '').strip()

    try:
        parsed_open_date = (
            datetime.strptime(open_date, "%d/%m/%Y").date()
            if open_date else None
        )
    except ValueError:
        abort(400, description="Invalid date format. Expected DD/MM/YYYY.")

    return {
        "applied": request.args.get('filters_applied', '').lower() in {'1', 'true', 'yes', 'on'},

        # Resolved attributes for displaying selected filters.
        "amenities": get_attributes_from_slugs('amenity', amenity_slugs),
        "payments": get_attributes_from_slugs('payment', payment_slugs),
        "features": get_attributes_from_slugs('feature', feature_slugs),

        # Raw slugs for database filtering.
        "amenity_slugs": amenity_slugs,
        "payment_slugs": payment_slugs,
        "feature_slugs": feature_slugs,

        "prices": request.args.getlist('price'),

        "rating": rating if (
                (rating := request.args.get('rating', type=float)) is not None
                and 0 < rating <= 5
        ) else None,

        "open_date": open_date,
        "parsed_open_date": parsed_open_date,

        "open_now": request.args.get('open_now', '').lower() in {'1', 'true', 'yes', 'on'},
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


def _pagination_url(page):
    args = request.args.to_dict(flat=False)
    args['page'] = page
    return url_for('main.home', **args)


def _remove_filter_url(param, value=None):
    args = request.args.to_dict(flat=False)

    if value is None:
        # Remove the entire parameter, e.g. rating.
        args.pop(param, None)
    else:
        # Remove only the matching value, e.g. one amenity.
        remaining = [
            item for item in args.get(param, [])
            if item != value
        ]

        if remaining:
            args[param] = remaining
        else:
            args.pop(param, None)

    # Return to the first page after changing filters.
    args.pop('page', None)

    return url_for('main.home', **args)


def _sort_by_url(sort_by: SortTypes | None = None):
    args = request.args.to_dict(flat=False)

    args['sort_by'] = [sort_by or 'top-rated']

    # Return to the first page after changing filters.
    args.pop('page', None)

    return url_for('main.home', **args)


@main.route('/')
def home():
    page = request.args.get('page', 1, type=int)
    per_page = 4

    sort_by = _get_sort_by()
    user_coordinates = _get_user_coordinates()

    filters = _get_filters()

    stmt = _get_filtered_cafes(filters)
    stmt = _apply_sort(
        stmt,
        sort_by,
        user_coordinates
    )

    pagination = db.paginate(
        stmt,
        page=page,
        per_page=per_page,
        error_out=False
    )

    review_stats = get_review_stats(
        [cafe.id for cafe in pagination.items]
    )

    cafes = []

    for cafe in pagination.items:
        average_rating, review_count = review_stats.get(
            cafe.id,
            (None, 0)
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

    cafe_amenities = CafeAttribute.get_by_category("amenity")
    cafe_payments = CafeAttribute.get_by_category("payment")
    cafe_features = CafeAttribute.get_by_category("feature")

    feature_options = [
        {
            "name": feature.name,
            "slug": feature.slug,
        }
        for feature in cafe_features
    ]

    return render_template(
        "index.html",
        total_cafes=Cafe.get_total_count(),
        cafes=cafes,
        map_locations=map_locations,
        user_coordinates=user_coordinates,
        pagination=pagination,
        pagination_url=_pagination_url,
        remove_filter_url=_remove_filter_url,
        sort_by_url=_sort_by_url,
        sort_by=sort_by,
        sort_label=SORT_LABELS[sort_by],
        cafe_amenities=cafe_amenities,
        cafe_features=cafe_features,
        cafe_payments=cafe_payments,
        feature_options=feature_options,
        filters=filters,
    )


@main.route('/cafes/count')
@limiter.limit("120 per minute; 1000 per hour")
def cafe_count():
    stmt = _get_filtered_cafes(_get_filters())

    count = db.session.scalar(
        db.select(db.func.count()).select_from(stmt.subquery())
    )

    return jsonify({'count': count})
