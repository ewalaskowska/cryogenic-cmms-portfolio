-- =====================================================================
-- reference_data.sql
-- Reference data entered by hand (not random, not produced by the generator).
-- Load after schema.sql, in the same connection:
--   rm -f data/cmms.db
--   sqlite3 data/cmms.db ".read sql/schema.sql" ".read sql/reference_data.sql"
-- The order of the sections matters (foreign keys): parents before children,
-- failure_codes before health_indicators.
-- =====================================================================

PRAGMA foreign_keys = ON;

-- ---------------------------------------------------------------------
-- 0.1 assets: asset hierarchy from the document "System description"
-- Levels: system -> subsystem -> component
-- asset_id is only a technical key; people identify assets by asset_code.
-- ---------------------------------------------------------------------
INSERT INTO assets (asset_id, asset_code, name, level, parent_id) VALUES
  -- system
  (1,  'HRP', 'Helium refrigeration system',     'system',    NULL),
  -- subsystems
  (2,  'CS',  'Compressor station',              'subsystem', 1),
  (3,  'CB',  'Cold box',                        'subsystem', 1),
  -- components of the Compressor station (CS)
  (4,  'C1',  'Screw compressor 1',              'component', 2),
  (5,  'C2',  'Screw compressor 2',              'component', 2),
  (7,  'OR1', 'Oil removal system',              'component', 2),
  (8,  'B1',  'Helium buffer tank',              'component', 2),
  -- components of the Cold box (CB)
  (6,  'HX0', 'Warm heat exchanger',             'component', 3),
  (9,  'P1',  'LN2 precooler',                   'component', 3),
  (10, 'HX1', 'Counter-flow heat exchanger 1',   'component', 3),
  (11, 'HX2', 'Counter-flow heat exchanger 2',   'component', 3),
  (12, 'HX3', 'Counter-flow heat exchanger 3',   'component', 3),
  (13, 'T1',  'Turbo-expander 1',                'component', 3),
  (14, 'T2',  'Turbo-expander 2',                'component', 3),
  (15, 'V1',  'Joule-Thomson valve',             'component', 3),
  (16, 'V2',  'Control valve 2',                 'component', 3),
  (17, 'V3',  'Control valve 3',                 'component', 3),
  (18, 'V4',  'Control valve 4',                 'component', 3);

-- ---------------------------------------------------------------------
-- 0.2 engineering_assets: the engineering database, a reference list to
-- compare the CMMS asset registry against. eng_code corresponds to asset_code.
-- Data-quality defects (duplicates, missing assets, mismatched codes) are
-- injected into assets later; this table stays clean.
-- ---------------------------------------------------------------------
INSERT INTO engineering_assets (eng_code, name, level) VALUES
  ('HRP', 'Helium refrigeration system',     'system'),
  ('CS',  'Compressor station',              'subsystem'),
  ('CB',  'Cold box',                        'subsystem'),
  ('C1',  'Screw compressor 1',              'component'),
  ('C2',  'Screw compressor 2',              'component'),
  ('OR1', 'Oil removal system',              'component'),
  ('B1',  'Helium buffer tank',              'component'),
  ('HX0', 'Warm heat exchanger',             'component'),
  ('P1',  'LN2 precooler',                   'component'),
  ('HX1', 'Counter-flow heat exchanger 1',   'component'),
  ('HX2', 'Counter-flow heat exchanger 2',   'component'),
  ('HX3', 'Counter-flow heat exchanger 3',   'component'),
  ('T1',  'Turbo-expander 1',                'component'),
  ('T2',  'Turbo-expander 2',                'component'),
  ('V1',  'Joule-Thomson valve',             'component'),
  ('V2',  'Control valve 2',                 'component'),
  ('V3',  'Control valve 3',                 'component'),
  ('V4',  'Control valve 4',                 'component');

-- ---------------------------------------------------------------------
-- 0.3 failure_codes: the failure modes in the data (F1, F2, F5, F7), from the FMECA
-- in docs/failure_analysis.pdf. F3, F4 and F6 are not critical or not observable
-- (Appendix A, section 1) and have no data, so they are not listed.
--
-- Allowed values (CHECK constraints in the schema):
--   severity_class   : 'I', 'II', 'III', 'IV'
--   occurrence_level : 'A', 'B', 'C', 'D', 'E'
-- degradation_trend (free text, one convention):
--   'gradual linear', 'gradual non-linear', 'sudden', 'unknown'
-- ---------------------------------------------------------------------
INSERT INTO failure_codes (failure_code_id, failure_mode, failure_mechanism, maintenance_action, severity_class, occurrence_level, degradation_trend) VALUES
  ('F1', 'High vibration, bearing seizure',                    'Bearing wear and damage',                                   'Renew bearing',                                     'II',  'B', 'gradual non-linear'),
  ('F2', 'External helium / oil leakage at shaft',             'Shaft seal wear',                                           'Renew seal',                                        'III', 'C', 'unknown'),
  ('F5', 'High discharge temperature',                         'Oil cooler fouling',                                        'Clean cooler',                                      'III', 'C', 'gradual linear'),
  ('F7', 'Oil carry-over into the cold box',                   'Saturation of coalescing filters and adsorber with oil',    'Replace filter elements, regenerate or replace adsorber', 'II', 'B', 'gradual linear');

-- ---------------------------------------------------------------------
-- 0.4 health_indicators: the indicators selected in docs/failure_analysis.pdf.
-- H2 (motor current) and H7 (oil content downstream of OR1) were rejected there,
-- so they are not listed. Inserted after 0.3 (they reference a failure code).
--
-- indicator_type: 'measured' or 'derived'
-- ---------------------------------------------------------------------
INSERT INTO health_indicators (indicator_id, name, unit, indicator_type, failure_code_id) VALUES
  ('H1', 'Vibration RMS',                                        'mm/s',        'measured', 'F1'),
  ('H3', 'Helium inventory loss rate',                           'kg/day',      'derived',  'F2'),
  ('H4', 'Discharge temperature at constant load',               'degC',        'measured', 'F5'),
  ('H5', 'Oil cooler approach',                                  'K',           'derived',  'F5'),
  ('H6', 'Pressure drop across oil removal, corrected for flow', 'mbar/(g/s)',  'derived',  'F7');
