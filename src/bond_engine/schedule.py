"""Deterministic cash-flow schedule generator supporting stubs, step-ups, FRNs, and amortization."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from typing import Dict, List, Optional, Tuple

from bond_engine.calendar import DEFAULT_CALENDAR, HolidayCalendar, add_months
from bond_engine.daycount import year_fraction
from bond_engine.market_data import forward_rate
from bond_engine.models import BondTermSheet, CashFlow, CouponType, MarketCurve
from bond_engine.precision import FINANCIAL_CONTEXT, ONE, ZERO, quantize_cash


def _generate_unadjusted_dates(term: BondTermSheet) -> List[date]:
    """Build unadjusted coupon period boundary dates from issue to maturity."""
    if term.coupon_type == CouponType.ZERO_COUPON:
        return [term.issue_date, term.maturity_date]

    step_months = 12 // term.frequency

    # Support explicit penultimate or first coupon date for stub periods
    if term.penultimate_coupon_date is not None:
        if not (term.issue_date < term.penultimate_coupon_date < term.maturity_date):
            raise ValueError("penultimate_coupon_date must lie strictly between issue and maturity")
        dates_rev = [term.maturity_date, term.penultimate_coupon_date]
        cur = term.penultimate_coupon_date
        while True:
            prev_dt = add_months(cur, -step_months, preserve_eom=term.preserve_eom)
            if prev_dt <= term.issue_date:
                break
            dates_rev.append(prev_dt)
            cur = prev_dt
        dates_rev.append(term.issue_date)
        return sorted(set(dates_rev))

    if term.first_coupon_date is not None:
        if not (term.issue_date < term.first_coupon_date <= term.maturity_date):
            raise ValueError("first_coupon_date must lie between issue and maturity")
        dates = [term.issue_date, term.first_coupon_date]
        cur = term.first_coupon_date
        while cur < term.maturity_date:
            nxt = add_months(cur, step_months, preserve_eom=term.preserve_eom)
            if nxt >= term.maturity_date:
                break
            dates.append(nxt)
            cur = nxt
        dates.append(term.maturity_date)
        return dates

    # Standard backward generation from maturity_date
    dates_rev = [term.maturity_date]
    cur = term.maturity_date
    while True:
        prev_dt = add_months(cur, -step_months, preserve_eom=term.preserve_eom)
        if prev_dt <= term.issue_date:
            break
        dates_rev.append(prev_dt)
        cur = prev_dt
    dates_rev.append(term.issue_date)
    return list(reversed(dates_rev))


def _resolve_coupon_rate(
    term: BondTermSheet,
    accrual_start: date,
    accrual_end: date,
    curve: Optional[MarketCurve],
) -> Decimal:
    if term.coupon_type == CouponType.ZERO_COUPON:
        return ZERO

    if term.coupon_type == CouponType.FIXED:
        return term.coupon_rate

    if term.coupon_type == CouponType.STEP_UP:
        rate = term.coupon_rate
        for eff_date, step_rate in sorted(term.step_schedule, key=lambda x: x[0]):
            if accrual_start >= eff_date:
                rate = step_rate
        return rate

    if term.coupon_type == CouponType.FLOATING:
        if curve is None:
            raw_rate = term.coupon_rate + term.floating_spread
        else:
            t_start = Decimal(max(0, (accrual_start - curve.as_of_date).days)) / Decimal(365)
            t_end = Decimal(max(1, (accrual_end - curve.as_of_date).days)) / Decimal(365)
            fwd = forward_rate(curve, t_start, t_end)
            raw_rate = fwd + term.floating_spread
        if term.floor_rate is not None:
            raw_rate = max(raw_rate, term.floor_rate)
        if term.cap_rate is not None:
            raw_rate = min(raw_rate, term.cap_rate)
        return raw_rate

    raise ValueError(f"Unsupported coupon type: {term.coupon_type}")


def generate_cash_flows(
    term: BondTermSheet,
    calendar: HolidayCalendar = DEFAULT_CALENDAR,
    curve: Optional[MarketCurve] = None,
) -> Tuple[CashFlow, ...]:
    """Generate deterministic cash-flow schedule for a BondTermSheet."""
    boundaries = _generate_unadjusted_dates(term)

    # Map amortization percentages to exact payment periods
    amort_map: Dict[date, Decimal] = {}
    if term.amortization_schedule:
        for amort_dt, pct in term.amortization_schedule:
            adj_dt = calendar.adjust(amort_dt, term.business_day_convention)
            amort_map[adj_dt] = amort_map.get(adj_dt, ZERO) + pct

    with localcontext(FINANCIAL_CONTEXT):
        remaining_notional = term.face_value
        flows: List[CashFlow] = []
        total_amort_paid = ZERO

        for i in range(len(boundaries) - 1):
            accrual_start = boundaries[i]
            accrual_end = boundaries[i + 1]
            payment_date = calendar.adjust(accrual_end, term.business_day_convention)

            eff_rate = _resolve_coupon_rate(term, accrual_start, accrual_end, curve)
            dcf = year_fraction(
                accrual_start,
                accrual_end,
                term.day_count,
                period_start=accrual_start,
                period_end=accrual_end,
                frequency=max(1, term.frequency),
            )
            coupon_amt = quantize_cash(remaining_notional * eff_rate * dcf)

            is_final = i == len(boundaries) - 2
            if term.amortization_schedule:
                pct = amort_map.get(payment_date, ZERO)
                principal_amt = quantize_cash(term.face_value * pct)
                if is_final:
                    # Ensure exact principal parity on final redemption
                    principal_amt = quantize_cash(term.face_value - total_amort_paid)
                total_amort_paid += principal_amt
            else:
                principal_amt = quantize_cash(term.face_value) if is_final else ZERO

            new_remaining = quantize_cash(max(ZERO, remaining_notional - principal_amt))
            total_amt = quantize_cash(coupon_amt + principal_amt)

            flows.append(
                CashFlow(
                    accrual_start=accrual_start,
                    accrual_end=accrual_end,
                    payment_date=payment_date,
                    coupon_rate=eff_rate,
                    coupon_amount=coupon_amt,
                    principal_amount=principal_amt,
                    total_amount=total_amt,
                    remaining_notional=new_remaining,
                )
            )
            remaining_notional = new_remaining

        return tuple(flows)
