-- =====================================================================
-- kpi.sql: views with the maintenance KPIs (read by Power BI through the export)
-- Loaded by db.py after the reference data. Period of the history: 105,120 h (12 years).
-- =====================================================================

-- 1. Work orders with the compressor code, the failure mode and the year
DROP VIEW IF EXISTS v_work_orders;
CREATE VIEW v_work_orders AS
SELECT
    w.*,
    a.asset_code,
    f.failure_mode,
    strftime('%Y', w.created_at) AS year
FROM work_orders AS w
JOIN assets AS a ON a.asset_id = w.asset_id
LEFT JOIN failure_codes AS f ON f.failure_code_id = w.failure_code_id;

-- 2. KPIs per compressor and failure mode
DROP VIEW IF EXISTS v_kpi;
CREATE VIEW v_kpi AS
SELECT
    asset_code,
    failure_code_id,
    COUNT(*)                                              AS n_work_orders,
    SUM(CASE WHEN wo_type = 'CM' THEN 1 ELSE 0 END)       AS n_failures,
    AVG(CASE WHEN wo_type = 'CM' THEN work_h END)         AS mttr_h,
    AVG(CASE WHEN wo_type = 'CM' THEN downtime_h END)     AS mean_downtime_failure_h,
    SUM(downtime_h)                                       AS downtime_h,
    (105120 - SUM(downtime_h))
        / NULLIF(SUM(CASE WHEN wo_type = 'CM' THEN 1 ELSE 0 END), 0) AS mtbf_h,
    SUM(cost)                                             AS cost
FROM v_work_orders
GROUP BY asset_code, failure_code_id;

-- 3. Availability of each compressor (all failure modes together)
DROP VIEW IF EXISTS v_availability;
CREATE VIEW v_availability AS
SELECT
    asset_code,
    SUM(downtime_h)                    AS downtime_h,
    1 - SUM(downtime_h) / 105120.0     AS availability
FROM v_work_orders
GROUP BY asset_code;

-- 4. Costs per compressor, failure mode and type of maintenance, by cost component
DROP VIEW IF EXISTS v_costs;
CREATE VIEW v_costs AS
SELECT
    asset_code,
    failure_code_id,
    wo_type,
    COUNT(*)            AS n_work_orders,
    SUM(cost_part)      AS cost_part,
    SUM(cost_labour)    AS cost_labour,
    SUM(cost_downtime)  AS cost_downtime,
    SUM(cost_quench)    AS cost_quench,
    SUM(cost_helium)    AS cost_helium,
    SUM(cost)           AS cost
FROM v_work_orders
GROUP BY asset_code, failure_code_id, wo_type
ORDER BY asset_code, failure_code_id, wo_type;

-- 5. Share of corrective (CM), preventive (PM) and condition-based (CBM) maintenance
DROP VIEW IF EXISTS v_wo_type_share;
CREATE VIEW v_wo_type_share AS
SELECT
    wo_type,
    COUNT(*)                                   AS n_work_orders,
    COUNT(*) * 1.0 / SUM(COUNT(*)) OVER ()     AS share_count,
    SUM(cost)                                  AS cost,
    SUM(cost) / SUM(SUM(cost)) OVER ()         AS share_cost
FROM v_work_orders
GROUP BY wo_type;

-- 6. Bad actors: compressor and failure mode ranked by cost, with the cumulative share (Pareto)
DROP VIEW IF EXISTS v_bad_actors;
CREATE VIEW v_bad_actors AS
WITH per_item AS (
    SELECT
        asset_code,
        failure_code_id,
        SUM(cost)       AS cost,
        SUM(downtime_h) AS downtime_h
    FROM v_work_orders
    GROUP BY asset_code, failure_code_id
)
SELECT
    asset_code,
    failure_code_id,
    cost,
    downtime_h,
    RANK() OVER (ORDER BY cost DESC)                         AS rank_cost,
    cost / SUM(cost) OVER ()                                 AS share_cost,
    SUM(cost) OVER (ORDER BY cost DESC) / SUM(cost) OVER ()  AS cumulative_share_cost,
    RANK() OVER (ORDER BY downtime_h DESC)                   AS rank_downtime
FROM per_item
ORDER BY cost DESC;

-- 7. Cost per year, compressor and failure mode (trend)
DROP VIEW IF EXISTS v_costs_by_year;
CREATE VIEW v_costs_by_year AS
SELECT
    year,
    asset_code,
    failure_code_id,
    COUNT(*)   AS n_work_orders,
    SUM(cost)  AS cost
FROM v_work_orders
GROUP BY year, asset_code, failure_code_id
ORDER BY year, asset_code, failure_code_id;