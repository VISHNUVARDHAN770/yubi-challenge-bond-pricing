"""Domain models for fixed-income term sheets, cash flows, curves, and elasticity."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from enum import Enum
from typing import Optional, Tuple

from bond_engine.calendar import BusinessDayConvention
from bond_engine.daycount import DayCountConvention
from bond_engine.precision import HUNDRED, ZERO


class CouponType(str, Enum):
    FIXED = "FIXED"
    ZERO_COUPON = "ZERO_COUPON"
    STEP_UP = "STEP_UP"
    FLOATING = "FLOATING"


class OptionType(str, Enum):
    CALL = "CALL"
    PUT = "PUT"


class DemandModelType(str, Enum):
    ISO_ELASTIC = "ISO_ELASTIC"
    LINEAR = "LINEAR"


@dataclass(frozen=True)
class CallPutOption:
    exercise_date: date
    strike_price_pct: Decimal  # Per 100 par
    option_type: OptionType = OptionType.CALL


@dataclass(frozen=True)
class BondTermSheet:
    """Immutable specification of a fixed-income instrument's term sheet."""

    bond_id: str
    issue_date: date
    maturity_date: date
    face_value: Decimal = HUNDRED
    coupon_rate: Decimal = ZERO  # Annual decimal (e.g., 0.085 = 8.5%)
    frequency: int = 2  # Coupons per year (0 for zero-coupon)
    day_count: DayCountConvention = DayCountConvention.ACT_365
    business_day_convention: BusinessDayConvention = BusinessDayConvention.MODIFIED_FOLLOWING
    coupon_type: CouponType = CouponType.FIXED
    step_schedule: Tuple[Tuple[date, Decimal], ...] = field(default_factory=tuple)
    amortization_schedule: Tuple[Tuple[date, Decimal], ...] = field(default_factory=tuple)
    floating_spread: Decimal = ZERO
    cap_rate: Optional[Decimal] = None
    floor_rate: Optional[Decimal] = None
    first_coupon_date: Optional[date] = None
    penultimate_coupon_date: Optional[date] = None
    call_put_schedule: Tuple[CallPutOption, ...] = field(default_factory=tuple)
    credit_spread_bps: Decimal = ZERO
    preserve_eom: bool = True

    def __post_init__(self) -> None:
        if self.maturity_date <= self.issue_date:
            raise ValueError("maturity_date must be strictly after issue_date")
        if self.face_value <= ZERO:
            raise ValueError("face_value must be positive")
        if self.coupon_type != CouponType.ZERO_COUPON and self.frequency not in (1, 2, 4, 12):
            raise ValueError(f"Unsupported coupon frequency: {self.frequency}")
        if self.coupon_type == CouponType.ZERO_COUPON and self.coupon_rate != ZERO:
            raise ValueError("ZERO_COUPON bond must have coupon_rate == 0")
        if self.amortization_schedule:
            total_pct = sum(pct for _, pct in self.amortization_schedule)
            if abs(total_pct - ONE_HUNDRED_PCT) > Decimal("0.0001"):
                raise ValueError(
                    f"Amortization percentages must sum to 1.0 (100%), got {total_pct}"
                )


ONE_HUNDRED_PCT = Decimal("1")


@dataclass(frozen=True)
class CashFlow:
    accrual_start: date
    accrual_end: date
    payment_date: date
    coupon_rate: Decimal
    coupon_amount: Decimal
    principal_amount: Decimal
    total_amount: Decimal
    remaining_notional: Decimal


@dataclass(frozen=True)
class MarketCurve:
    """Zero/yield curve with tenor (in years) -> continuously/annualized rate."""

    curve_id: str
    as_of_date: date
    points: Tuple[Tuple[Decimal, Decimal], ...]  # Sorted (tenor_years, rate)
    interpolation: str = "LINEAR"  # LINEAR or LOG_LINEAR_DF

    def __post_init__(self) -> None:
        if not self.points:
            raise ValueError("MarketCurve requires at least one (tenor, rate) point")
        tenors = [t for t, _ in self.points]
        if tenors != sorted(tenors):
            raise ValueError("MarketCurve points must be sorted by ascending tenor")
        if self.interpolation not in ("LINEAR", "LOG_LINEAR_DF"):
            raise ValueError(f"Unsupported interpolation: {self.interpolation}")


@dataclass(frozen=True)
class PricingResult:
    bond_id: str
    settlement_date: date
    dirty_price: Decimal
    clean_price: Decimal
    accrued_interest: Decimal
    dirty_price_pct: Decimal
    clean_price_pct: Decimal
    ytm: Decimal
    ytw: Decimal
    macaulay_duration: Decimal
    modified_duration: Decimal
    convexity: Decimal
    dv01: Decimal
    cash_flows: Tuple[CashFlow, ...]


@dataclass(frozen=True)
class DemandCurveSpec:
    """Specification for RFQ / primary-issuance demand elasticity modeling."""

    model_type: DemandModelType
    reference_price_pct: Decimal
    reference_quantity: Decimal
    elasticity: Decimal  # Negative for normal downward-sloping demand (e.g., -1.8)
    slope: Optional[Decimal] = None  # dQ/dP for LINEAR model


@dataclass(frozen=True)
class ElasticityResult:
    bond_id: str
    quoted_price_pct: Decimal
    quoted_yield: Decimal
    quantity_demanded: Decimal
    point_elasticity: Decimal
    gross_proceeds: Decimal
    revenue_maximizing_price_pct: Optional[Decimal]
    revenue_maximizing_quantity: Optional[Decimal]
    marginal_revenue_at_quote: Decimal
