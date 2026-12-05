"""Market yield-curve interpolation, discount factors, and forward rates."""

from __future__ import annotations

from decimal import Decimal, localcontext

from bond_engine.models import MarketCurve
from bond_engine.precision import FINANCIAL_CONTEXT, ONE, ZERO, dec_pow


def zero_rate(curve: MarketCurve, tenor_years: Decimal, spread_bps: Decimal = ZERO) -> Decimal:
    """Interpolate annualized zero rate at `tenor_years` plus optional credit spread (bps)."""
    with localcontext(FINANCIAL_CONTEXT):
        spread = spread_bps / Decimal("10000")
        pts = curve.points

        if tenor_years <= pts[0][0]:
            return pts[0][1] + spread
        if tenor_years >= pts[-1][0]:
            return pts[-1][1] + spread

        for i in range(len(pts) - 1):
            t0, r0 = pts[i]
            t1, r1 = pts[i + 1]
            if t0 <= tenor_years <= t1:
                w = (tenor_years - t0) / (t1 - t0)
                if curve.interpolation == "LINEAR":
                    return r0 + w * (r1 - r0) + spread
                # LOG_LINEAR_DF: interpolate log discount factors
                df0 = dec_pow(ONE + r0, -t0)
                df1 = dec_pow(ONE + r1, -t1)
                ln_df = df0.ln() + w * (df1.ln() - df0.ln())
                df_t = ln_df.exp()
                r_t = dec_pow(df_t, -ONE / tenor_years) - ONE
                return r_t + spread

        return pts[-1][1] + spread


def discount_factor(
    curve: MarketCurve, tenor_years: Decimal, spread_bps: Decimal = ZERO
) -> Decimal:
    """Compute present value discount factor 1 / (1 + r)^t."""
    with localcontext(FINANCIAL_CONTEXT):
        if tenor_years <= ZERO:
            return ONE
        r = zero_rate(curve, tenor_years, spread_bps=spread_bps)
        return dec_pow(ONE + r, -tenor_years)


def forward_rate(curve: MarketCurve, t_start: Decimal, t_end: Decimal) -> Decimal:
    """Implied annualized forward rate between t_start and t_end."""
    with localcontext(FINANCIAL_CONTEXT):
        if t_end <= t_start:
            return zero_rate(curve, t_start)
        df_s = discount_factor(curve, t_start)
        df_e = discount_factor(curve, t_end)
        dt = t_end - t_start
        return dec_pow(df_s / df_e, ONE / dt) - ONE
