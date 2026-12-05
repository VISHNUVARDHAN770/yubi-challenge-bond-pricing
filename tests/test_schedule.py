from datetime import date
from decimal import Decimal

from bond_engine.calendar import BusinessDayConvention
from bond_engine.daycount import DayCountConvention
from bond_engine.models import BondTermSheet, CouponType
from bond_engine.schedule import generate_cash_flows


def test_bullet_bond_schedule_count_and_principal():
    term = BondTermSheet(
        bond_id="BULLET-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2027, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
        day_count=DayCountConvention.ACT_365,
    )
    cfs = generate_cash_flows(term)
    assert len(cfs) == 4
    assert sum(cf.principal_amount for cf in cfs) == Decimal("1000.0000")
    assert cfs[-1].remaining_notional == Decimal("0.0000")


def test_amortizing_bond_notional_reduction():
    term = BondTermSheet(
        bond_id="AMORT-1",
        issue_date=date(2025, 1, 15),
        maturity_date=date(2027, 1, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.10"),
        frequency=1,
        day_count=DayCountConvention.THIRTY_360,
        business_day_convention=BusinessDayConvention.UNADJUSTED,
        amortization_schedule=(
            (date(2026, 1, 15), Decimal("0.40")),
            (date(2027, 1, 15), Decimal("0.60")),
        ),
    )
    cfs = generate_cash_flows(term)
    assert len(cfs) == 2
    assert cfs[0].principal_amount == Decimal("400.0000")
    assert cfs[0].remaining_notional == Decimal("600.0000")
    assert cfs[0].coupon_amount == Decimal("100.0000")
    assert cfs[1].principal_amount == Decimal("600.0000")
    assert cfs[1].coupon_amount == Decimal("60.0000")
    assert cfs[1].remaining_notional == Decimal("0.0000")


def test_step_up_and_eom_preservation():
    term = BondTermSheet(
        bond_id="STEP-EOM",
        issue_date=date(2024, 2, 29),
        maturity_date=date(2026, 2, 28),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.07"),
        frequency=1,
        coupon_type=CouponType.STEP_UP,
        step_schedule=((date(2025, 2, 28), Decimal("0.09")),),
    )
    cfs = generate_cash_flows(term)
    assert len(cfs) == 2
    assert cfs[0].coupon_rate == Decimal("0.07")
    assert cfs[1].coupon_rate == Decimal("0.09")


def test_short_first_stub_schedule():
    term = BondTermSheet(
        bond_id="STUB-1",
        issue_date=date(2025, 11, 1),
        first_coupon_date=date(2026, 6, 15),
        maturity_date=date(2027, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
        frequency=2,
    )
    cfs = generate_cash_flows(term)
    assert len(cfs) == 3
    assert cfs[0].accrual_start == date(2025, 11, 1)
    assert cfs[0].accrual_end == date(2026, 6, 15)
