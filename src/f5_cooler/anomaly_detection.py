"""F5: anomaly detection on the oil cooler, five methods compared on independent data.

Many 12-year histories of the oil cooler are simulated with the current policy (yearly cleaning,
cleaning after a trip). From the hourly readings the daily means of H4 and H5 are taken. Every
method raises at most one alarm per cycle (from one cleaning to the next): the first day its
signal is above its limit.

Methods:
  H4 threshold            daily H4 above a fixed limit (the seasonal variation of the cooling
                          water is in H4)
  H4 without seasonal variation
                          the same after subtracting the known seasonal variation (from the
                          cooling-water temperature)
  H5 threshold            daily H5 above a fixed limit (H5 has no seasonal variation)
  H5 EWMA                 EWMA of the daily H5, restarted at every cleaning, above
                          UCL = mu0 + L * sigma0 * sqrt(lambda / (2 - lambda))
  H5 deviation EWMA       EWMA of the deviation of H5 from the normal fouling path after the
                          cleaning, above UCL = L * sigma_r * sqrt(lambda / (2 - lambda)):
                          "this cycle fouls faster than normal"

Judging an alarm with the true deposit D (known only in the simulation):
  a cycle needs cleaning if the cooler trips in it or D reaches F5_D_TRUE;
  an alarm in a cycle that does not need cleaning is a false alarm;
  warning = days from the alarm to the trip, for the cycles that end with a trip.

The limits (and lambda) are tuned on the training data: the largest share of trips with an alarm,
then the longest median warning, with at most F5_MAX_FALSE_ALARMS_PER_LIFETIME per compressor
over the 12-year system lifetime.
The tuned methods are then judged on the test data.

Run from the src folder:  python -m f5_cooler.anomaly_detection
Writes data/fit/f5_anomaly.csv (tuned limits and results), f5_anomaly_tradeoff.csv/.png
(warning against false alarms) and f5_anomaly_example.png (one test history).
"""
import csv
import warnings
from pathlib import Path

import matplotlib
matplotlib.use("Agg")                                  # write the figures to files, no window
import matplotlib.ticker
import matplotlib.pyplot as plt
import numpy as np
from scipy.signal import lfilter

from config import config_common as C
from config import config_f5 as F5
from f5_cooler.degradation_generator import draw_cycle_time, season
from f5_cooler.maintenance_policy import pm_strategy
from rng import get_rng

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data" / "fit"

N_DAYS = C.SYSTEM_LIFETIME_H // 24          # whole days of the system lifetime
HEALTHY_DAYS = 30                           # first days of a new cooler: healthy level of H5
BASE_DAYS = 7                               # first days after a cleaning: start level of the cycle
LAMBDAS = [0.05, 0.1, 0.2, 0.3]             # EWMA weights tried
MAX_FALSE_ALARMS_PER_YEAR = F5.F5_MAX_FALSE_ALARMS_PER_LIFETIME / C.SYSTEM_LIFETIME_YEARS
L_GRID = np.arange(1, 30.25, 0.25)          # multiples of the EWMA standard deviation tried


# --- data -------------------------------------------------------------------------------------

