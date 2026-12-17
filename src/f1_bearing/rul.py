"""F1: remaining useful life (RUL) of a bearing at the alert, as a distribution.

At the alert (first monthly mean of H1 at or above F1_H1_ALERT) the failure time T_F of the
bearing is unknown. On a grid of candidate failure times T_x after the alert time t_a,
Bayes' theorem gives the distribution of T_F given the path observed so far:

    P(T_F = T_x | data)  ~  P(data | T_F = T_x)  *  f(T_x)

  P(data | T_F = T_x)  gamma process (fitted gamma, lambda, p): how probable the last
                       N_EVIDENCE monthly damage values are if the bearing fails at T_x.
                       With r_k = t_k / T_x: the first value X(r_1) ~ Gamma(gamma r_1**p, lambda),
                       each increment ~ Gamma(gamma (r_k+1**p - r_k**p), lambda).
  f(T_x)               Weibull life (fitted alpha, beta): how common such a life is among all
                       bearings; zero before t_a, because the bearing is still running.

RUL = T_F - t_a. Summary per bearing: median, 80 % interval and P(RUL < lead time).
The method is checked on N_TEST new bearings from the "test" stream (true RUL known) and
compared with the theoretical model RUL, which uses only the age at the alert and assumes the
mean degradation path: RUL = t_a * c / (1 - c), where c is the relative RUL at the alert of the
fitted model (about 4.4 % of the life, 4.6 % of the age at the alert).

Run from the src folder (after fit_model):  python -m f1_bearing.rul
Writes data/fit/f1_rul.csv (one row per test bearing) and data/fit/f1_rul.png.
"""
import csv

import matplotlib
matplotlib.use("Agg")                                  # write the figure to a file, no window
import matplotlib.pyplot as plt
import numpy as np
import scipy.special as special
import scipy.stats as stats

from config import config_common as C
from config import config_f1 as F
from f1_bearing.degradation_generator import one_cycle
from f1_bearing.train import MONTH_H, monthly_mean
from f1_bearing.validate_model import ROOT, read_fit
from rng import get_rng

OUT_CSV = ROOT / "data" / "fit" / "f1_rul.csv"
OUT_PNG = ROOT / "data" / "fit" / "f1_rul.png"

N_EVIDENCE = 6                # last monthly means used as evidence (damage clearly above the noise)
GRID_POINTS = 4_000           # candidate failure times
GRID_SPAN = 0.5               # candidates from t_a to t_a * (1 + GRID_SPAN)
INTERVAL = (0.10, 0.90)       # 80 % interval of the RUL


def gamma_log_density(x, shape, lambda_):
    """Log of the gamma density with the given shape and rate at x (x > 0)."""
    return shape * np.log(lambda_) - special.gammaln(shape) + (shape - 1) * np.log(x) - lambda_ * x


def failure_time_distribution(t, x, t_a, fit):
    """Posterior probability of each candidate failure time T_x (grid after t_a).

    t, x: middle of the evidence months (h) and the damage observed there (monthly mean - h0)."""
    p, gamma_, lambda_ = fit["degradation exponent p"], fit["gamma (shape)"], fit["lambda (rate)"]
    T_x = t_a + np.linspace(1, GRID_SPAN * t_a, GRID_POINTS)        # candidates, one per row
    r = t[None, :] / T_x[:, None]                                    # relative age of each month for each candidate

    # P(data | T_F = T_x): first value and the increments; values not above zero are noise and left out
    log_likelihood = np.zeros(T_x.size)
    if x[0] > 0:
        log_likelihood += gamma_log_density(x[0], gamma_ * r[:, 0] ** p, lambda_)
    increment = np.diff(x)
    for k in np.flatnonzero(increment > 0):
        shape = gamma_ * (r[:, k + 1] ** p - r[:, k] ** p)
        log_likelihood += gamma_log_density(increment[k], shape, lambda_)

    # f(T_x): Weibull life; the condition T_x > t_a is the grid itself
    log_prior = stats.weibull_min.logpdf(T_x, fit["Weibull shape beta"], scale=fit["Weibull scale alpha (h)"])

    log_posterior = log_likelihood + log_prior
    posterior = np.exp(log_posterior - log_posterior.max())         # subtract the maximum: no overflow
    return T_x, posterior / posterior.sum()


def rul_summary(T_x, posterior, t_a):
    """Median, 80 % interval and P(RUL < lead time) from the distribution of the failure time."""
    rul = T_x - t_a
    cdf = np.cumsum(posterior)
    low, median, high = np.interp([INTERVAL[0], 0.5, INTERVAL[1]], cdf, rul)
    p_lead = posterior[rul < F.F1_LEAD_TIME_H].sum()
    return median, low, high, p_lead


