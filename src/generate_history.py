"""History of the plant for the CMMS: one realization of bearing F1 per compressor (C1, C2).

The strategy is the one with the lowest mean cost in the strategy comparison
(data/strategy_comparison.csv, from maintenance_strategy_optimization.py). Each compressor gets
its own random stream, independent of the train, validation and test sets ("history" in rng.py),
so the history is not a copy of any realization used to choose the strategy.

Run from the src folder:  python generate_history.py
Writes to data/history/:
    bearings.csv              one row per bearing installed in C1 and C2
    maintenance_reports.csv   one row per work order (corrective repair, planned replacement, service)
    alerts.csv                one row per alert raised from H1 (CBM)
    H1_hourly.csv             H1 of each compressor in each hour (empty during downtime)
    history_summary.csv       one row per compressor: numbers of work orders, downtime, cost
Every moment (*_time, hours since the start of the system lifetime) also gets its calendar date
(*_datetime), counted from START_DATE in config_common.py.
"""
import csv
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from config import config_common as C
from config.maintenance_policy import STRATEGIES
from config.maintenance_reports import BEARING_TEMPLATE, REPORT_TEMPLATE, ALERT_TEMPLATE
from degradation_generator import one_cycle
from rng import get_rng

DATA_DIR = Path(__file__).resolve().parent.parent / "data"
COMPARISON_FILE = DATA_DIR / "strategy_comparison.csv"
OUT_DIR = DATA_DIR / "history"
START = datetime.strptime(C.START_DATE, "%Y-%m-%d %H:%M")      # hour 0 of the system lifetime


def chosen_strategy():
    """Name of the strategy with the lowest mean cost in the strategy comparison."""
    if not COMPARISON_FILE.exists():
        raise FileNotFoundError(f"{COMPARISON_FILE} not found: run maintenance_strategy_optimization.py first")
    with open(COMPARISON_FILE, newline="") as f:
        rows = list(csv.DictReader(f))
    best = min(rows, key=lambda row: float(row["mean_cost"]))
    return best["strategy"]


def to_datetime(hour):
    """Calendar date of a moment on the time axis of the system (None stays None)."""
    if hour is None:
        return None
    return (START + timedelta(hours=float(hour))).strftime("%Y-%m-%d %H:%M")


def with_compressor_and_dates(records, compressor):
    """Copies of the records with the compressor and the calendar date of every *_time field."""
    rows = []
    for record in records:
        row = {"compressor": compressor}
        for key, value in record.items():
            row[key] = value
            if key.endswith("_time"):
                row[key.replace("_time", "_datetime")] = to_datetime(value)
        rows.append(row)
    return rows


def columns(template_keys):
    """Column order of a file: the compressor, then the fields of the record, each *_time
    followed by its calendar date *_datetime."""
    cols = ["compressor"]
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
    strategy_name = chosen_strategy()
    strategy = STRATEGIES[strategy_name]

    # one independent random stream per compressor, from the "history" stream of rng.py
    history_rng = get_rng("history")
    compressor_seeds = history_rng.bit_generator.seed_seq.spawn(len(C.COMPRESSORS))

    bearings, reports, alerts, summary = [], [], [], []
    H1_hours = C.SYSTEM_HOURS
    H1_dates = [to_datetime(h) for h in H1_hours]
    H1_rows = []

    for compressor, seed in zip(C.COMPRESSORS, compressor_seeds):
        rng = np.random.default_rng(seed)
        path = one_cycle(rng)                                   # first bearing of this compressor
        realization = strategy(path, rng)

        bearings += with_compressor_and_dates(realization["bearings"], compressor)
        reports += with_compressor_and_dates(realization["maintenance_reports"], compressor)
        alerts += with_compressor_and_dates(realization["alerts"], compressor)

        # H1 of the compressor in each hour; NaN (downtime) is written as an empty cell
        for hour, date, value in zip(H1_hours, H1_dates, realization["H1"]):
            if np.isnan(value):
                value = None
            else:
                value = round(float(value), 4)
            H1_rows.append({"compressor": compressor, "hour": int(hour), "datetime": date, "H1": value})

        summary.append({
            "compressor": compressor,
            "strategy": strategy_name,
            "n_bearings": realization["n_bearings"],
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
    write_csv(OUT_DIR / "bearings.csv", bearings, columns(BEARING_TEMPLATE.keys()))
    write_csv(OUT_DIR / "maintenance_reports.csv", reports, columns(REPORT_TEMPLATE.keys()))
    write_csv(OUT_DIR / "alerts.csv", alerts, columns(ALERT_TEMPLATE.keys()))
    write_csv(OUT_DIR / "H1_hourly.csv", H1_rows, ["compressor", "hour", "datetime", "H1"])
    write_csv(OUT_DIR / "history_summary.csv", summary, list(summary[0].keys()))

    # short report on the screen
    print(f"strategy: {strategy_name} (lowest mean cost in {COMPARISON_FILE.name})\n")
    for row in summary:
        print(f"{row['compressor']}: {row['n_bearings']} bearings, {row['n_corrective']} failures, "
              f"{row['n_planned']} planned replacements, {row['n_service']} services, {row['n_alerts']} alerts, "
              f"downtime {row['total_downtime_h']:.0f} h, availability {row['availability']:.5f}, "
              f"cost {row['total_cost']:,.0f}")
    print(f"\nwritten to {OUT_DIR}")
