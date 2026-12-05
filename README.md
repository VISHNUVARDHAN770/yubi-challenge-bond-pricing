# Yubi Engineering Campus Challenge — Problem 1: High-Precision Bond Pricing Engine

A deterministic, high-throughput fixed-income bond pricing, cash-flow schedule, and demand elasticity engine built for institutional and wealth-tech fixed-income workflows (Yubi / Yubi Wealth).

## Architecture Overview

```
data/sample_portfolio.json
        │
        ▼
  cli.py / BatchPricingEngine (4-worker ProcessPoolExecutor)
        │
        ├──► schedule.py    (Bullet, Amortizing, Step-Up, ZCB, FRN + Stubs)
        │       └── calendar.py  (HolidayCalendar, EOM, Modified Following)
        │       └── daycount.py  (ACT/365, ACT/360, 30/360, 30E/360, ACT/ACT ISDA & ICMA)
        ├──► market_data.py (Linear & Log-Linear DF Curve Interpolation + Credit Spread)
        ├──► pricer.py      (28-digit Decimal PV, Float-Seeded Newton-Raphson + Bisection YTM/YTW, Duration, Convexity, DV01)
        └──► elasticity.py  (Iso-Elastic & Linear RFQ Demand Elasticity + Yield Ladder)
```

## Repository Structure

- `src/bond_engine/` — Modular, zero-external-dependency pricing core (`precision.py`, `calendar.py`, `daycount.py`, `models.py`, `schedule.py`, `market_data.py`, `pricer.py`, `elasticity.py`, `batch.py`, `cli.py`).
- `tests/` — Automated unit, edge-case, and invariant verification suite (`test_daycount.py`, `test_schedule.py`, `test_pricer.py`, `test_elasticity.py`, `test_invariants.py`).
- `data/sample_portfolio.json` — Representative INR market curve, 6 complex bond term sheets, and RFQ demand elasticity spec.
- `SUBMISSION.md` — Technical engineering report (<= 800 words).
- `Dockerfile` & `pyproject.toml` — Pinned, reproducible container and build configuration.

## One-Command Execution

### Option A: Docker (Recommended for Reproducibility)
```bash
docker build -t yubi-bond-pricing-engine:latest . && docker run --rm yubi-bond-pricing-engine:latest
```

### Option B: Make / Local Python (>= 3.11)
```bash
make run
```
Or directly on Windows PowerShell:
```powershell
$env:PYTHONPATH="src"; python -m pytest; python -m bond_engine.cli --input data/sample_portfolio.json --benchmark 10000
```
