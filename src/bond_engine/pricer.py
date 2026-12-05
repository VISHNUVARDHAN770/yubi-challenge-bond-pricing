"""Deterministic bond pricing, yield solving (YTM/YTW), and duration/convexity analytics."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, localcontext
from typing import Optional, Sequence, Tuple

from bond_engine.calendar import DEFAULT_CALENDAR, HolidayCalendar
from bond_engine.daycount import year_fraction
from bond_engine.market_data import discount_factor
from bond_engine.models import (
    BondTermSheet,
    CashFlow,
    CouponType,
    MarketCurve,
    OptionType,
    PricingResult,
)
from bond_engine.precision import (
    FINANCIAL_CONTEXT,
    HUNDRED,
    ONE,
    TEN_THOUSAND,
    ZERO,
    dec_pow,
    quantize_cash,
    quantize_price,
    quantize_rate,
)
from bond_engine.schedule import generate_cash_flows


class BondPricer:
    """High-precision deterministic fixed-income pricer."""

    def __init__(self, calendar: HolidayCalendar = DEFAULT_CALENDAR) -> None:
        self.calendar = calendar

    @staticmethod
    def accrued_interest(
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
    ) -> Decimal:
        """Compute accrued interest as of settlement_date."""
        if term.coupon_type == CouponType.ZERO_COUPON:
            return ZERO

        with localcontext(FINANCIAL_CONTEXT):
            for cf in cash_flows:
                if cf.accrual_start <= settlement_date < cf.payment_date:
                    if settlement_date <= cf.accrual_start:
                        return ZERO
                    # Accrued interest on remaining notional prior to this period's payment
                    prior_notional = cf.remaining_notional + cf.principal_amount
                    dcf_accrued = year_fraction(
                        cf.accrual_start,
                        min(settlement_date, cf.accrual_end),
                        term.day_count,
                        period_start=cf.accrual_start,
                        period_end=cf.accrual_end,
                        frequency=max(1, term.frequency),
                    )
                    return quantize_cash(prior_notional * cf.coupon_rate * dcf_accrued)
            return ZERO

    @staticmethod
    def _future_flows(
        cash_flows: Sequence[CashFlow], settlement_date: date
    ) -> Tuple[CashFlow, ...]:
        return tuple(cf for cf in cash_flows if cf.payment_date > settlement_date)

    @staticmethod
    def _time_to_cf(
        term: BondTermSheet, settlement_date: date, cf: CashFlow
    ) -> Decimal:
        return year_fraction(
            settlement_date,
            cf.payment_date,
            term.day_count,
            period_start=cf.accrual_start,
            period_end=cf.accrual_end,
            frequency=max(1, term.frequency),
        )

    def price_from_yield(
        self,
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
        annual_yield: Decimal,
    ) -> Decimal:
        """Compute dirty price from annualized yield with periodic compounding."""
        future = self._future_flows(cash_flows, settlement_date)
        if not future:
            return ZERO

        freq = Decimal(1 if term.coupon_type == CouponType.ZERO_COUPON else term.frequency)
        with localcontext(FINANCIAL_CONTEXT):
            per_period_base = ONE + (annual_yield / freq)
            if per_period_base <= ZERO:
                raise ValueError(f"Yield {annual_yield} implies non-positive discount base")

            pv = ZERO
            for cf in future:
                t = self._time_to_cf(term, settlement_date, cf)
                df = dec_pow(per_period_base, -(freq * t))
                pv += cf.total_amount * df
            return pv

    def price_from_curve(
        self,
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
        curve: MarketCurve,
    ) -> Decimal:
        """Compute dirty price by discounting cash flows on MarketCurve + credit spread."""
        future = self._future_flows(cash_flows, settlement_date)
        if not future:
            return ZERO

        with localcontext(FINANCIAL_CONTEXT):
            pv = ZERO
            for cf in future:
                t = self._time_to_cf(term, settlement_date, cf)
                df = discount_factor(curve, t, spread_bps=term.credit_spread_bps)
                pv += cf.total_amount * df
            return pv

    def solve_yield(
        self,
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
        target_dirty_price: Decimal,
        initial_guess: Optional[Decimal] = None,
    ) -> Decimal:
        """Solve YTM via safeguarded Newton-Raphson with Bisection fallback."""
        future = self._future_flows(cash_flows, settlement_date)
        if not future:
            return ZERO
        if target_dirty_price <= ZERO:
            raise ValueError("target_dirty_price must be positive")

        freq = Decimal(1 if term.coupon_type == CouponType.ZERO_COUPON else term.frequency)
        tol = Decimal("1e-12")

        with localcontext(FINANCIAL_CONTEXT):
            times = [self._time_to_cf(term, settlement_date, cf) for cf in future]
            amounts = [cf.total_amount for cf in future]

            def f_and_df(y: Decimal) -> Tuple[Decimal, Decimal]:
                base = ONE + y / freq
                if base <= ZERO:
                    raise ValueError("Non-positive discount base")
                pv = ZERO
                dpv_dy = ZERO
                for amt, t in zip(amounts, times):
                    n = freq * t
                    df = dec_pow(base, -n)
                    pv += amt * df
                    dpv_dy -= amt * t * df / base
                return pv - target_dirty_price, dpv_dy

            # Fast IEEE-754 float warm-start to 1e-10, followed by 28-digit Decimal Newton polishing
            if initial_guess is None:
                f_times = [float(t) for t in times]
                f_amounts = [float(a) for a in amounts]
                f_target = float(target_dirty_price)
                f_freq = float(freq)
                fy = max(float(term.coupon_rate), 0.05)
                f_min = -f_freq + 1e-4
                for _ in range(25):
                    if fy <= f_min:
                        break
                    f_base = 1.0 + fy / f_freq
                    f_pv = 0.0
                    f_dpv = 0.0
                    for fa, ft in zip(f_amounts, f_times):
                        df = f_base ** (-f_freq * ft)
                        f_pv += fa * df
                        f_dpv -= fa * ft * df / f_base
                    f_diff = f_pv - f_target
                    if abs(f_diff) < 1e-9 or f_dpv == 0.0:
                        break
                    fy_next = fy - f_diff / f_dpv
                    if fy_next <= f_min or fy_next > 5.0:
                        break
                    fy = fy_next
                if fy > f_min:
                    initial_guess = Decimal(str(round(fy, 12)))

            # Newton-Raphson phase in 28-digit Decimal
            y = initial_guess if initial_guess is not None else max(term.coupon_rate, Decimal("0.05"))
            min_valid = -freq + Decimal("0.0001")
            for _ in range(40):
                if y <= min_valid:
                    break
                diff, deriv = f_and_df(y)
                if abs(diff) <= tol:
                    return quantize_rate(y)
                if deriv == ZERO:
                    break
                y_next = y - diff / deriv
                if y_next <= min_valid or y_next > Decimal("5.0"):
                    break
                if abs(y_next - y) <= tol:
                    return quantize_rate(y_next)
                y = y_next

            # Safeguarded bisection fallback
            low = max(min_valid, Decimal("-0.50"))
            high = Decimal("2.00")
            f_low, _ = f_and_df(low)
            f_high, _ = f_and_df(high)

            while f_high > ZERO and high < Decimal("20.0"):
                high *= Decimal("2")
                f_high, _ = f_and_df(high)

            if f_low * f_high > ZERO:
                raise RuntimeError("Failed to bracket yield root")

            for _ in range(120):
                mid = (low + high) / Decimal("2")
                f_mid, _ = f_and_df(mid)
                if abs(f_mid) <= tol or (high - low) <= tol:
                    return quantize_rate(mid)
                if f_low * f_mid <= ZERO:
                    high = mid
                    f_high = f_mid
                else:
                    low = mid
                    f_low = f_mid

            return quantize_rate((low + high) / Decimal("2"))

    def compute_ytw(
        self,
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
        dirty_price: Decimal,
        ytm: Decimal,
    ) -> Decimal:
        """Compute Yield-to-Worst across maturity and active call/put schedule."""
        if not term.call_put_schedule:
            return ytm

        worst_yield = ytm
        with localcontext(FINANCIAL_CONTEXT):
            for opt in term.call_put_schedule:
                if opt.exercise_date <= settlement_date or opt.exercise_date >= term.maturity_date:
                    continue
                # Build truncated cash flows up to option exercise date
                truncated: list[CashFlow] = []
                for cf in cash_flows:
                    if cf.payment_date < opt.exercise_date:
                        truncated.append(cf)
                    elif cf.accrual_start < opt.exercise_date <= cf.payment_date:
                        strike_amt = quantize_cash(
                            term.face_value * opt.strike_price_pct / HUNDRED
                        )
                        truncated.append(
                            CashFlow(
                                accrual_start=cf.accrual_start,
                                accrual_end=opt.exercise_date,
                                payment_date=opt.exercise_date,
                                coupon_rate=cf.coupon_rate,
                                coupon_amount=cf.coupon_amount,
                                principal_amount=strike_amt,
                                total_amount=quantize_cash(cf.coupon_amount + strike_amt),
                                remaining_notional=ZERO,
                            )
                        )
                        break
                if truncated:
                    opt_yield = self.solve_yield(
                        term, truncated, settlement_date, dirty_price, initial_guess=ytm
                    )
                    if opt.option_type == OptionType.CALL:
                        worst_yield = min(worst_yield, opt_yield)
                    else:
                        # Puttable bond protects holder; issuer's worst-case is higher put yield
                        worst_yield = max(worst_yield, opt_yield)
        return quantize_rate(worst_yield)

    def risk_metrics(
        self,
        term: BondTermSheet,
        cash_flows: Sequence[CashFlow],
        settlement_date: date,
        annual_yield: Decimal,
        dirty_price: Decimal,
    ) -> Tuple[Decimal, Decimal, Decimal, Decimal]:
        """Compute Macaulay Duration, Modified Duration, Convexity, and DV01."""
        future = self._future_flows(cash_flows, settlement_date)
        if not future or dirty_price <= ZERO:
            return ZERO, ZERO, ZERO, ZERO

        freq = Decimal(1 if term.coupon_type == CouponType.ZERO_COUPON else term.frequency)
        with localcontext(FINANCIAL_CONTEXT):
            base = ONE + annual_yield / freq
            weighted_t = ZERO
            weighted_conv = ZERO

            for cf in future:
                t = self._time_to_cf(term, settlement_date, cf)
                n = freq * t
                pv_cf = cf.total_amount * dec_pow(base, -n)
                weighted_t += t * pv_cf
                weighted_conv += t * (t + ONE / freq) * pv_cf

            mac_dur = weighted_t / dirty_price
            mod_dur = mac_dur / base
            convexity = weighted_conv / (dirty_price * base * base)
            dv01 = mod_dur * dirty_price / TEN_THOUSAND
            return (
                quantize_price(mac_dur),
                quantize_price(mod_dur),
                quantize_price(convexity),
                quantize_price(dv01),
            )

    def price(
        self,
        term: BondTermSheet,
        settlement_date: date,
        market_curve: Optional[MarketCurve] = None,
        flat_yield: Optional[Decimal] = None,
    ) -> PricingResult:
        """Full deterministic pricing from either MarketCurve or flat_yield."""
        if market_curve is None and flat_yield is None:
            raise ValueError("Either market_curve or flat_yield must be provided")

        cash_flows = generate_cash_flows(term, calendar=self.calendar, curve=market_curve)
        accrued = self.accrued_interest(term, cash_flows, settlement_date)

        with localcontext(FINANCIAL_CONTEXT):
            if flat_yield is not None:
                raw_dirty = self.price_from_yield(term, cash_flows, settlement_date, flat_yield)
                ytm = quantize_rate(flat_yield)
            else:
                assert market_curve is not None
                raw_dirty = self.price_from_curve(term, cash_flows, settlement_date, market_curve)
                ytm = self.solve_yield(term, cash_flows, settlement_date, raw_dirty)

            dirty_price = quantize_price(raw_dirty)
            clean_price = quantize_price(dirty_price - accrued)
            dirty_pct = quantize_price(dirty_price * HUNDRED / term.face_value)
            clean_pct = quantize_price(clean_price * HUNDRED / term.face_value)

            ytw = self.compute_ytw(term, cash_flows, settlement_date, raw_dirty, ytm)
            mac_dur, mod_dur, conv, dv01 = self.risk_metrics(
                term, cash_flows, settlement_date, ytm, raw_dirty
            )

            return PricingResult(
                bond_id=term.bond_id,
                settlement_date=settlement_date,
                dirty_price=dirty_price,
                clean_price=clean_price,
                accrued_interest=accrued,
                dirty_price_pct=dirty_pct,
                clean_price_pct=clean_pct,
                ytm=ytm,
                ytw=ytw,
                macaulay_duration=mac_dur,
                modified_duration=mod_dur,
                convexity=conv,
                dv01=dv01,
                cash_flows=cash_flows,
            )
