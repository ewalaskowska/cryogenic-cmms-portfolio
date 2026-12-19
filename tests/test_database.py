"""Automated tests of the CMMS database.

1. Schema: the rules written into sql/schema.sql (CHECK, FOREIGN KEY, UNIQUE, NOT NULL)
   reject wrong records. Runs on a small database in memory, no data needed.
2. Data quality checks: every defect injected into data/cmms_dirty.db is found, and the
   clean database has no defect apart from real sensor findings (D7).
3. KPI views: the views agree with each other (costs, failures, shares).

Parts 2 and 3 need data/cmms.db and data/cmms_dirty.db (run db.py first); without them
those tests are skipped.

Run from the project folder:  python -m pytest
"""

import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_FILE = ROOT / "sql" / "schema.sql"
CLEAN_DB = ROOT / "data" / "cmms.db"
DIRTY_DB = ROOT / "data" / "cmms_dirty.db"

# number of records each check must find in addition on the dirty copy
# (sql/data_quality/inject_defects.sql: D7 injects two readings out of range)
INJECTED = {"D1": 1, "D2": 1, "D3": 1, "D4": 1, "D5": 1, "D6": 1, "D7": 2}

TOLERANCE = 1e-6   # for sums of costs and shares


# ---------------------------------------------------------------------------
# 1. Schema
# ---------------------------------------------------------------------------

@pytest.fixture
def con():
    """Empty CMMS schema in memory with a minimal valid asset tree."""
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys = ON")
    con.executescript(SCHEMA_FILE.read_text())
    con.executescript("""
        INSERT INTO assets (asset_id, asset_code, name, level, parent_id) VALUES
            (1, 'HRP', 'Helium Refrigeration Plant', 'system', NULL),
            (2, 'CS', 'Compressor station', 'subsystem', 1),
            (3, 'C1', 'Compressor 1', 'component', 2);
        INSERT INTO failure_codes (failure_code_id, failure_mode, failure_mechanism,
                                   maintenance_action, severity_class, occurrence_level)
            VALUES ('F1', 'High vibration, bearing seizure', 'Fatigue', 'Replace bearing', 'II', 'C');
        INSERT INTO health_indicators (indicator_id, name, unit, indicator_type, failure_code_id)
            VALUES ('H1', 'Vibration RMS', 'mm/s', 'measured', 'F1');
    """)
    yield con
    con.close()


def test_valid_records_are_accepted(con):
    con.execute("""INSERT INTO work_orders (asset_id, failure_code_id, wo_type,
                       maintenance_activity, origin, status, created_at)
                   VALUES (3, 'F1', 'CM', 'corrective', 'failure', 'closed', '2020-01-01 00:00')""")
    n_assets = con.execute("SELECT COUNT(*) FROM assets").fetchone()[0]
    n_orders = con.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0]
    assert n_assets == 3
    assert n_orders == 1


# each wrong record and the rule of the schema that must stop it
WRONG_RECORDS = {
    "level not in the list (CHECK)":
        "INSERT INTO assets VALUES (10, 'X1', 'Item', 'part', 2, NULL)",
    "parent asset does not exist (FOREIGN KEY)":
        "INSERT INTO assets VALUES (10, 'X1', 'Item', 'component', 99, NULL)",
    "asset code already used (UNIQUE)":
        "INSERT INTO assets VALUES (10, 'C1', 'Item', 'component', 2, NULL)",
    "asset without a name (NOT NULL)":
        "INSERT INTO assets VALUES (10, 'X1', NULL, 'component', 2, NULL)",
    "severity class not in I-IV (CHECK)":
        """INSERT INTO failure_codes (failure_code_id, failure_mode, failure_mechanism,
                                      maintenance_action, severity_class)
           VALUES ('F9', 'Mode', 'Mechanism', 'Action', 'V')""",
    "indicator for an unknown failure mode (FOREIGN KEY)":
        "INSERT INTO health_indicators VALUES ('H9', 'Name', 'K', 'measured', 'F9')",
    "reading of an unknown asset (FOREIGN KEY)":
        "INSERT INTO sensor_readings (ts, asset_id, indicator_id, value) VALUES ('2020-01-01 00:00', 99, 'H1', 1.5)",
    "work order type not CM, PM or CBM (CHECK)":
        """INSERT INTO work_orders (asset_id, wo_type, maintenance_activity, status, created_at)
           VALUES (3, 'XX', 'corrective', 'closed', '2020-01-01 00:00')""",
    "work order status not in the lifecycle (CHECK)":
        """INSERT INTO work_orders (asset_id, wo_type, maintenance_activity, status, created_at)
           VALUES (3, 'CM', 'corrective', 'done', '2020-01-01 00:00')""",
    "work order for an unknown asset (FOREIGN KEY)":
        """INSERT INTO work_orders (asset_id, wo_type, maintenance_activity, status, created_at)
           VALUES (99, 'CM', 'corrective', 'closed', '2020-01-01 00:00')""",
}


