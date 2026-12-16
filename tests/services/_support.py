from web.models.cafe import Cafe, CafeOpeningHour
from web.extensions import db


def make_schedule_cafe(
    *,
    timezone,
    hours,
    is_manually_closed=False,
):
    """Build an unsaved/flushable café and attach weekday schedules."""
    cafe = Cafe(
        name="Hours Test Café",
        img_url="https://example.test/cafe.jpg",
        location="London",
        seats="10-20",
        timezone=timezone,
        is_manually_closed=is_manually_closed,
    )

    db.session.add(cafe)
    db.session.flush()

    for weekday, opens_at, closes_at in hours:
        cafe.opening_hours.append(
            CafeOpeningHour(
                weekday=weekday,
                opens_at=opens_at,
                closes_at=closes_at,
            ),
        )

    db.session.flush()

    return cafe
