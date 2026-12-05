"""Price elasticity of demand & RFQ order-book clearing analytics for fixed income."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from typing import List, Optional, Sequence

from bond_engine.models import (
    BondTermSheet,
    DemandCurveSpec,
    DemandModelType,
    ElasticityResult,
)
from bond_engine.pricer import BondPricer
from bond_engine.precision import (
    FINANCIAL_CONTEXT,
    ONE,
    TEN_THOUSAND,
    ZERO,
    dec_pow,
    quantize_cash,
    quantize_price,
    quantize_rate,
)
from bond_engine.schedule import generate_cash_flows


class DemandElasticityAnalyzer:
    """Models investor demand sensitivity to bond price/yield quotes."""

    def __init__(self, pricer: Optional[BondPricer] = None) -> None:
        self.pricer = pricer or BondPricer()

    def evaluate_at_price(
        self,
        bond_id: str,
        quoted_price_pct: Decimal,
        quoted_yield: Decimal,
        spec: DemandCurveSpec,
    ) -> ElasticityResult:
        """Compute quantity demanded, point elasticity, proceeds, and MR at quoted_price_pct."""
        if quoted_price_pct <= ZERO:
            raise ValueError("quoted_price_pct must be positive")
        if spec.reference_price_pct <= ZERO or spec.reference_quantity <= ZERO:
            raise ValueError("Reference price and quantity must be positive")

        with localcontext(FINANCIAL_CONTEXT):
            if spec.model_type == DemandModelType.ISO_ELASTIC:
                ratio = quoted_price_pct / spec.reference_price_pct
                qty = spec.reference_quantity * dec_pow(ratio, spec.elasticity)
                point_eps = spec.elasticity
                rev_max_price: Optional[Decimal] = None
                rev_max_qty: Optional[Decimal] = None
            elif spec.model_type == DemandModelType.LINEAR:
                if spec.slope is None:
                    # Derive linear slope dQ/dP from reference point elasticity
                    slope = spec.elasticity * (spec.reference_quantity / spec.reference_price_pct)
                else:
                    slope = spec.slope
                qty = max(
                    ZERO,
                    spec.reference_quantity + slope * (quoted_price_pct - spec.reference_price_pct),
                )
                point_eps = (
                    (slope * (quoted_price_pct / qty)) if qty > ZERO else Decimal("-999999")
                )
                if slope < ZERO:
                    intercept = spec.reference_quantity - slope * spec.reference_price_pct
                    rev_max_price = quantize_price(-intercept / (Decimal("2") * slope))
                    rev_max_qty = quantize_cash(max(ZERO, intercept + slope * rev_max_price))
                else:
                    rev_max_price = None
                    rev_max_qty = None
            else:
                raise ValueError(f"Unsupported demand model: {spec.model_type}")

            proceeds = quantize_cash(quoted_price_pct * qty)
            mr = (
                quantize_price(quoted_price_pct * (ONE + ONE / point_eps))
                if point_eps != ZERO
                else ZERO
            )

            return ElasticityResult(
                bond_id=bond_id,
                quoted_price_pct=quantize_price(quoted_price_pct),
                quoted_yield=quantize_rate(quoted_yield),
                quantity_demanded=quantize_cash(qty),
                point_elasticity=quantize_price(point_eps),
                gross_proceeds=proceeds,
                revenue_maximizing_price_pct=rev_max_price,
                revenue_maximizing_quantity=rev_max_qty,
                marginal_revenue_at_quote=mr,
            )

    def sweep_yield_ladder(
        self,
        term: BondTermSheet,
        settlement_date: date,
        base_yield: Decimal,
        spec: DemandCurveSpec,
        bps_shifts: Sequence[int] = (-50, -25, -10, 0, 10, 25, 50),
    ) -> List[ElasticityResult]:
        """Evaluate demand elasticity across a ladder of yield shifts in basis points."""
        cash_flows = generate_cash_flows(term, calendar=self.pricer.calendar)
        results: List[ElasticityResult] = []
        with localcontext(FINANCIAL_CONTEXT):
            for bps in bps_shifts:
                shifted_yield = base_yield + (Decimal(bps) / TEN_THOUSAND)
                dirty = self.pricer.price_from_yield(
                    term, cash_flows, settlement_date, shifted_yield
                )
                price_pct = (dirty * Decimal("100")) / term.face_value
                results.append(
                    self.evaluate_at_price(term.bond_id, price_pct, shifted_yield, spec)
                )
        return results
