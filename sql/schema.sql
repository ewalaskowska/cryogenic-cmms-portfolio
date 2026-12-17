PRAGMA foreign_keys = ON;

-- =====================================================================
-- schema.sql: structure of the CMMS database (data/cmms.db)
-- Failure modes in the data: F1 (bearing), F2 (shaft seal), F5 (oil cooler),
-- F7 (oil removal). Maintenance types: CM (corrective), PM (preventive,
-- scheduled), CBM (condition-based, triggered by an alert from a health indicator).
-- Moments are text 'YYYY-MM-DD HH:MM'; durations are hours (*_h).
-- =====================================================================

-- Asset registry of the CMMS: system -> subsystem -> component
CREATE TABLE assets (
    asset_id     INTEGER PRIMARY KEY,
    asset_code   TEXT NOT NULL UNIQUE,
    name         TEXT NOT NULL,
    level        TEXT NOT NULL CHECK (level IN ('system','subsystem','component')),
    parent_id    INTEGER REFERENCES assets(asset_id),
    install_date TEXT
);

-- Engineering database: reference list to check the CMMS asset registry against
CREATE TABLE engineering_assets (
    eng_code TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    level    TEXT NOT NULL
);

-- Failure modes from the FMECA (failure analysis)
CREATE TABLE failure_codes (
    failure_code_id    TEXT PRIMARY KEY,
    failure_mode       TEXT NOT NULL,
    failure_mechanism  TEXT NOT NULL,
    maintenance_action TEXT NOT NULL,
    severity_class     TEXT CHECK (severity_class IN ('I','II','III','IV')),
    occurrence_level   TEXT CHECK (occurrence_level IN ('A','B','C','D','E')),
    degradation_trend  TEXT
);

-- Health indicators selected in the failure analysis
CREATE TABLE health_indicators (
    indicator_id    TEXT PRIMARY KEY,
    name            TEXT NOT NULL,
    unit            TEXT,
    indicator_type  TEXT CHECK (indicator_type IN ('measured','derived')),
    failure_code_id TEXT REFERENCES failure_codes(failure_code_id)
);

-- Installed items (bearing, seal, cooler cleaning cycle, filter elements): one row per
-- item from its installation to its removal; removed_at is NULL if it is still in
-- service at the end of the history (censored)
CREATE TABLE installations (
    installation_id INTEGER PRIMARY KEY,
    asset_id        INTEGER NOT NULL REFERENCES assets(asset_id),
    failure_code_id TEXT NOT NULL REFERENCES failure_codes(failure_code_id),
    item_no         INTEGER NOT NULL,           -- 1, 2, ... in the history of this asset and failure mode
    installed_at    TEXT NOT NULL,
    removed_at      TEXT,
    age_h           REAL,                       -- age at the removal, or censored age at the end of the history
    ended_by        TEXT NOT NULL CHECK (ended_by IN ('corrective','planned','censored')),
    UNIQUE (asset_id, failure_code_id, item_no)
);

-- Readings of the health indicators
CREATE TABLE sensor_readings (
    reading_id   INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    asset_id     INTEGER NOT NULL REFERENCES assets(asset_id),
    indicator_id TEXT NOT NULL REFERENCES health_indicators(indicator_id),
    value        REAL
);
CREATE INDEX idx_readings ON sensor_readings (asset_id, indicator_id, ts);

-- Spare parts
CREATE TABLE spare_parts (
    part_id   INTEGER PRIMARY KEY,
    part_code TEXT NOT NULL UNIQUE,
    name      TEXT NOT NULL,
    asset_id  INTEGER REFERENCES assets(asset_id),
    stock_qty INTEGER,
    unit_cost REAL
);

-- Work orders (the maintenance reports)
CREATE TABLE work_orders (
    wo_id                INTEGER PRIMARY KEY,
    asset_id             INTEGER NOT NULL REFERENCES assets(asset_id),
    installation_id      INTEGER REFERENCES installations(installation_id),
    failure_code_id      TEXT REFERENCES failure_codes(failure_code_id),
    wo_type              TEXT NOT NULL CHECK (wo_type IN ('CM','PM','CBM')),
    maintenance_activity TEXT NOT NULL,         -- e.g. 'corrective', 'service', 'planned_replacement', 'condition_based_replacement', 'cleaning'
    origin               TEXT CHECK (origin IN ('schedule','anomaly','failure')),
    status               TEXT NOT NULL CHECK (status IN ('created','planned','in_progress','closed')),
    created_at           TEXT NOT NULL,         -- request: failure, alert or scheduled date
    planned_at           TEXT,                  -- start of the work
    closed_at            TEXT,                  -- work finished, the asset runs again
    wait_h               REAL,                  -- asset stopped, waiting for the crew
    work_h               REAL,                  -- work time
    downtime_h           REAL,                  -- stop of the asset (0 for work in a planned shutdown)
    crew                 TEXT CHECK (crew IN ('fast','slow','workshop','planned')),
    quench               INTEGER CHECK (quench IN (0, 1)),
    cost_part            REAL,
    cost_labour          REAL,
    cost_downtime        REAL,
    cost_quench          REAL,
    cost_helium          REAL,                  -- helium lost (F2: leak of the removed seal)
    cost                 REAL                   -- total cost of the work order
);

-- Anomalies: alerts raised from a health indicator; work_order_id is the work order
-- the alert led to (CBM replacement, or the corrective repair if the item failed first)
CREATE TABLE anomalies (
    anomaly_id    INTEGER PRIMARY KEY,
    asset_id      INTEGER NOT NULL REFERENCES assets(asset_id),
    indicator_id  TEXT NOT NULL REFERENCES health_indicators(indicator_id),
    detected_at   TEXT NOT NULL,
    value         REAL,                         -- value that raised the alert (e.g. monthly mean of H1)
    threshold     REAL,
    outcome       TEXT CHECK (outcome IN ('replaced','failed_during_lead_time','pending')),
    work_order_id INTEGER REFERENCES work_orders(wo_id)
);
