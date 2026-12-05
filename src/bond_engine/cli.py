"""One-command CLI entrypoint for pricing, elasticity analysis, and benchmarking."""

from __future__ import annotations

import argparse
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any, Dict, List

from bond_engine.batch import BatchJob, BatchPricingEngine
from bond_engine.calendar import BusinessDayConvention
from bond_engine.daycount import DayCountConvention
from bond_engine.elasticity import DemandElasticityAnalyzer
from bond_engine.models import (
    BondTermSheet,
    CallPutOption,
    CouponType,
    DemandCurveSpec,
    DemandModelType,
    MarketCurve,
    OptionType,
)
from bond_engine.pricer import BondPricer


def _parse_date(val: str) -> date:
    return date.fromisoformat(val)


def _load_curve(raw: Dict[str, Any]) -> MarketCurve:
    pts = tuple((Decimal(str(t)), Decimal(str(r))) for t, r in raw["points"])
    return MarketCurve(
        curve_id=raw["curve_id"],
        as_of_date=_parse_date(raw["as_of_date"]),
        points=pts,
        interpolation=raw.get("interpolation", "LINEAR"),
    )


def _load_term_sheet(raw: Dict[str, Any]) -> BondTermSheet:
    steps = tuple((_parse_date(d), Decimal(str(r))) for d, r in raw.get("step_schedule", []))
    amort = tuple(
        (_parse_date(d), Decimal(str(p))) for d, p in raw.get("amortization_schedule", [])
    )
    opts = tuple(
        CallPutOption(
            exercise_date=_parse_date(o["exercise_date"]),
            strike_price_pct=Decimal(str(o["strike_price_pct"])),
            option_type=OptionType(o.get("option_type", "CALL")),
        )
        for o in raw.get("call_put_schedule", [])
    )
    return BondTermSheet(
        bond_id=raw["bond_id"],
        issue_date=_parse_date(raw["issue_date"]),
        maturity_date=_parse_date(raw["maturity_date"]),
        face_value=Decimal(str(raw.get("face_value", "100"))),
        coupon_rate=Decimal(str(raw.get("coupon_rate", "0"))),
        frequency=int(raw.get("frequency", 2)),
        day_count=DayCountConvention(raw.get("day_count", "ACT/365")),
        business_day_convention=BusinessDayConvention(
            raw.get("business_day_convention", "MODIFIED_FOLLOWING")
        ),
        coupon_type=CouponType(raw.get("coupon_type", "FIXED")),
        step_schedule=steps,
        amortization_schedule=amort,
        floating_spread=Decimal(str(raw.get("floating_spread", "0"))),
        cap_rate=Decimal(str(raw["cap_rate"])) if raw.get("cap_rate") is not None else None,
        floor_rate=Decimal(str(raw["floor_rate"])) if raw.get("floor_rate") is not None else None,
        first_coupon_date=_parse_date(raw["first_coupon_date"])
        if raw.get("first_coupon_date")
        else None,
        penultimate_coupon_date=_parse_date(raw["penultimate_coupon_date"])
        if raw.get("penultimate_coupon_date")
        else None,
        call_put_schedule=opts,
        credit_spread_bps=Decimal(str(raw.get("credit_spread_bps", "0"))),
    )


def run_pipeline(input_path: Path, benchmark_size: int = 10000) -> Dict[str, Any]:
    payload = json.loads(input_path.read_text(encoding="utf-8"))
    settlement_date = _parse_date(payload["settlement_date"])
    curve = _load_curve(payload["market_curve"])
    terms = [_load_term_sheet(item) for item in payload["bonds"]]

    pricer = BondPricer()
    elasticity_analyzer = DemandElasticityAnalyzer(pricer=pricer)

    priced_bonds: List[Dict[str, Any]] = []
    for term in terms:
        res = pricer.price(term, settlement_date, market_curve=curve)
        priced_bonds.append(
            {
                "bond_id": res.bond_id,
                "dirty_price": str(res.dirty_price),
                "clean_price": str(res.clean_price),
                "accrued_interest": str(res.accrued_interest),
                "dirty_price_pct": str(res.dirty_price_pct),
                "clean_price_pct": str(res.clean_price_pct),
                "ytm_pct": str((res.ytm * Decimal("100")).quantize(Decimal("0.0001"))),
                "ytw_pct": str((res.ytw * Decimal("100")).quantize(Decimal("0.0001"))),
                "modified_duration": str(res.modified_duration),
                "convexity": str(res.convexity),
                "dv01": str(res.dv01),
                "cash_flow_count": len(res.cash_flows),
            }
        )

    # Elasticity analysis on first bond if demand_spec provided
    elasticity_summary: List[Dict[str, Any]] = []
    if "demand_spec" in payload and terms:
        ds = payload["demand_spec"]
        spec = DemandCurveSpec(
            model_type=DemandModelType(ds["model_type"]),
            reference_price_pct=Decimal(str(ds["reference_price_pct"])),
            reference_quantity=Decimal(str(ds["reference_quantity"])),
            elasticity=Decimal(str(ds["elasticity"])),
        )
        base_res = pricer.price(terms[0], settlement_date, market_curve=curve)
        ladder = elasticity_analyzer.sweep_yield_ladder(
            terms[0], settlement_date, base_res.ytm, spec
        )
        for item in ladder:
            elasticity_summary.append(
                {
                    "quoted_price_pct": str(item.quoted_price_pct),
                    "quoted_yield_pct": str(
                        (item.quoted_yield * Decimal("100")).quantize(Decimal("0.0001"))
                    ),
                    "quantity_demanded": str(item.quantity_demanded),
                    "point_elasticity": str(item.point_elasticity),
                    "gross_proceeds": str(item.gross_proceeds),
                }
            )

    # Throughput benchmark
    batch_report_dict: Dict[str, Any] = {}
    if benchmark_size > 0 and terms:
        jobs = [
            BatchJob(term=terms[i % len(terms)], settlement_date=settlement_date, market_curve=curve)
            for i in range(benchmark_size)
        ]
        engine = BatchPricingEngine()
        _, report = engine.price_batch(jobs, parallel=True)
        batch_report_dict = {
            "total_bonds": report.total_bonds,
            "workers": report.workers,
            "total_seconds": report.total_seconds,
            "throughput_bonds_per_sec": report.throughput_bonds_per_sec,
            "p50_ms": report.p50_ms,
            "p95_ms": report.p95_ms,
            "p99_ms": report.p99_ms,
        }

    return {
        "settlement_date": settlement_date.isoformat(),
        "curve_id": curve.curve_id,
        "priced_bonds": priced_bonds,
        "elasticity_ladder": elasticity_summary,
        "benchmark": batch_report_dict,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Yubi High-Precision Bond Pricing Engine CLI")
    parser.add_argument("--input", type=Path, required=True, help="Path to JSON portfolio file")
    parser.add_argument(
        "--benchmark", type=int, default=10000, help="Number of bonds for throughput benchmark"
    )
    args = parser.parse_args()

    output = run_pipeline(args.input, benchmark_size=args.benchmark)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
