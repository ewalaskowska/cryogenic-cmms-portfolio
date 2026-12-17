"""F1: validation of the fitted degradation model on new bearings (validation data set).

The parameters estimated by fit_model.py on the training data (data/fit/f1_fit.csv) are checked on
N_VALIDATION new bearings from the "validation" random stream, never used in the fit:

1. Life (Weibull): L10, median and mean of the observed failure times against the fitted model
   (and the assumed model, as a reference), and the two distribution functions on one plot.
2. Degradation path (gamma process): for bands of relative age r = t / T_F, the share of the
   observed damage values (monthly mean of H1 - h0) inside the 90 % interval predicted by the
   model, Gamma(gamma * r**p, lambda). A model that describes the scatter of the paths well gives
   about 90 %; too narrow predicted intervals give less.

Run from the src folder:  python -m f1_bearing.validate_model
Writes data/fit/f1_validation.csv (the numbers) and data/fit/f1_validation.png (the two plots).
"""
import csv
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                                  # write the figure to a file, no window
import matplotlib.pyplot as plt
import numpy as np
import scipy.stats as stats

from config import config_common as C
from config import config_f1 as F
from f1_bearing.degradation_generator import one_cycle
from f1_bearing.train import MONTH_H, monthly_mean
from rng import get_rng

ROOT = Path(__file__).resolve().parent.parent.parent
FIT_FILE = ROOT / "data" / "fit" / "f1_fit.csv"
OUT_CSV = ROOT / "data" / "fit" / "f1_validation.csv"
OUT_PNG = ROOT / "data" / "fit" / "f1_validation.png"

AGE_BANDS = [(0.85, 0.90), (0.90, 0.95), (0.95, 1.00)]   # relative age bands of the path check (as in the fit)


def read_fit():
    """Estimated parameters from fit_model.py, by name."""
    with open(FIT_FILE, newline="") as f:
        return {row["parameter"]: float(row["estimated"]) for row in csv.DictReader(f)}


def validation_bearings(n=C.N_VALIDATION):
    """n new bearings from the validation stream: observed failure hour and monthly means of H1,
    exactly as in the training data."""
    rng = get_rng("validation")
    bearings = []
    for _ in range(n):
        c = one_cycle(rng)
        bearings.append({"failure_h": int(c["t_fail"]), "monthly": monthly_mean(c["H1"])})
    return bearings


def life_quantiles(beta, alpha):
    """L10, median and mean life (h) of a Weibull(alpha, beta)."""
    dist = stats.weibull_min(beta, scale=alpha)
    return {"L10": dist.ppf(0.10), "median": dist.ppf(0.50), "mean": dist.mean()}


def damage_by_relative_age(bearings, h0):
    """Observed damage (monthly mean of H1 - h0) and the relative age of each monthly value."""
    damage, relative_age = [], []
    for bearing in bearings:
        T = bearing["failure_h"]
        n = bearing["monthly"].size
        month_starts = np.arange(n) * MONTH_H
        month_ends = np.minimum(month_starts + MONTH_H, T)
        relative_age += list((month_starts + month_ends) / 2 / T)
        damage += list(bearing["monthly"] - h0)
    return np.array(damage), np.array(relative_age)


def coverage(damage, relative_age, p, gamma_, lambda_, low, high):
    """Share of the observed damage in the relative age band [low, high) that lies inside the 90 %
    interval of the model Gamma(gamma * r**p, lambda) at its own relative age."""
    in_band = (relative_age >= low) & (relative_age < high)
    r = relative_age[in_band]
    shape = gamma_ * r ** p
    lower = stats.gamma.ppf(0.05, shape, scale=1 / lambda_)
    upper = stats.gamma.ppf(0.95, shape, scale=1 / lambda_)
    inside = (damage[in_band] >= lower) & (damage[in_band] <= upper)
    return inside.mean(), in_band.sum()


