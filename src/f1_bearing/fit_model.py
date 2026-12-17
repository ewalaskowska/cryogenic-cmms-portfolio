"""F1: estimation of the parameters of the bearing degradation model from the training data set.

Data: data/train/ (f1_bearing/train.py), 500 bearings from new to failure, no maintenance:
    train_cycles.csv       observed failure hour of each bearing
    train_monthly_H1.csv   monthly mean of the hourly H1 readings of each bearing
The model has two parts, estimated separately by maximum likelihood (MLE):

1. Life of a bearing: Weibull(alpha, beta).
   The data are complete (every bearing fails), so the likelihood is the product of the Weibull
   densities of the observed failure times. The location of the distribution is fixed at 0
   (life counted from a new bearing). A bootstrap gives the 90 % confidence intervals.

2. Degradation path: gamma process with a unit-specific time scale.
   H1 = healthy level + X(t) + noise. The damage X of a bearing grows as a gamma process in its
   relative age r = t / T_F (T_F: its failure time), with the expected damage L * r**p:
       X(r2) - X(r1) ~ Gamma(shape = gamma * (r2**p - r1**p), rate = lambda)
   Each bearing ages at its own pace (time scale 1 / T_F), whose distribution follows from the
   Weibull: a gamma process with a random effect for the unit-to-unit variability.
   Steps:
     a) healthy level h0 and the measurement noise from the first months of every bearing,
        where the damage is still zero: h0 is the mean, the noise follows from the scatter of
        the monthly means (one monthly mean averages 730 hourly readings);
     b) damage X = monthly mean of H1 - h0, at the middle of each month, in relative age
        r = t / (observed failure hour);
     c) MLE of (p, gamma, lambda) on the increments of X between consecutive months from the
        relative age R_MIN on. Earlier increments are tiny (with p = 14 the damage at 80 % of the
        life is below 5 % of L) and dominated by the noise: below r = 0.85 the share of negative
        increments, which the gamma distribution does not allow, rises quickly (9 % at r = 0.7).
   The failure level of the damage follows as L = gamma / lambda (mean of X at T_F).

Note: the monthly mean smooths the jumps of the hourly process, so the monthly means scatter less
than the hourly values and gamma (a larger gamma means a smaller scatter of the paths) comes out
larger than in the hourly process. It is the effective parameter for the monthly means, on which the
alert, CBM and the remaining useful life work; p and L are not affected. See validate_model.py and
appendix B.

Run from the src folder:  python -m f1_bearing.fit_model
Writes data/fit/f1_fit.csv: assumed and estimated value of each parameter.
"""
import csv
from collections import defaultdict
from pathlib import Path

import numpy as np
import scipy.optimize as optimize
import scipy.special as special
import scipy.stats as stats

from config import config_f1 as F
from f1_bearing.train import MONTH_H

ROOT = Path(__file__).resolve().parent.parent.parent
TRAIN_DIR = ROOT / "data" / "train"
OUT_FILE = ROOT / "data" / "fit" / "f1_fit.csv"

HEALTHY_MONTHS = 4            # first months of every bearing used for the healthy level and the noise
R_MIN = 0.85                  # relative age from which the increments of the damage are used
N_BOOTSTRAP = 1_000           # bootstrap samples for the confidence intervals of the Weibull


def read_training_data():
    """Observed failure hour of each bearing, and its monthly means of H1 (list per bearing)."""
    with open(TRAIN_DIR / "train_cycles.csv", newline="") as f:
        failure_h = {int(row["cycle"]): int(row["t_fail_h"]) for row in csv.DictReader(f)}
    monthly = defaultdict(list)
    with open(TRAIN_DIR / "train_monthly_H1.csv", newline="") as f:
        for row in csv.DictReader(f):                  # rows are in the order of the months
            monthly[int(row["cycle"])].append(float(row["H1_mean"]))
    return failure_h, monthly


# --- 1. Lifetime Analysis: Weibull ------------------------------------------------------------------------

def fit_weibull(lives_h, rng):
    """MLE of the Weibull shape beta and scale alpha, with 90 % bootstrap confidence intervals."""
    beta, _, alpha = stats.weibull_min.fit(lives_h, floc=0)        # location fixed at 0
    # bootstrap: refit on samples drawn with replacement from the observed lives
    boot = np.array([stats.weibull_min.fit(rng.choice(lives_h, lives_h.size), floc=0)[::2]
                     for _ in range(N_BOOTSTRAP)])
    beta_ci = np.percentile(boot[:, 0], [5, 95])
    alpha_ci = np.percentile(boot[:, 1], [5, 95])
    return beta, alpha, beta_ci, alpha_ci


# --- 2. Degradation model: Gamma process ------------------------------------------------------

