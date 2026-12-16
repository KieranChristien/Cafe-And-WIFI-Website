from datetime import datetime, time, timezone
from zoneinfo import ZoneInfo

import pytest

from web.services.clock import get_current_time, get_local_time
from web.services.opening_hours import (
    get_next_closing_time,
    get_next_opening_time,
    get_operating_status,
    get_operating_status_on_date,
)
from ._support import make_schedule_cafe


def test_get_current_time_returns_aware_utc_datetime():
    value = get_current_time()

    assert value.tzinfo is not None
    assert value.utcoffset().total_seconds() == 0


def test_get_local_time_converts_utc_to_south_african_time():
    current = datetime(
        2024,
        1,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    local = get_local_time(
        current,
        "Africa/Johannesburg",
    )

    assert local is not None
    assert local.hour == 14
    assert local.tzinfo == ZoneInfo("Africa/Johannesburg")


@pytest.mark.parametrize(
    "timezone_name",
    [None, "", "Invalid/Timezone"],
)
def test_get_local_time_returns_none_for_missing_or_invalid_zone(
    timezone_name,
):
    current = datetime(
        2024,
        1,
        1,
        12,
        0,
        tzinfo=timezone.utc,
    )

    assert get_local_time(current, timezone_name) is None


def test_get_local_time_rejects_naive_datetime():
    with pytest.raises(ValueError, match="timezone-aware"):
        get_local_time(
            datetime(2024, 1, 1, 12, 0),
            "UTC",
        )


def test_manually_closed_cafe_is_always_reported_closed(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            is_manually_closed=True,
            hours=[(0, time(9), time(17))],
        )

        current = datetime(
            2024,
            1,
            1,
            10,
            0,
            tzinfo=timezone.utc,
        )

        assert get_operating_status(cafe, current) == "closed"
        assert get_next_opening_time(cafe, current) is None


def test_normal_opening_hours_include_open_and_exclude_closing_boundary(
    app,
):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, time(9), time(17))],
        )

        before_open = datetime(
            2024,
            1,
            1,
            8,
            59,
            tzinfo=timezone.utc,
        )
        at_open = datetime(
            2024,
            1,
            1,
            9,
            0,
            tzinfo=timezone.utc,
        )
        at_close = datetime(
            2024,
            1,
            1,
            17,
            0,
            tzinfo=timezone.utc,
        )

        assert get_operating_status(cafe, before_open) == "closed"
        assert get_operating_status(cafe, at_open) == "open"
        assert get_operating_status(cafe, at_close) == "closed"


def test_missing_timezone_or_naive_current_time_returns_unknown(app):
    with app.app_context():
        without_zone = make_schedule_cafe(
            timezone=None,
            hours=[],
        )
        bad_zone = make_schedule_cafe(
            timezone="Invalid/Timezone",
            hours=[],
        )
        scheduled = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, time(9), time(17))],
        )

        aware = datetime(
            2024,
            1,
            1,
            10,
            0,
            tzinfo=timezone.utc,
        )
        naive = datetime(2024, 1, 1, 10, 0)

        assert get_operating_status(without_zone, aware) == "unknown"
        assert get_operating_status(bad_zone, aware) == "unknown"
        assert get_operating_status(scheduled, naive) == "unknown"


def test_closed_day_and_missing_day_have_distinct_statuses(app):
    with app.app_context():
        closed_day = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, None, None)],
        )
        missing_day = make_schedule_cafe(
            timezone="Europe/London",
            hours=[],
        )

        current = datetime(
            2024,
            1,
            1,
            10,
            0,
            tzinfo=timezone.utc,
        )

        assert get_operating_status(closed_day, current) == "closed"
        assert get_operating_status(missing_day, current) == "unknown"


def test_overnight_schedule_remains_open_after_midnight(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(6, time(20), time(2))],
        )

        current = datetime(
            2024,
            1,
            1,
            1,
            0,
            tzinfo=timezone.utc,
        )

        assert get_operating_status(cafe, current) == "open"


def test_next_opening_time_returns_the_next_future_open(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, time(9), time(17))],
        )

        current = datetime(
            2024,
            1,
            1,
            8,
            0,
            tzinfo=timezone.utc,
        )

        result = get_next_opening_time(cafe, current)

        assert result is not None
        assert result.date().isoformat() == "2024-01-01"
        assert result.time().replace(tzinfo=None) == time(9)


def test_next_opening_time_skips_today_after_opening_time(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, time(9), time(17))],
        )

        current = datetime(
            2024,
            1,
            1,
            10,
            0,
            tzinfo=timezone.utc,
        )

        result = get_next_opening_time(cafe, current)

        assert result is not None
        assert result.date().isoformat() == "2024-01-08"


def test_next_closing_time_returns_today_close(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(0, time(9), time(17))],
        )

        current = datetime(
            2024,
            1,
            1,
            10,
            0,
            tzinfo=timezone.utc,
        )

        result = get_next_closing_time(cafe, current)

        assert result is not None
        assert result.date().isoformat() == "2024-01-01"
        assert result.time().replace(tzinfo=None) == time(17)


def test_next_closing_time_includes_yesterday_overnight_period(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[(6, time(20), time(2))],
        )

        current = datetime(
            2024,
            1,
            1,
            1,
            0,
            tzinfo=timezone.utc,
        )

        result = get_next_closing_time(cafe, current)

        assert result is not None
        assert result.date().isoformat() == "2024-01-01"
        assert result.time().replace(tzinfo=None) == time(2)


def test_operating_status_on_date_uses_weekday_schedule(app):
    with app.app_context():
        cafe = make_schedule_cafe(
            timezone="Europe/London",
            hours=[
                (0, time(9), time(17)),
                (1, None, None),
            ],
        )

        assert get_operating_status_on_date(
            cafe,
            datetime(2024, 1, 1),
        ) == "open"

        assert get_operating_status_on_date(
            cafe,
            datetime(2024, 1, 2),
        ) == "closed"

        assert get_operating_status_on_date(
            cafe,
            datetime(2024, 1, 3),
        ) == "unknown"
