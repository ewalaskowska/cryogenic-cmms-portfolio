"""Export of the CMMS data for Power BI: one CSV file per view, written to data/powerbi/.

Reads the KPI views and the data-quality summary from the databases built by db.py, the daily
means of the sensor readings and the comparison of the F1 strategies. Power BI imports the CSV
files (Get data > Text/CSV); after a new run of db.py, a refresh in Power BI reads the new numbers.

Run from the src folder (after db.py):  python export_powerbi.py
"""
import csv
import shutil
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent      # project folder (this file is in src)
DB_FILE = ROOT / "data" / "cmms.db"
DIRTY_FILE = ROOT / "data" / "cmms_dirty.db"
OUT_DIR = ROOT / "data" / "powerbi"

# KPI views of the clean database, exported as they are
KPI_VIEWS = ["v_work_orders", "v_kpi", "v_availability", "v_costs",
             "v_wo_type_share", "v_bad_actors", "v_costs_by_year"]

# daily mean of each indicator on each compressor (from about 640,000 hourly readings)
DAILY_READINGS = """
    SELECT
        a.asset_code,
        s.indicator_id,
        date(s.ts)     AS day,
        AVG(s.value)   AS value
    FROM sensor_readings AS s
    JOIN assets AS a ON a.asset_id = s.asset_id
    GROUP BY a.asset_code, s.indicator_id, date(s.ts)
    ORDER BY a.asset_code, s.indicator_id, day
"""


def write_query(con, query, path):
    """Run a query and write its result, with the column names, to a CSV file."""
    cursor = con.execute(query)
    columns = [description[0] for description in cursor.description]
    rows = cursor.fetchall()
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(columns)
        writer.writerows(rows)
    print(f"{path.name:<30}{len(rows):>8,} rows")


if __name__ == "__main__":
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    con = sqlite3.connect(DB_FILE)
    for view in KPI_VIEWS:
        write_query(con, f"SELECT * FROM {view}", OUT_DIR / f"{view}.csv")
    write_query(con, DAILY_READINGS, OUT_DIR / "sensor_readings_daily.csv")
    con.close()

    # data-quality summary of both databases in one table: column "data" says which one
    clean = sqlite3.connect(DB_FILE)
    clean.execute("ATTACH DATABASE ? AS dirty", (str(DIRTY_FILE),))
    write_query(clean, """
        SELECT 'clean' AS data, * FROM main.v_dq_summary
        UNION ALL
        SELECT 'with injected defects', * FROM dirty.v_dq_summary
    """, OUT_DIR / "v_dq_summary.csv")
    clean.close()

    # comparison of the F1 strategies (written by f1_bearing.strategy_optimization)
    shutil.copy(ROOT / "data" / "strategy_comparison.csv", OUT_DIR / "strategy_comparison.csv")
    print(f"{'strategy_comparison.csv':<30}  copied")
    print(f"\nwritten to {OUT_DIR}")