def healthy_level_and_noise(monthly):
    """Healthy level h0 and relative noise of one hourly reading, from the first months.

    In the first months the damage is zero, so the monthly means scatter only by the noise:
    std(monthly mean) = noise * h0 / sqrt(hours in a month)."""
    first = np.array([means[:HEALTHY_MONTHS] for means in monthly.values() if len(means) > 2 * HEALTHY_MONTHS])
    h0 = first.mean()
    noise = first.std(ddof=1) * np.sqrt(MONTH_H) / h0
    return h0, noise


def damage_increments(failure_h, monthly, h0):
    """Increments of the damage between consecutive months from R_MIN on, with the relative age
    at their start and end. Non-positive increments (noise) are left out and counted."""
    increments, r_start, r_end = [], [], []
    n_negative = 0
    for cycle, means in monthly.items():
        T = failure_h[cycle]
        damage = np.array(means) - h0
        # middle of each month in hours since new; the last month ends at the failure
        month_starts = np.arange(len(means)) * MONTH_H
        month_ends = np.minimum(month_starts + MONTH_H, T)
        relative_age = (month_starts + month_ends) / 2 / T
        increment = np.diff(damage)
        used = relative_age[1:] >= R_MIN
        positive = increment > 0
        n_negative += np.sum(used & ~positive)
        keep = used & positive
        increments += list(increment[keep])
        r_start += list(relative_age[:-1][keep])
        r_end += list(relative_age[1:][keep])
    return np.array(increments), np.array(r_start), np.array(r_end), n_negative


def negative_log_likelihood(log_params, increments, r_start, r_end):
    """Minus the log-likelihood of the damage increments under the gamma process.
    The parameters are optimised as logarithms, so that they stay positive."""
    p, gamma_, lambda_ = np.exp(log_params)
    shape = gamma_ * (r_end ** p - r_start ** p)
    log_density = (shape * np.log(lambda_) - special.gammaln(shape)
                   + (shape - 1) * np.log(increments) - lambda_ * increments)
    return -np.sum(log_density)


def fit_gamma_process(increments, r_start, r_end):
    """MLE of the exponent p, the shape parameter gamma and the rate lambda."""
    start = np.log([10.0, 50.0, 10.0])                 # rough starting point
    result = optimize.minimize(negative_log_likelihood, start, args=(increments, r_start, r_end),
                               method="Nelder-Mead", options={"maxiter": 5_000, "xatol": 1e-6, "fatol": 1e-6})
    p, gamma_, lambda_ = np.exp(result.x)
    return p, gamma_, lambda_


if __name__ == "__main__":
    rng = np.random.default_rng(0)                     # only for the bootstrap resampling
    failure_h, monthly = read_training_data()
    lives = np.array(list(failure_h.values()), dtype=float)

    # 1. life
    beta, alpha, beta_ci, alpha_ci = fit_weibull(lives, rng)

    # 2. degradation path
    h0, noise = healthy_level_and_noise(monthly)
    increments, r_start, r_end, n_negative = damage_increments(failure_h, monthly, h0)
    p, gamma_, lambda_ = fit_gamma_process(increments, r_start, r_end)

    rows = [
        {"parameter": "Weibull shape beta", "assumed": F.F1_WEIBULL_BETA, "estimated": beta,
         "ci90": f"{beta_ci[0]:.3f} .. {beta_ci[1]:.3f}"},
        {"parameter": "Weibull scale alpha (h)", "assumed": F.F1_WEIBULL_ALPHA_H, "estimated": alpha,
         "ci90": f"{alpha_ci[0]:,.0f} .. {alpha_ci[1]:,.0f}"},
        {"parameter": "healthy level h0 (mm/s)", "assumed": F.F1_H1_HEALTHY, "estimated": h0, "ci90": ""},
        {"parameter": "relative noise of H1", "assumed": F.F1_H1_NOISE, "estimated": noise, "ci90": ""},
        {"parameter": "degradation exponent p", "assumed": F.degradation_exponent, "estimated": p, "ci90": ""},
        {"parameter": "gamma (shape)", "assumed": F.F1_GAMMA, "estimated": gamma_, "ci90": ""},
        {"parameter": "lambda (rate)", "assumed": F.F1_LAMBDA, "estimated": lambda_, "ci90": ""},
        {"parameter": "failure level L = gamma / lambda (mm/s)", "assumed": F.F1_L, "estimated": gamma_ / lambda_, "ci90": ""},
    ]

    print(f"training data: {lives.size} bearings, {increments.size} damage increments from relative age {R_MIN} "
          f"({n_negative} non-positive increments left out)\n")
    print(f"{'parameter':<42}{'assumed':>12}{'estimated':>12}   90 % CI")
    for row in rows:
        print(f"{row['parameter']:<42}{row['assumed']:>12,.3f}{row['estimated']:>12,.3f}   {row['ci90']}")

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_FILE, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["parameter", "assumed", "estimated", "ci90"])
        writer.writeheader()
        writer.writerows(rows)
    print(f"\nwritten to {OUT_FILE}")
