"""Day-count fraction conventions for fixed-income instruments."""

from __future__ import annotations

import calendar as std_calendar
from datetime import date
from decimal import Decimal, localcontext
from enum import Enum
from typing import Optional

from bond_engine.precision import FINANCIAL_CONTEXT, ZERO


class DayCountConvention(str, Enum):
    ACT_365 = "ACT/365"
    ACT_360 = "ACT/360"
    THIRTY_360 = "30/360"
    THIRTY_E_360 = "30E/360"
    ACT_ACT_ISDA = "ACT/ACT_ISDA"
    ACT_ACT_ICMA = "ACT/ACT_ICMA"


def _days_in_year(year: int) -> int:
    return 366 if std_calendar.isleap(year) else 365


def year_fraction(
    start_date: date,
    end_date: date,
    convention: DayCountConvention,
    period_start: Optional[date] = None,
    period_end: Optional[date] = None,
    frequency: int = 2,
) -> Decimal:
    """Compute exact year fraction between start_date and end_date."""
    if end_date < start_date:
        raise ValueError(f"end_date ({end_date}) cannot precede start_date ({start_date})")
    if end_date == start_date:
        return ZERO

    with localcontext(FINANCIAL_CONTEXT):
        actual_days = Decimal((end_date - start_date).days)

        if convention == DayCountConvention.ACT_365:
            return actual_days / Decimal(365)

        if convention == DayCountConvention.ACT_360:
            return actual_days / Decimal(360)

        if convention == DayCountConvention.THIRTY_360:
            d1 = min(start_date.day, 30)
            d2 = 30 if (end_date.day == 31 and d1 == 30) else end_date.day
            numerator = (
                Decimal(360) * Decimal(end_date.year - start_date.year)
                + Decimal(30) * Decimal(end_date.month - start_date.month)
                + Decimal(d2 - d1)
            )
            return numerator / Decimal(360)

        if convention == DayCountConvention.THIRTY_E_360:
            d1 = min(start_date.day, 30)
            d2 = min(end_date.day, 30)
            numerator = (
                Decimal(360) * Decimal(end_date.year - start_date.year)
                + Decimal(30) * Decimal(end_date.month - start_date.month)
                + Decimal(d2 - d1)
            )
            return numerator / Decimal(360)

        if convention == DayCountConvention.ACT_ACT_ISDA:
            if start_date.year == end_date.year:
                return actual_days / Decimal(_days_in_year(start_date.year))

            year_end = date(start_date.year + 1, 1, 1)
            first_part = Decimal((year_end - start_date).days) / Decimal(
                _days_in_year(start_date.year)
            )
            last_start = date(end_date.year, 1, 1)
            last_part = Decimal((end_date - last_start).days) / Decimal(
                _days_in_year(end_date.year)
            )
            full_years = Decimal(max(0, end_date.year - start_date.year - 1))
            return first_part + full_years + last_part

        if convention == DayCountConvention.ACT_ACT_ICMA:
            p_start = period_start or start_date
            p_end = period_end or end_date
            period_days = (p_end - p_start).days
            if period_days <= 0:
                raise ValueError("ICMA ACT/ACT requires positive reference period length")
            return actual_days / (Decimal(frequency) * Decimal(period_days))

        raise ValueError(f"Unsupported day count convention: {convention}")
