-- =====================================================================
-- checks.sql: data-quality checks of the CMMS, as views (dq_ = data quality).
-- Each view lists the records to correct; v_dq_summary counts them per check.
-- Loaded by db.py with the KPI views, so they exist in data/cmms.db and in its
-- copy with injected defects, data/cmms_dirty.db (see inject_defects.sql).
-- =====================================================================

-- D1. Assets of the CMMS whose code is not in the engineering database (duplicates, wrong codes)
DROP VIEW IF EXISTS v_dq_asset_not_in_engineering;
CREATE VIEW v_dq_asset_not_in_engineering AS
SELECT a.asset_id, a.asset_code, a.name
FROM assets AS a
LEFT JOIN engineering_assets AS e ON e.eng_code = a.asset_code
WHERE e.eng_code IS NULL;

-- D2. Assets of the engineering database that are missing in the CMMS
DROP VIEW IF EXISTS v_dq_asset_missing_in_cmms;
CREATE VIEW v_dq_asset_missing_in_cmms AS
SELECT e.eng_code, e.name
FROM engineering_assets AS e
LEFT JOIN assets AS a ON a.asset_code = e.eng_code
WHERE a.asset_id IS NULL;

-- D3. Same code in both databases, different name
DROP VIEW IF EXISTS v_dq_asset_name_mismatch;
CREATE VIEW v_dq_asset_name_mismatch AS
SELECT a.asset_code, a.name AS name_cmms, e.name AS name_engineering
FROM assets AS a
JOIN engineering_assets AS e ON e.eng_code = a.asset_code
WHERE a.name <> e.name;

-- D4. Work orders closed before they were created
DROP VIEW IF EXISTS v_dq_closed_before_created;
CREATE VIEW v_dq_closed_before_created AS
SELECT wo_id, asset_id, failure_code_id, maintenance_activity, created_at, closed_at
FROM work_orders
WHERE closed_at < created_at;

-- D5. Corrective work orders without a failure code (lost for the KPIs)
DROP VIEW IF EXISTS v_dq_corrective_without_failure_code;
CREATE VIEW v_dq_corrective_without_failure_code AS
SELECT wo_id, asset_id, maintenance_activity, created_at, cost
FROM work_orders
WHERE wo_type = 'CM' AND failure_code_id IS NULL;

-- D6. Total cost different from the sum of its components (tolerance 0.01 for rounding)
DROP VIEW IF EXISTS v_dq_cost_mismatch;
CREATE VIEW v_dq_cost_mismatch AS
SELECT
    wo_id,
    asset_id,
    failure_code_id,
    cost,
    cost_part + cost_labour + cost_downtime + cost_quench + cost_helium AS sum_of_components
FROM work_orders
WHERE ABS(cost - (cost_part + cost_labour + cost_downtime + cost_quench + cost_helium)) > 0.01;

-- D7. Readings outside the physical range of their indicator
DROP VIEW IF EXISTS v_dq_reading_out_of_range;
CREATE VIEW v_dq_reading_out_of_range AS
WITH physical_range (indicator_id, min_value, max_value) AS (
    VALUES ('H1', 0, 20),        -- vibration, mm/s
           ('H3', 0, 5),         -- helium loss rate, kg/day
           ('H4', -20, 150),     -- discharge temperature, degC
           ('H5', 0, 40)         -- oil cooler approach, K
)
SELECT s.reading_id, s.ts, s.asset_id, s.indicator_id, s.value, r.min_value, r.max_value
FROM sensor_readings AS s
JOIN physical_range AS r ON r.indicator_id = s.indicator_id
WHERE s.value < r.min_value OR s.value > r.max_value;

-- Summary: number of records to correct per check
DROP VIEW IF EXISTS v_dq_summary;
CREATE VIEW v_dq_summary AS
SELECT 'D1' AS check_id, 'asset not in the engineering database' AS check_name, COUNT(*) AS n_records FROM v_dq_asset_not_in_engineering
UNION ALL SELECT 'D2', 'asset missing in the CMMS',                 COUNT(*) FROM v_dq_asset_missing_in_cmms
UNION ALL SELECT 'D3', 'asset name differs',                        COUNT(*) FROM v_dq_asset_name_mismatch
UNION ALL SELECT 'D4', 'work order closed before created',          COUNT(*) FROM v_dq_closed_before_created
UNION ALL SELECT 'D5', 'corrective work order without failure code', COUNT(*) FROM v_dq_corrective_without_failure_code
UNION ALL SELECT 'D6', 'total cost differs from its components',    COUNT(*) FROM v_dq_cost_mismatch
UNION ALL SELECT 'D7', 'reading outside the physical range',        COUNT(*) FROM v_dq_reading_out_of_range;
