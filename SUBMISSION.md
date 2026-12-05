**Submission Header:** Problem 1 – High-Precision Bond Pricing Engine  
**Candidate Name:** Ganjikunta Vishnu Vardhan  
**Institution & Roll Identifier:** VIT-AP University | 23BCE9700  
**GitHub Repository Link:** https://github.com/VISHNUVARDHAN770/yubi-challenge-bond-pricing.git  
**Target Commit Hash:** Frozen HEAD on main (submitted to coordinator) 

## 1. Problem Definition
Institutional fixed-income platforms like Yubi Wealth require deterministic, sub-pip pricing across heterogeneous debt instruments—bullet NCDs, amortizing NBFC bonds, step-up infrastructure bonds, zero-coupon debentures, floating-rate notes, and callable bonds with stub periods. Floating-point drift, inconsistent day-count conventions, or uncalibrated yield solvers break accounting parity (`dirty = clean + accrued`) and distort RFQ demand quotes.

## 2. Solution Approach with Usecase
From a wealth-desk or RFQ platform user’s perspective:
1. **Ingest:** Load an INR yield curve (`MarketCurve`), bond term sheets (`BondTermSheet`), and investor demand parameters (`DemandCurveSpec`).
2. **Schedule Generation:** Deterministically expand coupon/principal dates using `HolidayCalendar`, End-of-Month rules, and business-day adjustments.
3. **Valuation & Risk:** Price each instrument off the curve + credit spread, solve YTM/YTW, and compute Macaulay/Modified Duration, Convexity, and DV01.
4. **Elasticity Sweep:** Evaluate investor demand, point elasticity, and gross proceeds across a yield-shift ladder (`-50 bps` to `+50 bps`).

**Key Decision Trade-Off:** Selected Python 28-digit `Decimal` (`ROUND_HALF_EVEN`) over IEEE-754 `float64` to guarantee exact financial parity, accepting ~18 ms median per-bond latency (mitigated via float-seeded warm-starts and multi-process batching).

## 3. User Interface Design
Provided a zero-dependency deterministic JSON CLI (`bond_engine.cli`) outputting structured pricing, cash-flow counts, risk Greeks, yield-ladder elasticity, and batch latency percentiles (`p50`, `p95`, `p99`), plus a single-command Docker/Makefile runner.

## 4. System Architecture & Technical Approach
- **Precision Layer (`precision.py`):** 28-digit `FINANCIAL_CONTEXT` with banker's rounding (`1e-8` price, `1e-10` rate, `1e-4` cash) and an integer-exponent fast path in `dec_pow`.
- **Day-Count & Calendars (`daycount.py`, `calendar.py`):** Exact `ACT/365`, `ACT/360`, `30/360`, `30E/360`, `ACT/ACT_ISDA` (leap-year split), and `ACT/ACT_ICMA` (reference-period scaled).
- **Root-Finding (`pricer.py`):** Hybrid solver—IEEE-754 Newton-Raphson computes a `1e-10` warm-start in microseconds, followed by 28-digit `Decimal` Newton-Raphson polishing and a safeguarded bisection fallback (`[-50%, +2000%]` bracket) for distressed/negative-yield bonds.
- **Elasticity (`elasticity.py`):** Supports Iso-Elastic ($Q = Q_0 (P/P_0)^{\varepsilon_d}$) and Linear ($Q = Q_0 + s(P - P_0)$) demand models with marginal revenue and revenue-maximizing price derivation.
- **Batching (`batch.py`):** Immutable frozen dataclasses allow lock-free `ProcessPoolExecutor` sharding.

## 5. Invariants, Concurrency & Edge Conditions
Verified via automated `pytest` suites (`tests/test_invariants.py`):
- **Accounting Parity:** `|clean + accrued - dirty| <= 1e-8` across all 6 day-count conventions.
- **Round-Trip Parity:** `|price(ytm(P)) - P| <= 1e-6`.
- **Monotonicity & Convexity:** Strict $\partial P / \partial y < 0$ and 2nd-order Taylor bound within `O(dy^3)`.
- **Notional Conservation:** Amortizing principal repayments sum to `face_value` with exact final-period residual adjustment.
- **Concurrency Determinism:** Multi-process batch results are bit-for-bit identical to single-process execution.
- **Edge Cases:** Leap-year ISDA splits, EOM Feb-29 shifts, short first stubs, distressed bonds at 25% of par, negative yields, and callable YTW.

## 6. Empirical Benchmarks & Performance Metrics
**Environment:** Windows 11, Python 3.13.3, 4-worker `ProcessPoolExecutor`, `data/sample_portfolio.json` (6 heterogeneous bonds replicated to 10,000 jobs).
- **Throughput:** `132.08 bonds/sec` (`75.7137 s` total for 10,000 bonds—well within the 180 s limit).
- **Latency Percentiles:** `p50 = 18.0625 ms`, `p95 = 93.5482 ms`, `p99 = 134.4823 ms`.
- **Optimization Gain:** Float-seeded Newton-Raphson + integer-exponent fast path reduced 10k-bond runtime from `110.91 s` (`90.16 bonds/sec`) to `75.71 s` (`132.08 bonds/sec`, **+46.5% throughput**).

## 7. Trade-Off Analysis & Scalability Limits
- **Trade-Off:** Pure-stdlib 28-digit `Decimal` eliminates C-extension build fragility and floating-point drift at the cost of transcendental `ln()/exp()` overhead on fractional tenors.
- **10x Bottleneck:** At 100,000+ bonds/batch, `Decimal.ln()/exp()` in `price_from_curve` and IPC pickling become CPU-bound.
- **Remediation:** Move core discount-factor kernels to Rust (`rust_decimal` + `PyO3` / SIMD) or scaled `int64` fixed-point arithmetic over shared-memory Arrow buffers, plus curve-tenor memoization.

## 8. AI Assistance Audit Log (Mandatory)
- **Tools Used:** Antigravity (Gemini 4 Hydrogen).
- **Flawed Logic Diagnosed & Fixed:** Initial AI-generated `solve_yield` ran all 15–20 Newton-Raphson iterations in 28-digit `Decimal` with transcendental `ln()/exp()`, causing a 10,000-bond batch to take `110.91 s` (borderline for container limits) and risking non-convergence on flat derivatives. **Fix:** Added an IEEE-754 float warm-start to `1e-10`, integer-exponent fast path in `dec_pow`, and a safeguarded bisection fallback, boosting throughput by 46.5% while preserving exact 28-digit `Decimal` convergence.
