""" Builds the CMMS database data/cmms.db from the SQL files and the synthetic history of the cryogenic plant. """

import sqlite3
import shutil  
from pathlib import Path
import csv                                  
from datetime import datetime, timedelta       
from config import config_common as C           
from config import config_f1 as F               


# paths
ROOT = Path(__file__).resolve().parent.parent      # project folder (this file is in src)
DB_FILE = ROOT / "data" / "cmms.db"
SQL_DIR = ROOT / "sql"
HISTORY_DIR = ROOT / "data" / "history"
DIRTY_FILE = ROOT / "data" / "cmms_dirty.db"    # for quality testing

# hour 0 of the system lifetime, as a date (to turn hours into dates)
START = datetime.strptime(C.START_DATE, "%Y-%m-%d %H:%M")
# work order type and origin of each maintenance activity
#   CM : corrective, after a failure     origin: failure
#   PM : preventive, on a schedule       origin: schedule
#   CBM: condition-based, after an alert origin: anomaly
WO_TYPE = {
    "corrective": ("CM", "failure"),
    "corrective_cleaning": ("CM", "failure"),
    "service": ("PM", "schedule"),
    "cleaning": ("PM", "schedule"),
    "planned_replacement": ("PM", "schedule"),
    "condition_based_replacement": ("CBM", "anomaly"),
}

# health indicator that raises the alerts of each failure mode, and its alert level
ALERT_INDICATOR = {"F1": ("H1", F.F1_H1_ALERT)}

def read_csv(name):
    """Rows of a file of data/history/ as a list of dictionaries (empty cells become None)."""
    with open(HISTORY_DIR / name, newline="") as f:
        rows = list(csv.DictReader(f))

    # an empty cell means "no value" (e.g. removed_time of a bearing still running at the end)
    for row in rows:
        for key, value in row.items():
            if value == "":
                row[key] = None
    return rows


def new_database():
    """A new database with the tables and the reference data; an old file is replaced.
    Returns the connection to the database."""
    # remove the old database, so that it is always built from the SQL files
    if DB_FILE.exists():
        DB_FILE.unlink()
    # connect (SQLite creates the file) and switch on the foreign key checks
    con = sqlite3.connect(DB_FILE)
    con.execute("PRAGMA foreign_keys = ON")
    # tables first, then the reference data that uses them, then the KPI views
    con.executescript((SQL_DIR / "schema.sql").read_text())
    con.executescript((SQL_DIR / "reference_data.sql").read_text())
    con.executescript((SQL_DIR / "kpi.sql").read_text())
    con.executescript((SQL_DIR / "data_quality" / "checks.sql").read_text())
    return con

    return con


def load_installations(con, asset_id):
    """Installed items; returns the installation_id of each (compressor, failure mode, item)."""
    installation_id = {}
    for row in read_csv("installations.csv"):
        cursor = con.execute(
            "INSERT INTO installations (asset_id, failure_code_id, item_no, installed_at, removed_at, age_h, ended_by) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (asset_id[row["compressor"]], row["failure_mode"], int(row["item_id"]),
             row["installed_datetime"], row["removed_datetime"], float(row["age_h"]), row["ended_by"]))
        # remember the number given by the database, the work orders refer to it
        installation_id[(row["compressor"], row["failure_mode"], row["item_id"])] = cursor.lastrowid
    return installation_id


