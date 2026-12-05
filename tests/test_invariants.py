"""Core system invariant verification & adversarial edge-case suite."""

from datetime import date
from decimal import Decimal
import pytest

from bond_engine.batch import BatchJob, BatchPricingEngine
from bond_engine.daycount import DayCountConvention
from bond_engine.models import BondTermSheet, CouponType, MarketCurve
from bond_engine.pricer import BondPricer


SAMPLE_CURVE = MarketCurve(
    curve_id="INV_CURVE",
    as_of_date=date(2026, 6, 15),
    points=(
        (Decimal("0.5"), Decimal("0.065")),
        (Decimal("2.0"), Decimal("0.070")),
        (Decimal("5.0"), Decimal("0.074")),
        (Decimal("10.0"), Decimal("0.078")),
    ),
    interpolation="LOG_LINEAR_DF",
)


@pytest.mark.parametrize(
    "dcc,freq,coupon",
    [
        (DayCountConvention.ACT_365, 2, Decimal("0.085")),
        (DayCountConvention.ACT_360, 4, Decimal("0.072")),
        (DayCountConvention.THIRTY_360, 2, Decimal("0.090")),
        (DayCountConvention.THIRTY_E_360, 1, Decimal("0.065")),
        (DayCountConvention.ACT_ACT_ISDA, 2, Decimal("0.080")),
        (DayCountConvention.ACT_ACT_ICMA, 2, Decimal("0.0825")),
    ],
)
def test_invariant_dirty_clean_accrued_parity_and_roundtrip(dcc, freq, coupon):
    """Invariant 1 & 2: dirty == clean + accrued AND price(ytm(P)) == P."""
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id=f"INV-{dcc.value}",
        issue_date=date(2025, 3, 10),
        maturity_date=date(2030, 3, 10),
        face_value=Decimal("1000"),
        coupon_rate=coupon,
        frequency=freq,
        day_count=dcc,
        credit_spread_bps=Decimal("110"),
    )
    settlement = date(2026, 6, 15)
    res = pricer.price(term, settlement, market_curve=SAMPLE_CURVE)

    # Invariant 1: Exact accounting identity
    assert abs((res.clean_price + res.accrued_interest) - res.dirty_price) <= Decimal("1e-8")

    # Invariant 2: Price-Yield Round-Trip Parity
    re_priced = pricer.price(term, settlement, flat_yield=res.ytm)
    assert abs(re_priced.dirty_price - res.dirty_price) <= Decimal("1e-6")


def test_invariant_price_yield_strict_monotonicity():
    """Invariant 3: For positive cash flows, higher yield strictly lowers price."""
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="MONO-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2032, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.08"),
    )
    settlement = date(2026, 6, 15)
    yields = [Decimal(bps) / Decimal("10000") for bps in range(100, 1500, 100)]
    prices = [pricer.price(term, settlement, flat_yield=y).dirty_price for y in yields]
    assert all(p_low > p_high for p_low, p_high in zip(prices, prices[1:]))


def test_invariant_taylor_duration_convexity_approximation():
    """Invariant 4: 2nd-order Taylor approximation matches repriced delta within O(dy^3)."""
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="TAYLOR-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2035, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.085"),
    )
    settlement = date(2026, 6, 15)
    y0 = Decimal("0.08")
    dy = Decimal("0.0050")  # +50 bps shock
    r0 = pricer.price(term, settlement, flat_yield=y0)
    r1 = pricer.price(term, settlement, flat_yield=y0 + dy)

    actual_dp = r1.dirty_price - r0.dirty_price
    taylor_dp = (
        -r0.modified_duration * r0.dirty_price * dy
        + Decimal("0.5") * r0.convexity * r0.dirty_price * dy * dy
    )
    assert abs(actual_dp - taylor_dp) < Decimal("0.05")


def test_invariant_distressed_yield_convergence():
    """Adversarial edge case: Distressed bond trading at 25% of par (extreme yield)."""
    pricer = BondPricer()
    term = BondTermSheet(
        bond_id="DISTRESSED-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2029, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.05"),
    )
    cfs = pricer.price(term, date(2026, 6, 15), flat_yield=Decimal("0.08")).cash_flows
    ytm = pricer.solve_yield(term, cfs, date(2026, 6, 15), Decimal("250"))
    repriced = pricer.price_from_yield(term, cfs, date(2026, 6, 15), ytm)
    assert abs(repriced - Decimal("250")) < Decimal("1e-5")


def test_invariant_batch_determinism_parallel_vs_sequential():
    """Invariant 5: Parallel batch pricing produces bit-for-bit identical results to sequential."""
    term = BondTermSheet(
        bond_id="DET-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2030, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.0825"),
        coupon_type=CouponType.FIXED,
    )
    jobs = [BatchJob(term=term, settlement_date=date(2026, 6, 15), market_curve=SAMPLE_CURVE)] * 250
    engine = BatchPricingEngine(workers=2)
    seq_res, _ = engine.price_batch(jobs, parallel=False)
    par_res, _ = engine.price_batch(jobs, parallel=True)
    assert seq_res == par_res