def alert_and_evidence(failure_h, means, h0):
    """Alert time t_a (end of the first month with the mean at or above the alert) and the evidence
    (middle of the last N_EVIDENCE months up to the alert, damage there).
    None if the bearing fails in the month of its first alert (no warning before the failure)."""
    above = np.flatnonzero(means >= F.F1_H1_ALERT)
    if above.size == 0:
        return None
    k = above[0]
    t_a = (k + 1) * MONTH_H
    if t_a >= failure_h:
        return None
    months = np.arange(max(0, k + 1 - N_EVIDENCE), k + 1)
    t = months * MONTH_H + MONTH_H / 2
    x = means[months] - h0
    return t_a, t, x


if __name__ == "__main__":
    fit = read_fit()
    h0 = fit["healthy level h0 (mm/s)"]
    # relative RUL at the alert of the fitted model (mean degradation path), for the theoretical model RUL
    c = 1 - ((F.F1_H1_ALERT - h0) / fit["failure level L = gamma / lambda (mm/s)"]) ** (1 / fit["degradation exponent p"])

    rng = get_rng("test")
    rows, no_warning, example = [], 0, None
    for i in range(C.N_TEST):
        cycle = one_cycle(rng)
        failure_h = int(cycle["t_fail"])
        alert = alert_and_evidence(failure_h, monthly_mean(cycle["H1"]), h0)
        if alert is None:
            no_warning += 1
            continue
        t_a, t, x = alert
        T_x, posterior = failure_time_distribution(t, x, t_a, fit)
        median, low, high, p_lead = rul_summary(T_x, posterior, t_a)
        rows.append({"bearing": i, "alert_h": t_a, "true_rul_h": failure_h - t_a,
                     "rul_median_h": round(median), "rul_low_h": round(low), "rul_high_h": round(high),
                     "p_fail_within_lead_time": round(p_lead, 3), "rul_theoretical_model_h": round(t_a * c / (1 - c))})
        if example is None and failure_h > 60_000:
            example = (i, t_a, failure_h, T_x, posterior)

    true = np.array([r["true_rul_h"] for r in rows], dtype=float)
    median = np.array([r["rul_median_h"] for r in rows], dtype=float)
    low = np.array([r["rul_low_h"] for r in rows], dtype=float)
    high = np.array([r["rul_high_h"] for r in rows], dtype=float)
    theoretical = np.array([r["rul_theoretical_model_h"] for r in rows], dtype=float)
    p_lead = np.array([r["p_fail_within_lead_time"] for r in rows])
    inside = (true >= low) & (true <= high)

    print(f"test data: {C.N_TEST} bearings, {len(rows)} with an alert before the failure, "
          f"{no_warning} without warning\n")
    print(f"mean absolute error of the RUL (h):   Bayes observed {np.abs(median - true).mean():,.0f}   "
          f"theoretical model {np.abs(theoretical - true).mean():,.0f}")
    print(f"  relative to the true RUL:           Bayes observed {np.median(np.abs(median - true) / true):.1%}   "
          f"theoretical model {np.median(np.abs(theoretical - true) / true):.1%}   (median over the bearings)")
    print(f"coverage of the 80 % interval:        {inside.mean():.1%}")
    print(f"failure within the lead time ({F.F1_LEAD_TIME_H} h): observed {np.mean(true < F.F1_LEAD_TIME_H):.1%} "
          f"of the bearings, predicted on average {p_lead.mean():.1%}")

    OUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(OUT_CSV, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    # figure: (a) predicted vs true RUL for all test bearings, (b) distribution for one bearing
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 4.5))
    order = np.argsort(true)
    ax1.errorbar(true[order], median[order], yerr=[median[order] - low[order], high[order] - median[order]],
                 fmt="o", ms=2, lw=0.5, color="tab:blue", alpha=0.6, label="Bayes observed RUL: median and 80 % interval")
    ax1.scatter(true, theoretical, s=4, color="tab:orange", label="theoretical model RUL (mean path)")
    lim = [0, true.max() * 1.05]
    ax1.plot(lim, lim, color="black", lw=1, label="prediction = true")
    ax1.set_xlabel("true RUL (h)")
    ax1.set_ylabel("predicted RUL (h)")
    ax1.set_title("RUL at the alert, test bearings")
    ax1.legend(fontsize=8)

    i, t_a, failure_h, T_x, posterior = example
    ax2.plot(T_x - t_a, posterior / (T_x[1] - T_x[0]), color="tab:blue", label="Bayes observed RUL: distribution")
    ax2.axvline(failure_h - t_a, color="black", lw=1, label="true RUL")
    ax2.axvline(t_a * c / (1 - c), color="tab:orange", ls="--", label="theoretical model RUL")
    ax2.axvline(F.F1_LEAD_TIME_H, color="tab:red", ls=":", label=f"lead time {F.F1_LEAD_TIME_H} h")
    ax2.set_xlim(0, 3 * (failure_h - t_a))
    ax2.set_xlabel("RUL (h)")
    ax2.set_ylabel("probability density (1/h)")
    ax2.set_title(f"Test bearing {i}: alert at {t_a:,} h")
    ax2.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(OUT_PNG, dpi=150)
    print(f"\nwritten to {OUT_CSV} and {OUT_PNG}")