@pytest.mark.parametrize("sql", WRONG_RECORDS.values(), ids=WRONG_RECORDS.keys())
def test_wrong_record_is_rejected(con, sql):
    # the database must raise an integrity error instead of storing the record
    with pytest.raises(sqlite3.IntegrityError):
        con.execute(sql)


# ---------------------------------------------------------------------------
# 2. Data quality checks
# ---------------------------------------------------------------------------

def dq_summary(db_file):
    """Number of records found by each check, as {check_id: n_records}."""
    if not db_file.exists():
        pytest.skip(f"{db_file.name} not found: run db.py first")
    con = sqlite3.connect(db_file)
    rows = con.execute("SELECT check_id, n_records FROM v_dq_summary").fetchall()
    con.close()
    return dict(rows)


def test_clean_database_has_no_cmms_defects():
    # D1-D6 check the CMMS records themselves; they must be empty on clean data
    clean = dq_summary(CLEAN_DB)
    for check_id in ["D1", "D2", "D3", "D4", "D5", "D6"]:
        assert clean[check_id] == 0, f"{check_id} finds {clean[check_id]} records on clean data"


def test_every_injected_defect_is_found():
    # the dirty copy has the clean records plus the injected defects
    clean = dq_summary(CLEAN_DB)
    dirty = dq_summary(DIRTY_DB)
    for check_id, n_injected in INJECTED.items():
        found = dirty[check_id] - clean[check_id]
        assert found == n_injected, f"{check_id}: found {found}, injected {n_injected}"


# ---------------------------------------------------------------------------
# 3. KPI views
# ---------------------------------------------------------------------------

@pytest.fixture
def clean_con():
    if not CLEAN_DB.exists():
        pytest.skip("cmms.db not found: run db.py first")
    con = sqlite3.connect(CLEAN_DB)
    yield con
    con.close()


def scalar(con, sql):
    return con.execute(sql).fetchone()[0]


def test_cost_of_each_work_order_is_the_sum_of_its_components(clean_con):
    worst = scalar(clean_con, """
        SELECT MAX(ABS(cost - (cost_part + cost_labour + cost_downtime + cost_quench + cost_helium)))
        FROM v_work_orders""")
    assert worst < TOLERANCE


def test_cost_views_give_the_same_total(clean_con):
    total = scalar(clean_con, "SELECT SUM(cost) FROM v_work_orders")
    for view in ["v_kpi", "v_costs", "v_wo_type_share", "v_costs_by_year", "v_bad_actors"]:
        view_total = scalar(clean_con, f"SELECT SUM(cost) FROM {view}")
        assert abs(view_total - total) < TOLERANCE, f"{view}: {view_total} instead of {total}"


def test_failures_in_kpi_equal_corrective_work_orders(clean_con):
    failures = scalar(clean_con, "SELECT SUM(n_failures) FROM v_kpi")
    corrective = scalar(clean_con, "SELECT COUNT(*) FROM v_work_orders WHERE wo_type = 'CM'")
    assert failures == corrective


def test_availability_is_between_0_and_1(clean_con):
    low = scalar(clean_con, "SELECT MIN(availability) FROM v_availability")
    high = scalar(clean_con, "SELECT MAX(availability) FROM v_availability")
    assert 0 <= low <= high <= 1


def test_shares_add_up_to_one(clean_con):
    type_share = scalar(clean_con, "SELECT SUM(share_cost) FROM v_wo_type_share")
    pareto_end = scalar(clean_con, "SELECT MAX(cumulative_share_cost) FROM v_bad_actors")
    assert abs(type_share - 1) < TOLERANCE
    assert abs(pareto_end - 1) < TOLERANCE
