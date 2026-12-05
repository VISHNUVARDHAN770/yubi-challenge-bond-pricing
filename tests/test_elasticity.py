from datetime import date
from decimal import Decimal

from bond_engine.elasticity import DemandElasticityAnalyzer
from bond_engine.models import (
    BondTermSheet,
    DemandCurveSpec,
    DemandModelType,
)


def test_iso_elastic_demand_direction():
    analyzer = DemandElasticityAnalyzer()
    spec = DemandCurveSpec(
        model_type=DemandModelType.ISO_ELASTIC,
        reference_price_pct=Decimal("100"),
        reference_quantity=Decimal("1000000"),
        elasticity=Decimal("-2.0"),
    )
    res_high = analyzer.evaluate_at_price("B1", Decimal("102"), Decimal("0.075"), spec)
    res_low = analyzer.evaluate_at_price("B1", Decimal("98"), Decimal("0.085"), spec)
    assert res_high.quantity_demanded < Decimal("1000000")
    assert res_low.quantity_demanded > Decimal("1000000")
    assert res_high.point_elasticity == Decimal("-2.00000000")


def test_linear_demand_revenue_maximization():
    analyzer = DemandElasticityAnalyzer()
    spec = DemandCurveSpec(
        model_type=DemandModelType.LINEAR,
        reference_price_pct=Decimal("100"),
        reference_quantity=Decimal("1000"),
        elasticity=Decimal("-1.5"),
        slope=Decimal("-15"),
    )
    res = analyzer.evaluate_at_price("B2", Decimal("100"), Decimal("0.08"), spec)
    assert res.revenue_maximizing_price_pct is not None
    opt_res = analyzer.evaluate_at_price(
        "B2", res.revenue_maximizing_price_pct, Decimal("0.08"), spec
    )
    # Revenue at optimal price >= revenue at any nearby price
    assert opt_res.gross_proceeds >= res.gross_proceeds


def test_yield_ladder_sweep_monotonic():
    analyzer = DemandElasticityAnalyzer()
    term = BondTermSheet(
        bond_id="LADDER-1",
        issue_date=date(2025, 6, 15),
        maturity_date=date(2029, 6, 15),
        face_value=Decimal("1000"),
        coupon_rate=Decimal("0.085"),
    )
    spec = DemandCurveSpec(
        model_type=DemandModelType.ISO_ELASTIC,
        reference_price_pct=Decimal("100"),
        reference_quantity=Decimal("500000"),
        elasticity=Decimal("-1.75"),
    )
    ladder = analyzer.sweep_yield_ladder(
        term, date(2026, 6, 15), Decimal("0.085"), spec, bps_shifts=(-25, 0, 25)
    )
    # Higher yield => lower price => higher quantity demanded
    assert ladder[0].quoted_price_pct > ladder[1].quoted_price_pct > ladder[2].quoted_price_pct
    assert ladder[0].quantity_demanded < ladder[1].quantity_demanded < ladder[2].quantity_demanded
