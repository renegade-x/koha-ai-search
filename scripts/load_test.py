"""Small load generator for TC-31 (sequential latency) and TC-32 (concurrency).

Library use (from tests):   run_sequential(adapter, n=60) / run_load(adapter, 20, 5)
Command line (real catalog and configured provider):
    python scripts/load_test.py --threads 10 --requests 10
Numbers printed are measured on this machine; they are not targets.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

QUERIES = [
    "water",
    "safe drinking water in cities",
    "history of rome",
    "cooking with vegetables",
    "python programming",
    "books about the ocean for children",
    "law",
    "gardening",
    "introduction to physics",
    "music theory",
]


def percentile(values: list[float], pct: float) -> float:
    """Nearest-rank percentile (pct in 0..100). Documented in docs/TEST_PLAN.md."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, int(-(-pct * len(ordered) // 100)))  # ceil(pct/100 * n)
    return round(ordered[rank - 1], 3)


def _summary(latencies: list[float], errors: int, fallbacks: int, run_ids: list[str]) -> dict:
    return {
        "requests": len(latencies) + errors,
        "errors": errors,
        "fallbacks": fallbacks,
        "unique_run_ids": len(set(run_ids)),
        "p50_ms": percentile(latencies, 50),
        "p95_ms": percentile(latencies, 95),
        "max_ms": round(max(latencies), 3) if latencies else 0.0,
        "mean_ms": round(statistics.fmean(latencies), 3) if latencies else 0.0,
    }


def run_sequential(adapter, n: int = 60, method: str = "D") -> dict:
    """n searches one after another; latency measured around adapter.search()."""
    latencies: list[float] = []
    run_ids: list[str] = []
    errors = fallbacks = 0
    for i in range(n):
        start = time.perf_counter()
        try:
            result = adapter.search({"query": QUERIES[i % len(QUERIES)], "method": method})
        except Exception:  # noqa: BLE001 - any error counts as a failed request
            errors += 1
            continue
        latencies.append((time.perf_counter() - start) * 1000)
        run_ids.append(result.run_id)
        fallbacks += int(result.fallback_used)
    return _summary(latencies, errors, fallbacks, run_ids)


def run_load(adapter, threads: int = 20, requests_per_thread: int = 5, method: str = "D") -> dict:
    """threads x requests_per_thread searches started at the same time."""
    latencies: list[float] = []
    run_ids: list[str] = []
    counters = {"errors": 0, "fallbacks": 0}
    lock = threading.Lock()
    barrier = threading.Barrier(threads)

    def worker(index: int) -> None:
        barrier.wait()
        for j in range(requests_per_thread):
            start = time.perf_counter()
            try:
                result = adapter.search(
                    {"query": QUERIES[(index + j) % len(QUERIES)], "method": method}
                )
            except Exception:  # noqa: BLE001
                with lock:
                    counters["errors"] += 1
                continue
            elapsed = (time.perf_counter() - start) * 1000
            with lock:
                latencies.append(elapsed)
                run_ids.append(result.run_id)
                counters["fallbacks"] += int(result.fallback_used)

    with ThreadPoolExecutor(max_workers=threads) as pool:
        list(pool.map(worker, range(threads)))
    return _summary(latencies, counters["errors"], counters["fallbacks"], run_ids)


def main() -> int:
    """Run against the real catalog and configured provider."""
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from kohasearch.app_factory import build_services
    from kohasearch.config import load_dotenv_file, load_settings

    parser = argparse.ArgumentParser()
    parser.add_argument("--threads", type=int, default=10)
    parser.add_argument("--requests", type=int, default=10)
    parser.add_argument("--sequential", type=int, default=60)
    args = parser.parse_args()
    load_dotenv_file()
    services = build_services(load_settings())
    cold = services.adapter.warm_up()
    report = {
        "cold_start_ms": cold,
        "sequential": run_sequential(services.adapter, args.sequential),
        "concurrent": run_load(services.adapter, args.threads, args.requests),
    }
    print(json.dumps(report, indent=2))
    services.adapter.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