def load_work_orders(con, asset_id, installation_id):
    """Work orders; returns the wo_id of each renewal (compressor, failure mode, item, activity),
    used to link the alerts to the work orders they led to."""
    wo_id = {}
    for row in read_csv("maintenance_reports.csv"):
        wo_type, origin = WO_TYPE[row["maintenance_activity"]]

        # start of the work as a date: the end of the work minus the work time
        work_start_hour = float(row["activity_performed_time"]) - float(row["work_h"])
        planned_at = (START + timedelta(hours=work_start_hour)).strftime("%Y-%m-%d %H:%M")

        cursor = con.execute(
            "INSERT INTO work_orders (asset_id, installation_id, failure_code_id, wo_type, maintenance_activity, origin, "
            "status, created_at, planned_at, closed_at, wait_h, work_h, downtime_h, crew, quench, "
            "cost_part, cost_labour, cost_downtime, cost_quench, cost_helium, cost) "
            "VALUES (?, ?, ?, ?, ?, ?, 'closed', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (asset_id[row["compressor"]],
             installation_id.get((row["compressor"], row["failure_mode"], row["item_id"])),
             row["failure_mode"], wo_type, row["maintenance_activity"], origin,
             row["activity_requested_datetime"], planned_at, row["activity_performed_datetime"],
             float(row["wait_h"]), float(row["work_h"]), float(row["downtime_h"]), row["crew"],
             1 if row["quench"] == "True" else 0,
             float(row["cost_part"]), float(row["cost_labour"]), float(row["cost_downtime"]),
             float(row["cost_quench"]), float(row["cost_helium"]), float(row["cost_total"])))
        wo_id[(row["compressor"], row["failure_mode"], row["item_id"], row["maintenance_activity"])] = cursor.lastrowid
    return wo_id


def load_anomalies(con, asset_id, wo_id):
    """Alerts, each linked to the work order it led to: the condition-based replacement, or the
    corrective repair if the item failed during the lead time; none if the replacement is after the end."""
    for row in read_csv("alerts.csv"):
        indicator, threshold = ALERT_INDICATOR[row["failure_mode"]]
        item = (row["compressor"], row["failure_mode"], row["item_id"])
        if row["outcome"] == "replaced":
            work_order = wo_id.get(item + ("condition_based_replacement",))
        elif row["outcome"] == "failed_during_lead_time":
            work_order = wo_id.get(item + ("corrective",))
        else:
            work_order = None
        con.execute(
            "INSERT INTO anomalies (asset_id, indicator_id, detected_at, value, threshold, outcome, work_order_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (asset_id[row["compressor"]], indicator, row["alert_datetime"], float(row["HI_value"]),
             threshold, row["outcome"], work_order))


def load_sensor_readings(con, asset_id):
    """Readings of the health indicators; hours without a reading (downtime) are not stored."""
    with open(HISTORY_DIR / "sensor_readings.csv", newline="") as f:
        readings = [(row["datetime"], asset_id[row["compressor"]], row["indicator_id"], float(row["value"]))
                    for row in csv.DictReader(f) if row["value"] != ""]
    # one call for all the rows: much faster than one INSERT per row
    con.executemany("INSERT INTO sensor_readings (ts, asset_id, indicator_id, value) VALUES (?, ?, ?, ?)", readings)

if __name__ == "__main__":
    con = new_database()

    # asset_id of each compressor: the history uses the codes (C1, C2), the database the numbers
    asset_id = dict(con.execute("SELECT asset_code, asset_id FROM assets").fetchall())

    # the history, table by table; each step uses the numbers given in the step before
    installation_id = load_installations(con, asset_id)
    wo_id = load_work_orders(con, asset_id, installation_id)
    load_anomalies(con, asset_id, wo_id)
    load_sensor_readings(con, asset_id)
    con.commit()                            # save the changes to the file

    # check: number of rows in each table and rows that point to nothing (foreign keys)
    for (table,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
        print(f"{table:<20}{con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]:>10,}")
    problems = con.execute("PRAGMA foreign_key_check").fetchall()
    print(f"\nforeign key problems: {len(problems)}")

    con.close()                             # close the connection
    print(f"written to {DB_FILE}")

    # "Dirty cmms for quality check"
    shutil.copy(DB_FILE, DIRTY_FILE)
    dirty = sqlite3.connect(DIRTY_FILE)
    dirty.executescript((SQL_DIR / "data_quality" / "inject_defects.sql").read_text())
    dirty.close()
    print(f"written to {DIRTY_FILE}")
