"""Check of the maintenance interval M of strategy PM2 (bearing F1).

PM2 renews the bearing at a fixed age M, or after a failure if it fails first. Common practice
quotes preventive replacement at 30 000 to 40 000 h; the configuration takes M = 40 000 h. This
script checks that value in two ways, before the strategy comparison:

1. 12-year compressor life (validation set): PM2 is simulated for every maintenance interval
   from 30 000 to 100 000 h in steps of 5 000 h (100 000 h is the design life of the bearings).
   All intervals run on the same realizations, so the differences come from M alone. Next to the
   cost, the probability that a bearing fails before M (fitted Weibull) shows the risk taken.
2. Steady state (age replacement model): the long-run cost per hour of an endless chain of
   bearings, for M up to 200 000 h,
       cost rate(M) = (Cp R(M) + Cf F(M)) / integral of R(t) from 0 to M,
   with R the fitted Weibull reliability, F = 1 - R, Cp the cost of a planned replacement and
   Cf the cost of a failure (repair, downtime, quench), both taken from the simulation.

The 12-year life starts with a new bearing and uses about one bearing, so it has fewer failures
than the steady state and its cost hardly depends on M. The steady state shows where the
interval matters: a short M pays for many bearings, a long M for many failures.

Run from the src folder (after fit_model):  python -m f1_bearing.pm2_optimization
Writes to data/fit: f1_pm2_optimization.csv (12-year life, one row per interval),
f1_pm2_age_replacement.csv (steady-state curve) and f1_pm2_optimization.png.
"""
import csv
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy.integrate import quad

from config import config_common as C
from config import config_f1 as F
from f1_bearing.maintenance_policy import pm2_strategy
from f1_bearing.strategy_optimization import VALIDATION_STREAM, realization_seeds, simulate_strategy, summary_row
from maintenance_reports import CORRECTIVE_ACTIVITIES, PLANNED_REPLACEMENT_ACTIVITIES

FIT_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "fit"

# maintenance intervals M of the 12-year simulation (h)
MAINTENANCE_INTERVALS = np.arange(30_000, 100_001, 5_000)

# maintenance intervals M of the steady-state model (h): beyond the system lifetime as well
MODEL_INTERVALS = np.arange(5_000, 200_001, 1_000)


def write_csv(file, rows):
    with open(file, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def fitted_weibull():
    """Shape beta and scale alpha (h) of the bearing life, as estimated by fit_model."""
    with open(FIT_DIR / "f1_fit.csv", newline="") as f:
        estimated = {row["parameter"]: float(row["estimated"]) for row in csv.DictReader(f)}
    return estimated["Weibull shape beta"], estimated["Weibull scale alpha (h)"]


def mean_cost_split(realizations):
    """Mean cost of the planned replacements and of the failures (repair, downtime, quench) per compressor life."""
    planned_cost = 0
    corrective_cost = 0
    for realization in realizations:
        for report in realization["maintenance_reports"]:
            if report["maintenance_activity"] in PLANNED_REPLACEMENT_ACTIVITIES:
                planned_cost = planned_cost + report["cost_total"]
            if report["maintenance_activity"] in CORRECTIVE_ACTIVITIES:
                corrective_cost = corrective_cost + report["cost_total"]
    n = len(realizations)
    return round(planned_cost / n, 0), round(corrective_cost / n, 0)


def age_replacement(beta, alpha, cost_planned, cost_failure):
    """Steady-state cost of age replacement, per system lifetime, for every M of MODEL_INTERVALS."""
    def reliability(t):
        return np.exp(-(t / alpha) ** beta)

    model = []
    for M in MODEL_INTERVALS:
        mean_cycle_h = quad(reliability, 0, M)[0]      # mean time between two renewals
        preventive = cost_planned * reliability(M) / mean_cycle_h * C.SYSTEM_LIFETIME_H
        corrective = cost_failure * (1 - reliability(M)) / mean_cycle_h * C.SYSTEM_LIFETIME_H
        model.append({"M_h": int(M), "preventive_cost": round(preventive, 0),
                      "corrective_cost": round(corrective, 0), "total_cost": round(preventive + corrective, 0)})
    return model


def figure(interval_results, best, common, failure_probability, model, model_best, file):
    """Left: 12-year life, cost and failure probability against M. Right: steady-state age replacement."""
    M_kh = np.array([r["M_h"] for r in interval_results]) / 1000
    cost = np.array([r["mean_cost"] for r in interval_results])
    se = np.array([r["se_cost"] for r in interval_results])

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.8))

    # left: the risk grows with M, the cost hardly moves
    ax1.bar(M_kh, failure_probability, width=3.5, color="#C0392B", alpha=0.35,
            label="P(bearing fails before M), fitted Weibull")
    ax1.set_ylim(0, 1)
    ax1.set_xlabel("maintenance interval M (1000 h)")
    ax1.set_ylabel("probability of failure before M")
    ax1.set_title("12-year compressor life (validation set)")

    ax_cost = ax1.twinx()
    ax_cost.plot(M_kh, cost, color="#3A6EA5", marker="o", ms=4, label="mean cost, 12-year Monte Carlo")
    ax_cost.fill_between(M_kh, cost - 1.96 * se, cost + 1.96 * se, color="#3A6EA5", alpha=0.15,
                         label="95 % interval of the mean")
    ax_cost.axhline(best["mean_cost"], color="#2E9E6B", ls="--", lw=1.2,
                    label=f"lowest cost: M = {best['M_h'] / 1000:.0f} kh, {best['mean_cost']:,.0f} CHF")
    ax_cost.axhline(common["mean_cost"], color="#6C7A89", ls=":", lw=1.5,
                    label=f"common practice: M = {common['M_h'] / 1000:.0f} kh, {common['mean_cost']:,.0f} CHF")
    ax_cost.set_ylim(0, 1.3 * cost.max())
    ax_cost.set_ylabel("mean cost per compressor life (CHF)")
    ax_cost.yaxis.set_major_formatter("{x:,.0f}")

    handles_bars, labels_bars = ax1.get_legend_handles_labels()
    handles_cost, labels_cost = ax_cost.get_legend_handles_labels()
    ax1.legend(handles_cost + handles_bars, labels_cost + labels_bars, fontsize=8,
               loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2, frameon=False)

    # right: steady state, where the interval matters
    model_kh = np.array([m["M_h"] for m in model]) / 1000
    ax2.plot(model_kh, [m["preventive_cost"] for m in model], color="#3A6EA5",
             label="preventive: planned replacements")
    ax2.plot(model_kh, [m["corrective_cost"] for m in model], color="#C0392B",
             label="corrective: failures (repair, downtime, quench)")
    ax2.plot(model_kh, [m["total_cost"] for m in model], color="#2E9E6B", lw=2.2, label="total")
    ax2.axhline(model_best["total_cost"], color="#2E9E6B", ls="--", lw=1.2,
                label=f"optimum: M = {model_best['M_h'] / 1000:.0f} kh, {model_best['total_cost']:,.0f} CHF")
    ax2.plot(model_best["M_h"] / 1000, model_best["total_cost"], "v", color="#2E9E6B", ms=9)
    ax2.axvline(C.SYSTEM_LIFETIME_H / 1000, color="#333333", ls=":", lw=1)
    ax2.text(C.SYSTEM_LIFETIME_H / 1000 + 3, 185_000, "system lifetime", fontsize=8, color="#333333")
    ax2.set_xlim(0, MODEL_INTERVALS[-1] / 1000)
    ax2.set_ylim(0, 200_000)
    ax2.yaxis.set_major_formatter("{x:,.0f}")
    ax2.set_xlabel("maintenance interval M (1000 h)")
    ax2.set_ylabel(f"long-run cost per {C.SYSTEM_LIFETIME_H:,} h (CHF)")
    ax2.set_title("Age replacement, steady state (fitted Weibull)")
    ax2.legend(fontsize=8, loc="upper center", bbox_to_anchor=(0.5, -0.15), ncol=2, frameon=False)

    fig.tight_layout()
    fig.savefig(file, dpi=150)
    plt.show()                     # shows the figure; the script ends when the window is closed