def daily_mean(hourly):
    """Mean of each whole day; NaN (compressor stopped) is left out, a day without readings is NaN."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", category=RuntimeWarning)      # mean of an empty day
        return np.nanmean(hourly[: N_DAYS * 24].reshape(N_DAYS, 24), axis=1)


def fill_forward(x):
    """Days without readings take the value of the last day with readings."""
    index = np.where(np.isnan(x), 0, np.arange(x.size))
    np.maximum.accumulate(index, out=index)
    return x[index]


def cycles_of(reports, deposit):
    """Cycles of one history as (first day, day after the last, ends with a trip, needs cleaning)."""
    ends = sorted((int(r["activity_requested_time"] // 24), r["maintenance_activity"] == "corrective_cleaning")
                  for r in reports)
    cycles, start = [], 0
    for end, trip in ends + [(N_DAYS, False)]:
        end = min(end, N_DAYS)
        if end > start:
            needs_cleaning = trip or np.nanmax(deposit[start:end]) >= F5.F5_D_TRUE
            cycles.append((start, end, trip, needs_cleaning))
        start = end + 1
    return cycles


def simulate(stream, n):
    """n histories of the oil cooler (daily H4, H4 without seasonal variation, H5, deposit and the cycles)."""
    rng = get_rng(stream)
    day_middle_h = np.arange(N_DAYS) * 24 + 12
    histories = []
    for _ in range(n):
        realization = pm_strategy(draw_cycle_time(rng), rng)
        H4 = fill_forward(daily_mean(realization["HI"]["H4"]))
        H5 = fill_forward(daily_mean(realization["HI"]["H5"]))
        deposit = daily_mean(realization["deposit"])
        histories.append({"H4": H4, "H4 without seasonal variation": H4 - season(day_middle_h), "H5": H5,
                          "deposit": deposit, "cycles": cycles_of(realization["maintenance_reports"], deposit)})
    return histories


# --- signals ----------------------------------------------------------------------------------

def ewma(x, lam, start):
    """z_t = lam * x_t + (1 - lam) * z_t-1, starting from z = start."""
    return lfilter([lam], [1, -(1 - lam)], x, zi=[(1 - lam) * start])[0]


def h5_ewma(history, lam, mu0):
    """EWMA of the daily H5, restarted from the healthy level mu0 at every cleaning."""
    z = np.full(N_DAYS, np.nan)
    for start, end, _, _ in history["cycles"]:
        z[start:end] = ewma(history["H5"][start:end], lam, mu0)
    return z


def h5_deviation_ewma(history, lam, normal_rate):
    """EWMA of the deviation of H5 from the normal fouling path of each cycle: the start level (mean
    of the first BASE_DAYS after the cleaning) plus the normal rate times the days since then."""
    z = np.full(N_DAYS, np.nan)
    for start, end, _, _ in history["cycles"]:
        if end - start <= BASE_DAYS:
            continue
        x = history["H5"][start:end]
        days = np.arange(end - start)
        expected = x[:BASE_DAYS].mean() + normal_rate * (days - (BASE_DAYS - 1) / 2)
        deviation = x - expected
        deviation[:BASE_DAYS] = 0                      # the start level itself: no deviation
        z[start:end] = ewma(deviation, lam, 0.0)
    return z


def normal_behaviour(histories):
    """From the training data: healthy level and noise of the daily H5 (first days of a new cooler),
    normal fouling rate (median over the cycles of a straight-line fit) and the noise around it."""
    healthy = np.concatenate([h["H5"][:HEALTHY_DAYS] for h in histories])
    rates, residuals = [], []
    for h in histories:
        for start, end, _, _ in h["cycles"]:
            if end - start < 60:
                continue
            days = np.arange(end - start)
            slope, intercept = np.polyfit(days, h["H5"][start:end], 1)
            rates.append(slope)
            residuals.append(h["H5"][start:end] - (intercept + slope * days))
    return {"mu0": healthy.mean(), "sigma0": healthy.std(), "normal_rate": np.median(rates),
            "sigma_r": np.concatenate(residuals).std()}


# --- judging the alarms -----------------------------------------------------------------------

def judge(histories, signals, limit):
    """Share of trips with an alarm before them, median and 10th percentile of the warning (days),
    false alarms per year."""
    false_alarms, trips, detected, warnings_d = 0, 0, 0, []
    for history, z in zip(histories, signals):
        for start, end, trip, needs_cleaning in history["cycles"]:
            above = np.flatnonzero(z[start:end] > limit)
            trips = trips + trip
            if above.size == 0:
                continue
            if trip:
                detected = detected + 1
                warnings_d.append(end - (start + above[0]))
            elif not needs_cleaning:
                false_alarms = false_alarms + 1
    years = len(histories) * C.SYSTEM_LIFETIME_YEARS
    median_warning = np.median(warnings_d) if warnings_d else 0.0
    p10_warning = np.percentile(warnings_d, 10) if warnings_d else 0.0
    return detected / trips, median_warning, p10_warning, false_alarms / years


def candidates(histories, normal):
    """All settings of every method: (method, lambda, L, limit, signal of every history)."""
    out = []
    for indicator, grid in (("H4", np.arange(80, 105.01, 0.25)), ("H4 without seasonal variation", np.arange(80, 105.01, 0.25)),
                            ("H5", np.arange(5, 15.01, 0.1))):
        name = f"{indicator} threshold" if indicator != "H4 without seasonal variation" else indicator
        signals = [h[indicator] for h in histories]
        out += [(name, None, None, limit, signals) for limit in grid]
    for lam in LAMBDAS:
        width = np.sqrt(lam / (2 - lam))
        signals = [h5_ewma(h, lam, normal["mu0"]) for h in histories]
        out += [("H5 EWMA", lam, L, normal["mu0"] + L * normal["sigma0"] * width, signals) for L in L_GRID]
        signals = [h5_deviation_ewma(h, lam, normal["normal_rate"]) for h in histories]
        out += [("H5 deviation EWMA", lam, L, L * normal["sigma_r"] * width, signals) for L in L_GRID]
    return out


def tune(histories, normal):
    """Best setting of each method on the training data, and all settings with their results."""
    best, all_settings = {}, []
    for method, lam, L, limit, signals in candidates(histories, normal):
        detected, warning, p10, false_alarms = judge(histories, signals, limit)
        all_settings.append({"method": method, "lambda": lam, "L": L, "limit": limit, "detected": detected,
                             "median_warning_days": warning, "p10_warning_days": p10,
                             "false_alarms_per_year": false_alarms})
        if false_alarms > MAX_FALSE_ALARMS_PER_YEAR:
            continue
        score = (detected, warning)
        if method not in best or score > best[method]["score"]:
            best[method] = {"lambda": lam, "L": L, "limit": limit, "score": score}
    return best, all_settings


def signals_for(method, lam, histories, normal):
    """Daily signal of a method for every history."""
    if method == "H5 EWMA":
        return [h5_ewma(h, lam, normal["mu0"]) for h in histories]
    if method == "H5 deviation EWMA":
        return [h5_deviation_ewma(h, lam, normal["normal_rate"]) for h in histories]
    indicator = method.replace(" threshold", "")
    return [h[indicator] for h in histories]


# --- figures ----------------------------------------------------------------------------------

def tradeoff_figure(test_settings, path):
    """Median warning against false alarms per year, for the H5 threshold and the deviation EWMA."""
    fig, ax = plt.subplots(figsize=(7, 4.5))
    for method, color in (("H5 threshold", "tab:blue"), ("H5 deviation EWMA", "tab:purple")):
        rows = [r for r in test_settings if r["method"] == method and r["detected"] == 1.0]
        if method == "H5 deviation EWMA":
            rows = [r for r in rows if r["lambda"] == 0.1]
        rows.sort(key=lambda r: r["false_alarms_per_year"])
        ax.plot([r["false_alarms_per_year"] for r in rows], [r["median_warning_days"] for r in rows],
                "o-", ms=3, color=color, label=method + (" (lambda = 0.1)" if "EWMA" in method else ""))
    ax.axvline(MAX_FALSE_ALARMS_PER_YEAR, color="grey", ls="--", lw=1, label="false alarm budget")
    ax.set_xlim(0, 0.5)
    ax.set_xlabel("false alarms per compressor and year")
    ax.set_ylabel("median warning before the trip (days)")
    ax.set_title("Warning against false alarms (test data, all trips detected)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(path, dpi=150)


def example_figure(history, best, normal, path):
    """One test history from the start of operation to just after a trip: what every method sees and
    when it raises its alarm, compared with the true deposit."""
    trip_end = next(end for start, end, trip, _ in history["cycles"] if trip and end > 1000)
    first, last = 0, min(N_DAYS, trip_end + 200)
    years = np.arange(first, last) / 365
    def limit_line(a, y, text, below=False, color="#b84400", ls="--"):
        """Limit as a dashed or dotted line with its name written on it at the left end, above the line
        (or below it)."""
        a.axhline(y, color=color, ls=ls, lw=1.6)
        a.annotate(text, (years[0] + 0.03, y), xytext=(0, -5 if below else 5), textcoords="offset points",
                   ha="left", va="top" if below else "bottom", fontsize=8, color=color,
                   bbox=dict(facecolor="white", edgecolor="none", pad=1, alpha=0.9), zorder=5)

    def deposit_background(a):
        """True deposit (known only in the simulation) as a shaded background on a right-hand axis."""
        b = a.twinx()
        b.fill_between(years, 0, history["deposit"][first:last], color="goldenrod", alpha=0.18, lw=0)
        b.set_ylim(0, 1.05)
        b.set_ylabel("true deposit D", color="darkgoldenrod", fontsize=8)
        b.tick_params(axis="y", colors="darkgoldenrod", labelsize=8)
        a.set_zorder(b.get_zorder() + 1)
        a.right_axis = b
        a.patch.set_visible(False)

    # one figure for a whole landscape page: the panels one under the other, sharing the time axis
    fig, ax = plt.subplots(5, 1, figsize=(19, 14), sharex=True,
                           gridspec_kw={"height_ratios": [1, 1, 1.15, 0.75, 0.85]})

    # 1: H4 with and without the seasonal variation
    ax[0].plot(years, history["H4"][first:last], color="#1b5e20", lw=0.8, label="method 1: H4 as measured (daily mean);\ngoes up and down with the temperature of the cooling water over the year")
    ax[0].plot(years, history["H4 without seasonal variation"][first:last], color="#7b3294", lw=0.8, alpha=0.8,
               label="method 2: H4 minus the known seasonal variation;\nwhat is left rises only with the deposit")
    limit_line(ax[0], best["H4 threshold"]["limit"], f"dirt warning, method 1: H4 > {best['H4 threshold']['limit']:.1f} °C")
    limit_line(ax[0], best["H4 without seasonal variation"]["limit"], f"dirt warning, method 2: H4 without seasonal variation > "
               f"{best['H4 without seasonal variation']['limit']:.1f} °C", below=True,
               color="#8f5a00", ls=":")
    ax[0].set_ylim(73, 105)
    ax[0].set_ylabel("H4 (°C)")
    ax[0].set_title("1. Methods 1 and 2: discharge temperature H4 with seasonal variation (1) and without seasonal variation (2)", loc="left", fontsize=10)

    # 2: H5 with the normal fouling path of every cycle
    ax[1].plot(years, history["H5"][first:last], color="tab:blue", lw=0.8, label="H5, daily mean")
    limit_line(ax[1], best["H5 threshold"]["limit"], f"dirt warning, method 3: H5 > {best['H5 threshold']['limit']:.1f} K")
    ax[1].set_ylabel("H5 (K)")
    ax[1].set_title("2. Method 3: approach temperature H5 with a fixed limit",
                    loc="left", fontsize=10)

    # 3: method 5. Upper part: H5 against the normal fouling path of each cycle, the difference shaded.
    # Lower part (joined to it): the EWMA of that difference and its dirt warning limit.
    h5 = history["H5"][first:last]
    expected = np.full(last - first, np.nan)
    for start, end, _, _ in history["cycles"]:
        shown = np.arange(max(start, first), min(end, last))
        if shown.size and end - start > BASE_DAYS:
            level = history["H5"][start:start + BASE_DAYS].mean()
            expected[shown - first] = level + normal["normal_rate"] * (shown - start - (BASE_DAYS - 1) / 2)
    ax[2].plot(years, h5, color="tab:blue", lw=0.8, label="H5, daily mean")
    ax[2].plot(years, expected, color="#0b1f5c", lw=2, label="normal fouling path:\nstart level after the cleaning + normal rate")
    ax[2].fill_between(years, expected, h5, where=h5 > expected, color="#c51b7d", alpha=0.3, lw=0,
                       label="H5 above the path: fouling faster\nthan normal (difference > 0)")
    ax[2].fill_between(years, expected, h5, where=h5 <= expected, color="#4d9221", alpha=0.3, lw=0,
                       label="H5 below the path: fouling slower\nthan normal (difference < 0)")
    ax[2].set_ylabel("H5 (K)")
    ax[2].set_title("3. Method 5: H5 deviation EWMA, the difference between H5 and its normal fouling path, "
                    "smoothed", loc="left", fontsize=10)

    deviation = best["H5 deviation EWMA"]
    z = h5_deviation_ewma(history, deviation["lambda"], normal["normal_rate"])[first:last]
    ax[3].plot(years, z, color="black", lw=1.5, zorder=6, label="difference H5 - path, smoothed (EWMA)")
    ax[3].axhline(0, color="grey", lw=0.8)
    limit_line(ax[3], deviation["limit"], f"dirt warning, method 5: smoothed difference > {deviation['limit']:.2f} K")
    ax[3].set_ylabel("difference (K)")

    # 5: first alarm of every method in every cycle
    methods = ["H4 threshold", "H4 without seasonal variation", "H5 threshold", "H5 EWMA", "H5 deviation EWMA"]
    names = ["1  H4 threshold", "2  H4 without seasonal variation", "3  H5 threshold", "4  H5 EWMA", "5  H5 deviation EWMA"]
    for row, method in enumerate(methods):
        y = len(methods) - 1 - row
        if method not in best:
            ax[4].text(years[0] + 0.02, y, "no limit within the false alarm budget", va="center", fontsize=8,
                       color="grey", bbox=dict(facecolor="white", edgecolor="none", pad=2), zorder=3)
            continue
        signal = signals_for(method, best[method]["lambda"], [history], normal)[0]
        for start, end, trip, needs_cleaning in history["cycles"]:
            above = np.flatnonzero(signal[start:end] > best[method]["limit"])
            day = start + above[0] if above.size else None
            if day is not None and first <= day < last:
                ax[4].plot(day / 365, y, "o", ms=7, color="#b84400" if needs_cleaning else "white",
                           markeredgecolor="#b84400")
    ax[4].plot([], [], "o", color="#b84400", label=f"dirt warning in a cycle that needs cleaning\n(deposit reaches {F5.F5_D_TRUE})")
    ax[4].plot([], [], "o", color="white", markeredgecolor="#b84400", label=f"false alarm (deposit stays below {F5.F5_D_TRUE})")
    ax[4].set_yticks(range(len(methods)), names[::-1], fontsize=8)
    ax[4].set_ylim(-0.7, len(methods) - 0.3)
    for y in range(len(methods)):
        ax[4].axhline(y, color="lightgrey", lw=0.8, zorder=0)
    ax[4].set_title("4. First dirt warning of each method in each cycle", loc="left", fontsize=10)
    ax[4].set_xlabel("years since the start of operation")

    for a in ax:
        for start, end, trip, _ in history["cycles"]:
            if first <= end < last:
                a.axvline(end / 365, color="tab:red" if trip else "grey", lw=2 if trip else 1, alpha=0.8)
        a.tick_params(labelbottom=True)
    for a in ax[:4]:
        deposit_background(a)
    ax[2].right_axis.set_yticks([0.2, 0.4, 0.6, 0.8, 1.0])   # no 0.0 where panel 3 meets its lower part
    ax[3].set_yticks([-2, 0, 2, 4])
    ax[0].fill_between([], [], color="goldenrod", alpha=0.18, label="true deposit D (right axis;\nknown only in the simulation)")
    for a in ax[:4]:
        a.legend(loc="upper left", fontsize=8, bbox_to_anchor=(1.06, 1), frameon=True, edgecolor="#bbbbbb")
    ax[4].plot([], [], color="grey", label="yearly cleaning (planned)")
    ax[4].plot([], [], color="tab:red", lw=2, label="trip (D = 1), then cleaning")
    ax[4].legend(loc="upper left", fontsize=8, bbox_to_anchor=(1.06, 1), frameon=True, edgecolor="#bbbbbb")
    ax[4].xaxis.set_minor_locator(matplotlib.ticker.MultipleLocator(1 / 12))   # months
    ax[4].grid(which="minor", axis="x", color="#eeeeee", lw=0.6)
    ax[4].set_axisbelow(True)
    fig.suptitle("F5 oil cooler: one test history from the start of operation to a trip", x=0.01, ha="left")
    fig.tight_layout()
    ax[2].tick_params(labelbottom=False)                   # panel 3 is drawn as one block of two parts
    upper, lower = ax[2].get_position(), ax[3].get_position()
    ax[2].set_position([upper.x0, lower.y1, upper.width, upper.y1 - lower.y1])
    fig.savefig(path, dpi=150)


def write_csv(path, rows):
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    train = simulate("train", C.N_TRAIN)
    test = simulate("test", C.N_TEST)
    normal = normal_behaviour(train)
    print(f"normal behaviour (training data): healthy H5 {normal['mu0']:.2f} K, noise {normal['sigma0']:.2f} K, "
          f"normal fouling rate {normal['normal_rate']:.4f} K/day, noise around the path {normal['sigma_r']:.2f} K\n")

    best, _ = tune(train, normal)
    rows = []
    print(f"tuned on the training data, judged on the test data "
          f"(at most {MAX_FALSE_ALARMS_PER_YEAR:.3f} false alarms per year on the training data)")
    print(f"{'method':<30}{'lambda':>7}{'L':>6}{'limit':>8}{'trips detected':>16}"
          f"{'warning: median':>17}{'10 % of trips <':>17}{'false alarms/year':>19}")
    for method in ("H4 threshold", "H4 without seasonal variation", "H5 threshold", "H5 EWMA", "H5 deviation EWMA"):
        if method not in best:
            print(f"{method:<30}   no setting within the false alarm budget")
            rows.append({"method": method, "lambda": None, "L": None, "limit": None, "trips_detected": None,
                         "median_warning_days": None, "p10_warning_days": None, "false_alarms_per_year": None})
            continue
        setting = best[method]
        signals = signals_for(method, setting["lambda"], test, normal)
        detected, warning, p10, false_alarms = judge(test, signals, setting["limit"])
        lam = "" if setting["lambda"] is None else f"{setting['lambda']:.2f}"
        L = "" if setting["L"] is None else f"{setting['L']:.2f}"
        print(f"{method:<30}{lam:>7}{L:>6}{setting['limit']:>8.2f}{detected:>16.0%}"
              f"{warning:>12.0f} days{p10:>12.0f} days{false_alarms:>19.3f}")
        rows.append({"method": method, "lambda": setting["lambda"], "L": setting["L"], "limit": round(setting["limit"], 3),
                     "trips_detected": round(detected, 3), "median_warning_days": warning, "p10_warning_days": p10,
                     "false_alarms_per_year": round(false_alarms, 3)})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(OUT_DIR / "f5_anomaly.csv", rows)
    _, test_settings = tune(test, normal)
    write_csv(OUT_DIR / "f5_anomaly_tradeoff.csv",
              [r for r in test_settings if r["method"] in ("H5 threshold", "H5 deviation EWMA")])
    tradeoff_figure(test_settings, OUT_DIR / "f5_anomaly_tradeoff.png")
    example = next(h for h in test if any(trip and end > 1000 for _, end, trip, _ in h["cycles"]))
    example_figure(example, best, normal, OUT_DIR / "f5_anomaly_example.png")
    print(f"\nwritten to {OUT_DIR}")
