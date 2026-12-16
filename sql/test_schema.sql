PRAGMA foreign_keys = ON; -- PRAGMA to polecenie do silnika do pilnowania integralności danych, w tym przypadku włącza sprawdzanie kluczy obcych.

-- 1. POPRAWNE DANE (wszystko ma przejść bez błędu)
-- assets: system -> subsystem -> 2 komponenty (HRP, SS1, C1, C2)
INSERT INTO assets (asset_id, asset_code, name, level, parent_id)
VALUES (1, 'HRP', 'Helium Refrigeration Plant', 'system', NULL),
       (2, 'CS', 'Compressor station', 'subsystem', 1),
       (3, 'CB', 'Cold Box', 'subsystem', 1),
       (4, 'C1', 'Compressor 1', 'component', 2),
       (5, 'C2', 'Compressor 2', 'component', 2),
       (6, 'HX0', 'Heat Exchanger 0', 'component', 3);

-- failure_codes: F1 (bearing seizure), severity II, occurrence B
INSERT INTO failure_codes (failure_code_id, failure_mode, failure_mechanism, maintenance_action, severity_class, occurrence_level, degradation_trend)
VALUES ('F1', 'bearing seizure', 'vibration wear', 'Replace bearing', 'II', 'B', 'gradual non-linear');

-- health_indicators: H1 wibracje, powiązany z F1
INSERT INTO health_indicators (indicator_id, name, unit, indicator_type, failure_code_id)
VALUES ('H1', 'Vibration RMS', 'mm/s', 'measured', 'F1');

-- sensor_readings: 3 odczyty H1 dla C1 (asset_id = 4), rosnące w czasie
INSERT INTO sensor_readings (reading_id, ts, asset_id, indicator_id, value)
VALUES (1, '2026-01-01 08:00:00', 4, 'H1', 1.8),
       (2, '2026-01-02 08:00:00', 4, 'H1', 2.1),
       (3, '2026-01-03 08:00:00', 4, 'H1', 2.6);

-- work_orders: 1 zlecenie CM dla C1 z kodem F1
INSERT INTO work_orders (wo_id, asset_id, failure_code_id, wo_type, maintenance_activity, origin, status, created_at, planned_at, closed_at, work_h, cost)
VALUES (1, 4, 'F1', 'CM', 'corrective', 'failure', 'closed', '2026-01-04 06:00:00', '2026-01-04 08:00:00', '2026-01-04 16:00:00', 8.0, 1200.0);

-- 2. BŁĘDNE DANE (każde ma dać błąd, to jest cel testu)
-- a) zły level                   -> CHECK
INSERT INTO assets (asset_id, asset_code, name, level, parent_id)
VALUES (7, 'X1', 'Test zly level', 'building', 1);

-- b) nieistniejący parent_id     -> FOREIGN KEY
INSERT INTO assets (asset_id, asset_code, name, level, parent_id)
VALUES (10, 'Valve', 'Control Valve', 'component', 999);
      

-- c) zdublowany asset_code       -> UNIQUE
INSERT INTO assets (asset_id, asset_code, name, level, parent_id)
VALUES (13, 'HRP', 'Helium Refrigeration Plant', 'system', NULL);
       
-- d) odczyt dla asset_id = 999   -> FOREIGN KEY
INSERT INTO sensor_readings (reading_id, ts, asset_id, indicator_id, value)
VALUES (4, '2026-01-01 08:00:00', 999, 'H1', 1.8);

-- e) work order z wo_type = 'XX' -> CHECK
INSERT INTO work_orders (wo_id, asset_id, failure_code_id, wo_type, maintenance_activity, origin, status, created_at, planned_at, closed_at, work_h, cost)
VALUES (2, 4, 'F1', 'XX', 'corrective', 'failure', 'closed', '2026-01-04 06:00:00', '2026-01-04 08:00:00', '2026-01-04 16:00:00', 8.0, 1200.0);

-- f) work order bez created_at   -> NOT NULL
INSERT INTO work_orders (wo_id, asset_id, failure_code_id, wo_type, maintenance_activity, origin, status, created_at, planned_at, closed_at, work_h, cost)
VALUES (3, 4, 'F1', 'CM', 'corrective', 'failure', 'closed', NULL, '2026-01-04 08:00:00', '2026-01-04 16:00:00', 8.0, 1200.0);


/*
-- 3. ZAPYTANIA 
.headers on     -- włącza nazwy kolumn nad wynikiem
.mode column    -- ustawia tryb wyświetlania wyników w kolumnach

SELECT * FROM assets; --Pokaż wszystko (*) z tabeli assets. Zwraca wszystkie kolumny i wszystkie wiersze.
SELECT * FROM failure_codes; --Pokaż wszystko (*) z tabeli failure_codes. Zwraca wszystkie kolumny i wszystkie wiersze.
SELECT * FROM sensor_readings; --Pokaż wszystko (*) z tabeli sensor_readings. Zwraca wszystkie kolumny i wszystkie wiersze.
SELECT * FROM health_indicators; --Pokaż wszystko (*) z tabeli health_indicators. Zwraca wszystkie kolumny i wszystkie wiersze.
SELECT * FROM work_orders; --Pokaż wszystko (*) z tabeli work_orders. Zwraca wszystkie kolumny i wszystkie wiersze.

-- JOIN: odczyty z nazwą kompresora i nazwą wskaźnika - czyli zlozenie zapytanie łączące trzy tabele: sensor_readings, assets i health_indicators. Zwraca kolumny asset_code, name, ts i value.
SELECT a.asset_code, h.name, r.ts, r.value  -- a alias assets, h alias health_indicators, r alias sensor_readings; wybiera kolumny asset_code z tabeli assets, name z tabeli health_indicators, ts i value z tabeli sensor_readings
FROM sensor_readings r -- r alias dla tabeli sensor_readings; zaczynamy od tej tabeli, bo chcemy odczyty
JOIN assets a ON r.asset_id = a.asset_id -- łączymy z tabelą assets, gdzie asset_id w sensor_readings odpowiada asset_id w assets
JOIN health_indicators h ON r.indicator_id = h.indicator_id; -- łączymy z tabelą health_indicators, gdzie indicator_id w sensor_readings odpowiada indicator_id w health_indicators

-- agregat: średnia wartość na wskaźnik
SELECT indicator_id, COUNT(*), AVG(value) FROM sensor_readings GROUP BY indicator_id; -- grupuje wyniki po kolumnie indicator_id, liczy ile odczytów jest dla każdego wskaźnika (COUNT(*)) i oblicza średnią wartość (AVG(value)) dla każdego wskaźnika.

*/