if __name__ == "__main__":
    beta, alpha = fitted_weibull()

    # 1. 12-year compressor life: the same validation realizations for every maintenance interval
    validation_seeds = realization_seeds(VALIDATION_STREAM, C.N_VALIDATION)
    interval_results = []
    for M in MAINTENANCE_INTERVALS:
        realizations = simulate_strategy(pm2_strategy, validation_seeds, replacement_age_h=M)
        row = summary_row("PM2", realizations)
        row["M_h"] = int(M)
        row["mean_planned_cost"], row["mean_corrective_cost"] = mean_cost_split(realizations)
        interval_results.append(row)
        print(f"M {M:>7,} h   cost {row['mean_cost']:>9,.0f} ± {row['se_cost']:>5,.0f}"
              f"   failures {row['mean_corrective']:.2f}   planned {row['mean_planned']:.2f}")

    best = min(interval_results, key=lambda r: r["mean_cost"])
    for row in interval_results:                       # the row of the common-practice M
        if row["M_h"] == F.F1_PM2_REPLACEMENT_AGE_H:
            common = row
    print(f"\n12-year life:  lowest cost at M = {best['M_h']:,} h, {best['mean_cost']:,.0f} CHF;"
          f"  common practice M = {common['M_h']:,} h, {common['mean_cost']:,.0f} CHF")

    # 2. steady state: cost of one planned replacement and of one failure, from the simulation
    planned_cost = sum(r["mean_planned_cost"] for r in interval_results)
    n_planned = sum(r["mean_planned"] for r in interval_results)
    corrective_cost = sum(r["mean_corrective_cost"] for r in interval_results)
    n_failures = sum(r["mean_corrective"] for r in interval_results)
    cost_planned = planned_cost / n_planned
    cost_failure = corrective_cost / n_failures
    model = age_replacement(beta, alpha, cost_planned, cost_failure)
    model_best = min(model, key=lambda m: m["total_cost"])
    print(f"steady state:  Cp = {cost_planned:,.0f} CHF, Cf = {cost_failure:,.0f} CHF,"
          f"  optimum M = {model_best['M_h']:,} h, {model_best['total_cost']:,.0f} CHF per {C.SYSTEM_LIFETIME_H:,} h")

    write_csv(FIT_DIR / "f1_pm2_optimization.csv", interval_results)
    write_csv(FIT_DIR / "f1_pm2_age_replacement.csv", model)
    print(f"written to {FIT_DIR}")

    failure_probability = 1 - np.exp(-(MAINTENANCE_INTERVALS / alpha) ** beta)
    figure(interval_results, best, common, failure_probability, model, model_best,
           FIT_DIR / "f1_pm2_optimization.png")
