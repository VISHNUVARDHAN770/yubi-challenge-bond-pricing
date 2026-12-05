"""High-throughput deterministic batch pricing and latency benchmarking."""

from __future__ import annotations

import os
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Iterable, List, Optional, Sequence, Tuple

from bond_engine.models import BondTermSheet, MarketCurve, PricingResult
from bond_engine.pricer import BondPricer


@dataclass(frozen=True)
class BatchJob:
    term: BondTermSheet
    settlement_date: date
    market_curve: Optional[MarketCurve] = None
    flat_yield: Optional[Decimal] = None


@dataclass(frozen=True)
class BenchmarkReport:
    total_bonds: int
    workers: int
    total_seconds: float
    throughput_bonds_per_sec: float
    p50_ms: float
    p95_ms: float
    p99_ms: float


def _worker_price_chunk(chunk: Sequence[BatchJob]) -> List[Tuple[PricingResult, float]]:
    pricer = BondPricer()
    out: List[Tuple[PricingResult, float]] = []
    for job in chunk:
        t0 = time.perf_counter()
        res = pricer.price(
            job.term,
            job.settlement_date,
            market_curve=job.market_curve,
            flat_yield=job.flat_yield,
        )
        dt_ms = (time.perf_counter() - t0) * 1000.0
        out.append((res, dt_ms))
    return out


def _percentile(sorted_vals: Sequence[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, max(0, int(round((pct / 100.0) * (len(sorted_vals) - 1)))))
    return sorted_vals[idx]


class BatchPricingEngine:
    """Deterministic single- or multi-process batch bond pricer."""

    def __init__(self, workers: Optional[int] = None) -> None:
        self.workers = workers if workers is not None else min(4, os.cpu_count() or 1)

    def price_batch(
        self, jobs: Sequence[BatchJob], parallel: bool = True
    ) -> Tuple[List[PricingResult], BenchmarkReport]:
        t_start = time.perf_counter()

        if not jobs:
            return [], BenchmarkReport(0, 1, 0.0, 0.0, 0.0, 0.0, 0.0)

        if not parallel or self.workers <= 1 or len(jobs) < 200:
            raw = _worker_price_chunk(jobs)
            workers_used = 1
        else:
            chunk_size = max(1, (len(jobs) + self.workers - 1) // self.workers)
            chunks = [jobs[i : i + chunk_size] for i in range(0, len(jobs), chunk_size)]
            raw = []
            with ProcessPoolExecutor(max_workers=self.workers) as pool:
                for chunk_res in pool.map(_worker_price_chunk, chunks):
                    raw.extend(chunk_res)
            workers_used = self.workers

        total_sec = time.perf_counter() - t_start
        results = [r for r, _ in raw]
        latencies = sorted(ms for _, ms in raw)
        throughput = len(jobs) / total_sec if total_sec > 0 else 0.0

        report = BenchmarkReport(
            total_bonds=len(jobs),
            workers=workers_used,
            total_seconds=round(total_sec, 4),
            throughput_bonds_per_sec=round(throughput, 2),
            p50_ms=round(_percentile(latencies, 50.0), 4),
            p95_ms=round(_percentile(latencies, 95.0), 4),
            p99_ms=round(_percentile(latencies, 99.0), 4),
        )
        return results, report
