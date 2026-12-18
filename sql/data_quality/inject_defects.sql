-- =====================================================================
-- inject_defects.sql: data-quality defects put into a COPY of the CMMS
-- database on purpose (data/cmms_dirty.db), to show that the checks in
-- checks.sql find them. The clean database data/cmms.db is not changed, so
-- the KPIs stay correct. Every defect is a typical error of a real CMMS.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- D1. Duplicate asset: compressor C1 entered a second time, with another code and a typo
INSERT INTO assets (asset_id, asset_code, name, level, parent_id) VALUES
  (19, 'C-1', 'Screw compresor 1', 'component', 2);

-- D2. Missing asset: control valve V4 is in the engineering database but not in the CMMS
DELETE FROM assets WHERE asset_code = 'V4';

-- D3. Name mismatch: same code as in the engineering database, the name has a typo
UPDATE assets SET name = 'Counter-flow heat exchnager 2' WHERE asset_code = 'HX2';

-- D4. Work order closed before it was created (month of the closing date typed wrong by hand)
UPDATE work_orders
SET closed_at = strftime('%Y-%m-%d %H:%M', created_at, '-2 months')
WHERE wo_id = (SELECT MIN(wo_id) FROM work_orders WHERE wo_type = 'PM' AND failure_code_id = 'F5');

-- D5. Corrective work order without a failure code: the failure is lost for the KPIs
UPDATE work_orders
SET failure_code_id = NULL
WHERE wo_id = (SELECT MIN(wo_id) FROM work_orders WHERE wo_type = 'CM' AND failure_code_id = 'F2');

-- D6. Total cost that does not match its components (labour typed twice into the total)
UPDATE work_orders
SET cost = cost + cost_labour
WHERE wo_id = (SELECT MIN(wo_id) FROM work_orders WHERE wo_type = 'PM' AND failure_code_id = 'F1');

-- D7. Sensor readings outside the physical range (sensor fault, wrong unit)
UPDATE sensor_readings SET value = -3.0
WHERE reading_id = (SELECT MIN(reading_id) FROM sensor_readings WHERE indicator_id = 'H1');
UPDATE sensor_readings SET value = 999.0
WHERE reading_id = (SELECT MAX(reading_id) FROM sensor_readings WHERE indicator_id = 'H5');
