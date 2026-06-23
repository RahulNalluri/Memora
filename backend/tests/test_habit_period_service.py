from datetime import date

import pytest

from backend.app.db.models import Habit
from backend.app.services.habit_period import (
    HabitPeriodLimitError,
    HabitPeriodService,
    InvalidHabitPeriodDateError,
    InvalidHabitPeriodFrequencyError,
    InvalidHabitPeriodTimezoneError,
)

from backend.app.services.habit_period import (
    HabitPeriodLimitError,
    HabitPeriodService,
    InvalidHabitPeriodDateError,
    InvalidHabitPeriodFrequencyError,
    InvalidHabitPeriodTimezoneError,
)


def create_habit(**overrides) -> Habit:
    values = {
        "id": 1,
        "user_id": 1,
        "title": "Exercise",
        "status": "active",
        "frequency": "daily",
        "schedule_mode": "fixed",
        "target_count": 1,
        "days_of_week": [],
        "start_date": date(2026, 6, 1),
        "timezone": "Asia/Kolkata",
        "reminder_times": [],
    }
    values.update(overrides)

    return Habit(**values)


def test_calculate_daily_period() -> None:
    habit = create_habit()
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 22),
    )

    assert period.start == date(2026, 6, 22)
    assert period.end == date(2026, 6, 22)


def test_calculate_weekly_period() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="flexible",
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert period.start == date(2026, 6, 22)
    assert period.end == date(2026, 6, 28)


def test_first_weekly_period_is_clipped_to_start_date() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="flexible",
        start_date=date(2026, 6, 24),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert period.start == date(2026, 6, 24)
    assert period.end == date(2026, 6, 28)


def test_calculate_monthly_leap_year_period() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="flexible",
        start_date=date(2024, 1, 1),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2024, 2, 15),
    )

    assert period.start == date(2024, 2, 1)
    assert period.end == date(2024, 2, 29)


def test_period_end_is_clipped_to_habit_end_date() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="flexible",
        end_date=date(2026, 6, 25),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert period.start == date(2026, 6, 22)
    assert period.end == date(2026, 6, 25)


def test_generate_daily_periods() -> None:
    habit = create_habit(
        start_date=date(2026, 6, 20),
    )
    service = HabitPeriodService()

    periods = service.generate_periods(
        habit=habit,
        as_of_date=date(2026, 6, 22),
    )

    assert [period.start for period in periods] == [
        date(2026, 6, 20),
        date(2026, 6, 21),
        date(2026, 6, 22),
    ]


def test_generate_weekly_periods() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="flexible",
        start_date=date(2026, 6, 1),
    )
    service = HabitPeriodService()

    periods = service.generate_periods(
        habit=habit,
        as_of_date=date(2026, 6, 15),
    )

    assert [period.start for period in periods] == [
        date(2026, 6, 1),
        date(2026, 6, 8),
        date(2026, 6, 15),
    ]


def test_generate_monthly_periods() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="flexible",
        start_date=date(2026, 1, 15),
    )
    service = HabitPeriodService()

    periods = service.generate_periods(
        habit=habit,
        as_of_date=date(2026, 3, 10),
    )

    assert periods[0].start == date(2026, 1, 15)
    assert periods[0].end == date(2026, 1, 31)
    assert periods[1].start == date(2026, 2, 1)
    assert periods[1].end == date(2026, 2, 28)
    assert periods[2].start == date(2026, 3, 1)
    assert periods[2].end == date(2026, 3, 31)


def test_generate_periods_before_start_returns_empty() -> None:
    habit = create_habit(
        start_date=date(2026, 7, 1),
    )
    service = HabitPeriodService()

    periods = service.generate_periods(
        habit=habit,
        as_of_date=date(2026, 6, 22),
    )

    assert periods == []


def test_lifecycle_states() -> None:
    habit = create_habit(
        start_date=date(2026, 6, 10),
        end_date=date(2026, 6, 20),
    )
    service = HabitPeriodService()

    assert service.lifecycle_state(
        habit=habit,
        as_of_date=date(2026, 6, 1),
    ) == "not_started"

    assert service.lifecycle_state(
        habit=habit,
        as_of_date=date(2026, 6, 15),
    ) == "active"

    assert service.lifecycle_state(
        habit=habit,
        as_of_date=date(2026, 6, 21),
    ) == "ended"


def test_monthly_skip_overflow_is_detected() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 1, 1),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 2, 15),
    )

    assert service.should_skip_period(
        habit=habit,
        period=period,
    ) is True


def test_monthly_last_day_overflow_is_not_skipped() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="last_day",
        start_date=date(2026, 1, 1),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 2, 15),
    )

    assert service.should_skip_period(
        habit=habit,
        period=period,
    ) is False


def test_rejects_period_before_start_date() -> None:
    habit = create_habit(
        start_date=date(2026, 6, 10),
    )
    service = HabitPeriodService()

    with pytest.raises(InvalidHabitPeriodDateError):
        service.calculate_period(
            habit=habit,
            period_date=date(2026, 6, 1),
        )


def test_rejects_invalid_frequency() -> None:
    habit = create_habit(frequency="yearly")
    service = HabitPeriodService()

    with pytest.raises(InvalidHabitPeriodFrequencyError):
        service.generate_periods(
            habit=habit,
            as_of_date=date(2026, 6, 22),
        )


def test_rejects_invalid_timezone() -> None:
    service = HabitPeriodService()

    with pytest.raises(InvalidHabitPeriodTimezoneError):
        service.local_today("Invalid/Timezone")


def test_period_limit_prevents_unbounded_calculation() -> None:
    habit = create_habit(
        start_date=date(2026, 6, 1),
    )
    service = HabitPeriodService(max_periods=2)

    with pytest.raises(HabitPeriodLimitError):
        service.generate_periods(
            habit=habit,
            as_of_date=date(2026, 6, 3),
        )
        
        
        
def test_daily_fixed_schedule_date() -> None:
    habit = create_habit()
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 22),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == [date(2026, 6, 22)]


def test_fixed_weekly_schedule_dates() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="fixed",
        days_of_week=[0, 2, 4],
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == [
        date(2026, 6, 22),
        date(2026, 6, 24),
        date(2026, 6, 26),
    ]


def test_first_weekly_period_excludes_dates_before_start() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="fixed",
        days_of_week=[0, 2, 4],
        start_date=date(2026, 6, 24),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == [
        date(2026, 6, 24),
        date(2026, 6, 26),
    ]


def test_flexible_weekly_habit_has_no_fixed_dates() -> None:
    habit = create_habit(
        frequency="weekly",
        schedule_mode="flexible",
        days_of_week=[],
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 24),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == []


def test_fixed_monthly_schedule_date() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=15,
        monthly_overflow_policy="last_day",
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 15),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == [date(2026, 6, 15)]


def test_monthly_last_day_policy_clamps_schedule_date() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="last_day",
        start_date=date(2026, 1, 1),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 2, 15),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == [date(2026, 2, 28)]


def test_monthly_skip_policy_has_no_schedule_date() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="fixed",
        day_of_month=31,
        monthly_overflow_policy="skip",
        start_date=date(2026, 1, 1),
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 2, 15),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == []


def test_flexible_monthly_habit_has_no_fixed_date() -> None:
    habit = create_habit(
        frequency="monthly",
        schedule_mode="flexible",
        day_of_month=None,
        monthly_overflow_policy=None,
    )
    service = HabitPeriodService()

    period = service.calculate_period(
        habit=habit,
        period_date=date(2026, 6, 15),
    )

    assert service.fixed_schedule_dates(
        habit=habit,
        period=period,
    ) == []