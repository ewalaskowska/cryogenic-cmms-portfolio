"""History of the plant for the CMMS: one realization per failure mode and compressor (C1, C2).

Each failure mode has its own history function, below in FAILURE_MODES:
    F1 (bearing)     the strategy with the lowest mean cost in the strategy comparison
                     (data/strategy_comparison.csv, from f1_bearing/strategy_optimization.py)
    F2 (shaft seal)  replacement at a fixed age or after a failure (PM)
    F5 (oil cooler)  cleaning once a year and after a failure (PM)
Each failure mode and compressor gets its own random stream, independent of the train,
validation and test sets ("history" in rng.py). Adding a failure mode does not change the
history of the modes already listed.

Run from the src folder:  python generate_history.py
Writes to data/history/, one file per kind of record, for all failure modes together:
    installations.csv         one row per installed item (bearing, seal, ...)
    maintenance_reports.csv   one row per work order
    alerts.csv                one row per alert raised from a health indicator (F1: CBM)
    sensor_readings.csv       the health indicators (H1, H4, H5 hourly, H3 daily), empty during downtime
    history_summary.csv       one row per failure mode and compressor: work orders, downtime, cost
Every moment (*_time, hours since the start of the system lifetime) also gets its calendar date
(*_datetime), counted from START_DATE in config_common.py.
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from config import config_common as C
from config import config_f2 as F2
from f1_bearing.maintenance_policy import STRATEGIES as F1_STRATEGIES
from f1_bearing.degradation_generator import one_cycle
from f2_seal.maintenance_policy import pm_strategy as f2_pm_strategy
from f2_seal.degradation_generator import draw_seal_life
from f5_cooler.maintenance_policy import pm_strategy as f5_pm_strategy
from f5_cooler.degradation_generator import draw_cycle_time
from maintenance_reports import INSTALLATION_TEMPLATE, REPORT_TEMPLATE, ALERT_TEMPLATE
from rng import get_rng

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
COMPARISON_FILE = DATA_DIR / "strategy_comparison.csv"
OUT_DIR = DATA_DIR / "history"
START = datetime.strptime(C.START_DATE, "%Y-%m-%d %H:%M")      # hour 0 of the system lifetime


def chosen_f1_strategy():
    """Name of the F1 strategy with the lowest mean cost in the strategy comparison."""
    if not COMPARISON_FILE.exists():
        raise FileNotFoundError(f"{COMPARISON_FILE} not found: run python -m f1_bearing.strategy_optimization first")
    with open(COMPARISON_FILE, newline="") as f:
        rows = list(csv.DictReader(f))
    best = min(rows, key=lambda row: float(row["mean_cost"]))
    return best["strategy"]


def f1_history(rng):
    """F1: one realization of the chosen strategy, from a new bearing."""
    path = one_cycle(rng)
    return F1_STRATEGIES[chosen_f1_strategy()](path, rng)


def f2_history(rng):
    """F2: one realization of the PM policy of the seal, from a new seal."""
    life_h = draw_seal_life(rng)
    return f2_pm_strategy(life_h, rng)


def f5_history(rng):
    """F5: one realization of the cleaning policy of the oil cooler, from a clean cooler."""
    cycle_time_h = draw_cycle_time(rng)
    return f5_pm_strategy(cycle_time_h, rng)


# failure mode: (history function, name of the strategy, health indicator, hours between readings);
# the indicator is None if the realization gives a dictionary of indicators (F5: H4 and H5)
# New failure modes are added at the end, so that the random streams of the others stay the same.
FAILURE_MODES = {
    "F1": (f1_history, chosen_f1_strategy, "H1", 1),
    "F2": (f2_history, lambda: "PM", "H3", F2.F2_H3_STEP_H),
    "F5": (f5_history, lambda: "PM", None, 1),
}


def to_datetime(hour):
    """Calendar date of a moment on the time axis of the system (None stays None)."""
    if hour is None:
        return None
    return (START + timedelta(hours=float(hour))).strftime("%Y-%m-%d %H:%M")


def with_keys_and_dates(records, compressor, failure_mode):
    """Copies of the records with the compressor, the failure mode and the calendar date of every *_time field."""
    rows = []
    for record in records:
        row = {"compressor": compressor, "failure_mode": failure_mode}
        for key, value in record.items():
            row[key] = value
            if key.endswith("_time"):
                row[key.replace("_time", "_datetime")] = to_datetime(value)
        rows.append(row)
    return rows


def columns(template_keys):
    """Column order of a file: compressor and failure mode, then the fields of the record, each
    *_time followed by its calendar date *_datetime."""
    cols = ["compressor", "failure_mode"]
    for key in template_keys:
        cols.append(key)
        if key.endswith("_time"):
            cols.append(key.replace("_time", "_datetime"))
    return cols


def write_csv(path, rows, fieldnames):
    """Write a list of dictionaries to a CSV file (header even if the list is empty)."""
    with open(path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


if __name__ == "__main__":
    # one independent random stream per failure mode and compressor, from the "history" stream of rng.py:
    # F1-C1, F1-C2, F2-C1, F2-C2, ...
    n_streams = len(FAILURE_MODES) * len(C.COMPRESSORS)
    seeds = get_rng("history").bit_generator.seed_seq.spawn(n_streams)

    installations, reports, alerts, readings, summary = [], [], [], [], []
    stream = 0
    for failure_mode, (history, strategy_name, indicator_id, step_h) in FAILURE_MODES.items():
        for compressor in C.COMPRESSORS:
            rng = np.random.default_rng(seeds[stream])
            stream = stream + 1
            realization = history(rng)

            installations += with_keys_and_dates(realization["installations"], compressor, failure_mode)
            reports += with_keys_and_dates(realization["maintenance_reports"], compressor, failure_mode)
            alerts += with_keys_and_dates(realization["alerts"], compressor, failure_mode)

            # readings of the health indicators; NaN (no reading, e.g. downtime) is written as an empty cell
            indicators = realization["HI"]
            if not isinstance(indicators, dict):
                indicators = {indicator_id: indicators}
            for indicator, values in indicators.items():
                for i, value in enumerate(values):
                    hour = i * step_h
                    if np.isnan(value):
                        value = None
                    else:
                        value = round(float(value), 4)
                    readings.append({"compressor": compressor, "indicator_id": indicator, "hour": hour,
                                     "datetime": to_datetime(hour), "value": value})

            summary.append({
                "compressor": compressor,
                "failure_mode": failure_mode,
                "strategy": strategy_name(),
                "n_items": realization["n_items"],
                "n_corrective": realization["n_corrective"],
                "n_planned": realization["n_planned"],
                "n_service": realization["n_service"],
                "n_alerts": len(realization["alerts"]),
                "n_quench": realization["n_quench"],
                "total_downtime_h": round(realization["total_downtime_h"], 1),
                "availability": round(realization["availability"], 6),
                "monitoring_cost": realization["monitoring_cost"],
                "total_cost": round(realization["total_cost"], 0),
            })

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    write_csv(OUT_DIR / "installations.csv", installations, columns(INSTALLATION_TEMPLATE.keys()))
    write_csv(OUT_DIR / "maintenance_reports.csv", reports, columns(REPORT_TEMPLATE.keys()))
    write_csv(OUT_DIR / "alerts.csv", alerts, columns(ALERT_TEMPLATE.keys()))
    write_csv(OUT_DIR / "sensor_readings.csv", readings, ["compressor", "indicator_id", "hour", "datetime", "value"])
    write_csv(OUT_DIR / "history_summary.csv", summary, list(summary[0].keys()))

    # short report on the screen
    for row in summary:
        print(f"{row['failure_mode']} {row['compressor']} ({row['strategy']}): {row['n_items']} items, "
              f"{row['n_corrective']} failures, {row['n_planned']} planned replacements, {row['n_service']} services, "
              f"{row['n_alerts']} alerts, downtime {row['total_downtime_h']:.0f} h, cost {row['total_cost']:,.0f}")
    print(f"\nwritten to {OUT_DIR}")
