"""Holiday calendars, business-day adjustments, and end-of-month date arithmetic."""

from __future__ import annotations

import calendar as std_calendar
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum
from typing import FrozenSet


class BusinessDayConvention(str, Enum):
    UNADJUSTED = "UNADJUSTED"
    FOLLOWING = "FOLLOWING"
    MODIFIED_FOLLOWING = "MODIFIED_FOLLOWING"
    PRECEDING = "PRECEDING"


@dataclass(frozen=True)
class HolidayCalendar:
    """Immutable holiday calendar with weekend + explicit holiday date support."""

    name: str = "INDIA_FIXED_INCOME"
    holidays: FrozenSet[date] = field(default_factory=frozenset)
    weekend_days: FrozenSet[int] = field(default_factory=lambda: frozenset({5, 6}))  # Sat, Sun

    def is_business_day(self, dt: date) -> bool:
        return dt.weekday() not in self.weekend_days and dt not in self.holidays

    def adjust(self, dt: date, convention: BusinessDayConvention) -> date:
        if convention == BusinessDayConvention.UNADJUSTED or self.is_business_day(dt):
            return dt

        if convention == BusinessDayConvention.FOLLOWING:
            cur = dt
            while not self.is_business_day(cur):
                cur += timedelta(days=1)
            return cur

        if convention == BusinessDayConvention.PRECEDING:
            cur = dt
            while not self.is_business_day(cur):
                cur -= timedelta(days=1)
            return cur

        if convention == BusinessDayConvention.MODIFIED_FOLLOWING:
            cur = dt
            while not self.is_business_day(cur):
                cur += timedelta(days=1)
            if cur.month != dt.month:
                cur = dt
                while not self.is_business_day(cur):
                    cur -= timedelta(days=1)
            return cur

        raise ValueError(f"Unsupported business day convention: {convention}")


# Representative Indian fixed-income holidays (2025-2027) for realistic evaluation
DEFAULT_INDIA_HOLIDAYS: FrozenSet[date] = frozenset({
    date(2025, 1, 26),
    date(2025, 3, 14),
    date(2025, 4, 18),
    date(2025, 5, 1),
    date(2025, 8, 15),
    date(2025, 10, 2),
    date(2025, 12, 25),
    date(2026, 1, 26),
    date(2026, 3, 3),
    date(2026, 4, 3),
    date(2026, 5, 1),
    date(2026, 8, 15),
    date(2026, 10, 2),
    date(2026, 12, 25),
    date(2027, 1, 26),
    date(2027, 8, 15),
    date(2027, 10, 2),
    date(2027, 12, 25),
})

DEFAULT_CALENDAR = HolidayCalendar(name="INDIA_FIXED_INCOME", holidays=DEFAULT_INDIA_HOLIDAYS)


def is_end_of_month(dt: date) -> bool:
    last_day = std_calendar.monthrange(dt.year, dt.month)[1]
    return dt.day == last_day


def add_months(dt: date, months: int, preserve_eom: bool = True) -> date:
    """Shift a date by `months` (positive or negative), optionally preserving EOM."""
    total_months = (dt.year * 12 + (dt.month - 1)) + months
    target_year, target_month_zero = divmod(total_months, 12)
    target_month = target_month_zero + 1
    last_day = std_calendar.monthrange(target_year, target_month)[1]

    if preserve_eom and is_end_of_month(dt):
        target_day = last_day
    else:
        target_day = min(dt.day, last_day)

    return date(target_year, target_month, target_day)
