-- sql/queries.sql
-- Analytical queries used by the Solar Fleet Monitor dashboard.
-- Each query maps to a commercial solar operations question.

-- ───────────────────────────────────────────────────────────────
-- 1. FLEET HEALTH SNAPSHOT
-- "How is the fleet doing today?" — daily ops standup question.
-- ───────────────────────────────────────────────────────────────
SELECT plant_id,
       SUBSTR(ts, 1, 10)                             AS date,
       COUNT(DISTINCT inverter_id)                   AS inverters,
       SUM(is_daylight)                              AS daylight_readings,
       SUM(is_flagged)                               AS flagged_readings,
       ROUND(100.0 * SUM(is_flagged) /
             NULLIF(SUM(is_daylight), 0), 2)          AS flag_pct
FROM flags
GROUP BY plant_id, date
ORDER BY plant_id, date;


-- ───────────────────────────────────────────────────────────────
-- 2. RANKED UNDERPERFORMERS
-- Work-order prioritization — which inverters need a technician first?
-- ───────────────────────────────────────────────────────────────
SELECT plant_id,
       inverter_id,
       SUM(is_daylight)                              AS daylight_readings,
       SUM(is_flagged)                               AS flagged_readings,
       ROUND(100.0 * SUM(is_flagged) /
             NULLIF(SUM(is_daylight), 0), 2)          AS flag_pct,
       ROUND(AVG(CASE WHEN is_daylight = 1
                      THEN ratio END), 3)             AS avg_ratio
FROM flags
GROUP BY plant_id, inverter_id
HAVING SUM(is_daylight) > 0
ORDER BY flag_pct DESC;


-- ───────────────────────────────────────────────────────────────
-- 3. INVERTER DRILL-DOWN
-- Root-cause investigation — full actual vs expected time series.
-- ───────────────────────────────────────────────────────────────
SELECT ts,
       dc_power,
       peer_median,
       ratio,
       is_flagged
FROM flags
WHERE plant_id = :plant_id
  AND inverter_id = :inverter_id
  AND is_daylight = 1
ORDER BY ts;


-- ───────────────────────────────────────────────────────────────
-- 4. SUSTAINED-ISSUE DETECTION
-- Distinguish "one bad day" from "chronic fault" using a CTE with
-- a running sum of consecutive flags per inverter.
-- ───────────────────────────────────────────────────────────────
WITH daily AS (
    SELECT plant_id,
           inverter_id,
           SUBSTR(ts, 1, 10)                         AS date,
           ROUND(100.0 * SUM(is_flagged) /
                 NULLIF(SUM(is_daylight), 0), 2)      AS day_flag_pct
    FROM flags
    GROUP BY plant_id, inverter_id, date
    HAVING SUM(is_daylight) > 0
),
bad_days AS (
    SELECT plant_id,
           inverter_id,
           date,
           day_flag_pct,
           CASE WHEN day_flag_pct > 20 THEN 1 ELSE 0 END AS is_bad_day
    FROM daily
)
SELECT plant_id,
       inverter_id,
       COUNT(*)                                      AS days_observed,
       SUM(is_bad_day)                               AS bad_days,
       ROUND(100.0 * SUM(is_bad_day) / COUNT(*), 2)  AS bad_day_pct,
       ROUND(AVG(day_flag_pct), 2)                   AS avg_day_flag_pct
FROM bad_days
GROUP BY plant_id, inverter_id
HAVING SUM(is_bad_day) >= 3      -- chronic = bad on at least 3 days
ORDER BY bad_day_pct DESC;


-- ───────────────────────────────────────────────────────────────
-- 5. CROSS-PLANT COMPARISON
-- Portfolio-level benchmarking — is one plant systematically worse?
-- ───────────────────────────────────────────────────────────────
SELECT f.plant_id,
       COUNT(DISTINCT f.inverter_id)                 AS inverters,
       ROUND(AVG(CASE WHEN f.is_daylight = 1
                      THEN f.dc_power END), 1)        AS avg_daylight_kw,
       ROUND(AVG(CASE WHEN f.is_daylight = 1
                      THEN f.ratio END), 3)           AS avg_peer_ratio,
       ROUND(100.0 * SUM(f.is_flagged) /
             NULLIF(SUM(f.is_daylight), 0), 2)        AS flag_pct,
       ROUND(AVG(w.irradiation), 3)                  AS avg_irradiation,
       ROUND(AVG(w.module_temp), 1)                  AS avg_module_temp
FROM flags f
LEFT JOIN weather w
       ON w.plant_id = f.plant_id
      AND w.ts       = f.ts
GROUP BY f.plant_id
ORDER BY flag_pct DESC;
