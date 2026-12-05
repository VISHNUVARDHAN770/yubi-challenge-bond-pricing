"""Deterministic fixed-precision decimal arithmetic for financial calculations."""

from __future__ import annotations

from decimal import Context, Decimal, ROUND_HALF_EVEN, localcontext
from typing import Union

NumberLike = Union[Decimal, int, str, float]

# High-precision internal context (28 significant digits, banker's rounding)
FINANCIAL_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)

ZERO = Decimal("0")
ONE = Decimal("1")
HUNDRED = Decimal("100")
TEN_THOUSAND = Decimal("10000")

PRICE_QUANT = Decimal("0.00000001")  # 1e-8 (sub-pip institutional precision)
RATE_QUANT = Decimal("0.0000000001")  # 1e-10 for yields/rates
CASH_QUANT = Decimal("0.0001")  # 1e-4 currency units


def to_decimal(value: NumberLike) -> Decimal:
    """Convert numeric input deterministically to Decimal via string for floats."""
    if isinstance(value, Decimal):
        return value
    if isinstance(value, (int, str)):
        return Decimal(value)
    if isinstance(value, float):
        # Convert float via repr/str to avoid binary representation artifacts
        return Decimal(str(value))
    raise TypeError(f"Unsupported numeric type: {type(value).__name__}")


def quantize_price(value: Decimal) -> Decimal:
    """Quantize price/percentage to 8 decimal places using ROUND_HALF_EVEN."""
    with localcontext(FINANCIAL_CONTEXT):
        return value.quantize(PRICE_QUANT, rounding=ROUND_HALF_EVEN)


def quantize_rate(value: Decimal) -> Decimal:
    """Quantize yield/rate to 10 decimal places using ROUND_HALF_EVEN."""
    with localcontext(FINANCIAL_CONTEXT):
        return value.quantize(RATE_QUANT, rounding=ROUND_HALF_EVEN)


def quantize_cash(value: Decimal) -> Decimal:
    """Quantize cash amount to 4 decimal places using ROUND_HALF_EVEN."""
    with localcontext(FINANCIAL_CONTEXT):
        return value.quantize(CASH_QUANT, rounding=ROUND_HALF_EVEN)


def dec_pow(base: Decimal, exp: Decimal) -> Decimal:
    """Compute base ** exp deterministically under FINANCIAL_CONTEXT."""
    with localcontext(FINANCIAL_CONTEXT):
        if base <= ZERO:
            raise ValueError(f"Base must be positive for fractional power, got {base}")
        if exp == ZERO:
            return ONE
        if exp == exp.to_integral_value():
            return base ** int(exp)
        # exp(exp * ln(base)) uses Decimal's exact arbitrary-precision transcendental ops
        return (exp * base.ln()).exp()