if __name__ == "__main__":
    fit = read_fit()
    beta, alpha = fit["Weibull shape beta"], fit["Weibull scale alpha (h)"]
    h0, p = fit["healthy level h0 (mm/s)"], fit["degradation exponent p"]
    gamma_, lambda_ = fit["gamma (shape)"], fit["lambda (rate)"]

    bearings = validation_bearings()
    lives = np.array([bearing["failure_h"] for bearing in bearings], dtype=float)
    rows = []

    # 1. life: quantiles of the validation lives against the fitted and the assumed Weibull
    observed = {"L10": np.percentile(lives, 10), "median": np.median(lives), "mean": lives.mean()}
    fitted = life_quantiles(beta, alpha)
    assumed = life_quantiles(F.F1_WEIBULL_BETA, F.F1_WEIBULL_ALPHA_H)
    print(f"validation data: {lives.size} bearings\n")
    print(f"life (h)       {'validation':>12}{'fitted':>12}{'assumed':>12}")
    for q in ("L10", "median", "mean"):
        print(f"{q:<15}{observed[q]:>12,.0f}{fitted[q]:>12,.0f}{assumed[q]:>12,.0f}")
        rows.append({"check": f"life {q} (h)", "validation": round(observed[q]),
                     "fitted model": round(fitted[q]), "assumed model": round(assumed[q])})

    # 2. degradation path: coverage of the 90 % intervals, fitted and assumed parameters
    damage, relative_age = damage_by_relative_age(bearings, h0)
    print(f"\ndamage path: share of the validation damage inside the 90 % interval of the model")
    print(f"relative age   {'n':>7}{'fitted':>12}{'assumed':>12}")
    for low, high in AGE_BANDS:
        cov_fit, n = coverage(damage, relative_age, p, gamma_, lambda_, low, high)
        cov_ass, _ = coverage(damage, relative_age, F.degradation_exponent, F.F1_GAMMA, F.F1_LAMBDA, low, high)
        print(f"{low:.2f} - {high:.2f}    {n:>7}{cov_fit:>12.1%}{cov_ass:>12.1%}")
        rows.append({"check": f"coverage of the 90 % interval, r {low:.2f}-{high:.2f}",
                     "validation": n, "fitted model": round(cov_fit, 3), "assumed model": round(cov_ass, 3)})

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["check", "validation", "fitted model", "assumed model"])
        writer.writeheader()
        writer.writerows(rows)

    # figure: (a) distribution of the life, (b) damage paths with the predicted 90 % band
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
    t = np.linspace(0, lives.max(), 400)
    ax1.step(np.sort(lives), np.arange(1, lives.size + 1) / lives.size, where="post",
             color="black", lw=1, label="validation (empirical CDF)")
    ax1.plot(t, stats.weibull_min.cdf(t, beta, scale=alpha), color="tab:blue", label="fitted Weibull")
    ax1.plot(t, stats.weibull_min.cdf(t, F.F1_WEIBULL_BETA, scale=F.F1_WEIBULL_ALPHA_H),
             color="tab:orange", ls="--", label="assumed Weibull")
    ax1.set_xlabel("life (h)")
    ax1.set_ylabel("cumulative distribution F(t)")
    ax1.set_title("Life of the bearing")
    ax1.legend()

    late = relative_age >= 0.7
    ax2.scatter(relative_age[late], damage[late], s=1, color="grey", alpha=0.3, label="validation (monthly)")
    r = np.linspace(0.7, 1.0, 200)
    for g, lam, pp, color, name in ((gamma_, lambda_, p, "tab:blue", "fitted"),
                                    (F.F1_GAMMA, F.F1_LAMBDA, F.degradation_exponent, "tab:orange", "assumed")):
        shape = g * r ** pp
        ax2.plot(r, stats.gamma.ppf(0.5, shape, scale=1 / lam), color=color, label=f"{name} (γ = {g:.0f}): median")
        ax2.fill_between(r, stats.gamma.ppf(0.05, shape, scale=1 / lam), stats.gamma.ppf(0.95, shape, scale=1 / lam),
                         color=color, alpha=0.2, label=f"{name} (γ = {g:.0f}): 90 % interval")
    ax2.set_xlabel("relative age t / T_F")
    ax2.set_ylabel("damage X (mm/s)")
    ax2.set_title("Damage path")
    ax2.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_PNG, dpi=150)
    print(f"\nwritten to {OUT_CSV} and {OUT_PNG}")
