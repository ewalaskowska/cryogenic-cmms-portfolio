"""Comparison of the maintenance strategies of bearing F1 on the test set.

Each strategy (CM, PM1, PM2, CBM) generates N_TEST realizations of one compressor over the system
lifetime. Realization i of every strategy starts from the same first bearing and the same random
stream, so the strategies are compared on the same bearings: the differences in the results come
from the strategies, not from the luck of the draw.

Run from the src folder:  python -m f1_bearing.strategy_optimization
Writes data/strategy_comparison.csv: one row per strategy (means over the realizations).
"""
import csv
from pathlib import Path

import numpy as np

from config import config_common as C
from f1_bearing.maintenance_policy import STRATEGIES
from f1_bearing.degradation_generator import one_cycle

OUT_FILE = Path(__file__).resolve().parent.parent.parent / "data" / "strategy_comparison.csv"

# index of the test stream among the data sets, as in rng.py ("train", "validation", "test")
TEST_STREAM = 2


def realization_seeds(n):
    """One independent random stream per realization of the test set.

    The test stream of rng.py (same RANDOM_SEED) is split into n child streams. Every strategy
    gets the same child stream for realization i, so it starts from the same first bearing."""
    test_seed = np.random.SeedSequence(C.RANDOM_SEED).spawn(3)[TEST_STREAM]
    return test_seed.spawn(n)


def simulate_strategy(strategy, seeds):
    """All realizations of one strategy on the test set: a list of realization dictionaries."""
    realizations = []
    for seed in seeds:
        rng = np.random.default_rng(seed)          # the same stream for every strategy
        path = one_cycle(rng)                      # first bearing of this realization
        realization = strategy(path, rng)
        realization["HI"] = None                   # the hourly H1 is not needed for the comparison (memory)
        realizations.append(realization)
    return realizations


def summary_row(name, realizations):
    """Means over the realizations of one strategy, with the standard error of the mean cost."""
    costs = np.array([r["total_cost"] for r in realizations])
    n = costs.size
    row = {
        "strategy": name,
        "mean_cost": round(costs.mean(), 0),
        "se_cost": round(costs.std(ddof=1) / np.sqrt(n), 0),       # standard error of the mean
        "mean_bearings": round(np.mean([r["n_items"] for r in realizations]), 2),
        "mean_corrective": round(np.mean([r["n_corrective"] for r in realizations]), 2),
        "mean_planned": round(np.mean([r["n_planned"] for r in realizations]), 2),
        "mean_service": round(np.mean([r["n_service"] for r in realizations]), 2),
        "mean_quench": round(np.mean([r["n_quench"] for r in realizations]), 2),
        "mean_downtime_h": round(np.mean([r["total_downtime_h"] for r in realizations]), 0),
        "mean_availability": round(np.mean([r["availability"] for r in realizations]), 5),
    }
    return row


if __name__ == "__main__":
    seeds = realization_seeds(C.N_TEST)
    rows = []
    for name, strategy in STRATEGIES.items():
        realizations = simulate_strategy(strategy, seeds)
        rows.append(summary_row(name, realizations))

    # table on the screen
    print(f"{C.N_TEST} realizations of {C.SYSTEM_LIFETIME_YEARS} years per strategy\n")
    print(f"{'strategy':<9}{'cost':>10}{'± SE':>8}{'bearings':>10}{'failures':>10}"
          f"{'planned':>9}{'services':>10}{'quench':>8}{'downtime h':>12}{'availability':>14}")
    for r in rows:
        print(f"{r['strategy']:<9}{r['mean_cost']:>10,.0f}{r['se_cost']:>8,.0f}{r['mean_bearings']:>10.2f}"
              f"{r['mean_corrective']:>10.2f}{r['mean_planned']:>9.2f}{r['mean_service']:>10.2f}"
              f"{r['mean_quench']:>8.2f}{r['mean_downtime_h']:>12,.0f}{r['mean_availability']:>14.5f}")

    best = min(rows, key=lambda r: r["mean_cost"])
    print(f"\nlowest mean cost: {best['strategy']}")

    # the same table to a file, for the README and Power BI
    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"written to {OUT_FILE}")
