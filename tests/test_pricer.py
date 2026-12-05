from datetime import date
from decimal import Decimal

from bond_engine.calendar import BusinessDayConvention
from bond_engine.daycount import DayCountConvention
from bond_engine.models import (
    BondTermSheet,
    CallPutOption,
    CouponType,
    MarketCurve,
    OptionType,
)
from bond_engine.pricer import BondPricer


def test_par_bond_on_coupon_date():
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="PAR-30360",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2030, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
        day_count=DayCountConvention.THIRTY_360,
        business_day_convention=BusinessDayConvention.UNADJUSTED,
    )
    res = pricer.price(term, settlement_date=date(2026, 6, 15), flat_yield=Decimal("0.08"))
    assert res.accrued_interest == Decimal("0.0000")
    assert abs(res.dirty_price - Decimal("1000")) < Decimal("0.0001")
    assert abs(res.clean_price - Decimal("1000")) < Decimal("0.0001")
    assert res.modified_duration > Decimal("0")
    assert res.convexity > Decimal("0")
    assert res.dv01 > Decimal("0")


def test_zero_coupon_bond_pricing_and_negative_yield():
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="ZCB-NEG",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2028, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0"),
        frequency=0,
        day_count=DayCountConvention.ACT_365,
        business_day_convention=BusinessDayConvention.UNADJUSTED,
        coupon_type=CouponType.ZERO_COUPON,
    )
    res = pricer.price(term, settlement_date=date(2026, 6, 15), flat_yield=Decimal("-0.01"))
    # Negative yield => price > par
    assert res.dirty_price > Decimal("1000")
    solved_y = pricer.solve_yield(term, res.cash_flows, date(2026, 6, 15), res.dirty_price)
    assert abs(solved_y - Decimal("-0.01")) < Decimal("1e-8")


def test_callable_bond_ytw_is_less_or_equal_ytm_at_premium():
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="CALLABLE-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2030, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.10"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
        call_put_schedule=(
            CallPutOption(
                exercise_date=date(2027, 6, 15),
                strike_price_pct=Decimal("100"),
                option_type=OptionType.CALL,
            ),
        ),
    )
    curve = MarketCurve(
        curve_id="LOW_RATE",
        as_of_date=date(2026, 6, 15),
        points=((Decimal("1"), Decimal("0.05")), (Decimal("5"), Decimal("0.055"))),
    )
    res = pricer.price(term, settlement_date=date(2026, 6, 15), market_curve=curve)
    assert res.ytw <= res.ytm
