from datetime import date
from decimal import Decimal
import pytest

from bond_engine.daycount import DayCountConvention, year_fraction


def test_act_365_and_act_360():
    d1, d2 = date(2026, 1, 1), date(2026, 7, 1)  # 181 days
    assert year_fraction(d1, d2, DayCountConvention.ACT_365) == Decimal(181) / Decimal(365)
    assert year_fraction(d1, d2, DayCountConvention.ACT_360) == Decimal(181) / Decimal(360)


def test_thirty_360_us_vs_eurobond():
    d1, d2 = date(2026, 1, 31), date(2026, 3, 31)
    # 30/360 US: d1=30, d2=30 -> 60/360 = 1/6
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_360) == Decimal(60) / Decimal(360)
    # 30E/360: d1=30, d2=30 -> 60/360 = 1/6
    assert year_fraction(d1, d2, DayCountConvention.THIRTY_E_360) == Decimal(60) / Decimal(360)

    d3, d4 = date(2026, 1, 15), date(2026, 3, 31)
    # 30/360 US: d1=15 (<30), so d2 stays 31 -> 30*2 + 16 = 76/360
    assert year_fraction(d3, d4, DayCountConvention.THIRTY_360) == Decimal(76) / Decimal(360)
    # 30E/360: d2 capped at 30 -> 30*2 + 15 = 75/360
    assert year_fraction(d3, d4, DayCountConvention.THIRTY_E_360) == Decimal(75) / Decimal(360)


def test_act_act_isda_leap_year_split():
    # 2024 is leap year (366), 2025 is non-leap (365)
    d1, d2 = date(2024, 7, 1), date(2025, 7, 1)
    expected = Decimal(184) / Decimal(366) + Decimal(181) / Decimal(365)
    actual = year_fraction(d1, d2, DayCountConvention.ACT_ACT_ISDA)
    assert abs(actual - expected) < Decimal("1e-18")


def test_act_act_icma_full_period():
    p_start, p_end = date(2026, 1, 15), date(2026, 7, 15)
    yf = year_fraction(
        p_start,
        p_end,
        DayCountConvention.ACT_ACT_ICMA,
        period_start=p_start,
        period_end=p_end,
        frequency=2,
    )
    assert yf == Decimal("0.5")


def test_zero_and_invalid_dates():
    d = date(2026, 6, 15)
    assert year_fraction(d, d, DayCountConvention.ACT_365) == Decimal("0")
    with pytest.raises(ValueError):
        year_fraction(date(2026, 6, 16), d, DayCountConvention.ACT_365)
