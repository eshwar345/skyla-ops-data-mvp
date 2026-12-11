-- =============================================================================
-- Data quality checks. Each rule returns one row in dq_results:
--   PASS when nothing is wrong, FAIL for high severity, WARN otherwise.
-- A manager sees this table on the dashboard before using any number.
-- =============================================================================

CREATE OR REPLACE TABLE dq_results AS
WITH bounds AS (
    SELECT
        MIN(stay_dt) AS first_day,
        (SELECT as_of_date FROM seed_load_meta) AS last_day
    FROM stg_reservations
    WHERE stay_dt <= (SELECT as_of_date FROM seed_load_meta)
),
expected_days AS (
    SELECT p.property_name, g.d::DATE AS business_date
    FROM dim_property p,
         generate_series(
            (SELECT first_day FROM bounds),
            (SELECT last_day FROM bounds),
            INTERVAL 1 DAY
         ) AS g(d)
),
missing_days AS (
    SELECT e.property_name, e.business_date
    FROM expected_days e
    LEFT JOIN (
        SELECT DISTINCT property_name, stay_dt AS business_date FROM stg_reservations
    ) a ON e.property_name = a.property_name AND e.business_date = a.business_date
    WHERE a.property_name IS NULL
),
capacity_breach AS (
    SELECT s.property_name, s.stay_dt, s.rooms, p.keys_available
    FROM stg_reservations s
    JOIN dim_property p USING (property_name)
    WHERE s.rooms > p.keys_available
),
missing_cost_weeks AS (
    SELECT w.property_name, w.week_start
    FROM mart_fnb_weekly w
    WHERE w.cost_ratio IS NULL
),
checks AS (
    SELECT
        'DQ-01' AS check_id, 'Missing property-days in the reservation feed' AS check_name,
        'stg_reservations' AS dataset, 'High' AS severity,
        (SELECT COUNT(*) FROM missing_days) AS issues_found,
        (SELECT string_agg(property_name || ' on ' || business_date, '; ')
         FROM missing_days) AS detail
    UNION ALL
    SELECT
        'DQ-02', 'Duplicate reservation nights in the raw feed', 'raw_pms_reservations', 'Medium',
        (SELECT COALESCE(SUM(c - 1), 0) FROM (
            SELECT reservation_id,
                   COALESCE(try_strptime(stay_date, '%Y-%m-%d')::DATE,
                            try_strptime(stay_date, '%d/%m/%Y')::DATE) AS stay_dt,
                   COUNT(*) AS c
            FROM raw_pms_reservations GROUP BY 1, 2
        ) d),
        'Staging keeps the latest load per reservation and stay date'
    UNION ALL
    SELECT
        'DQ-03', 'Unparseable dates in the raw feed', 'raw_pms_reservations', 'Medium',
        (SELECT COUNT(*) FROM raw_pms_reservations
         WHERE COALESCE(try_strptime(stay_date, '%Y-%m-%d')::DATE,
                        try_strptime(stay_date, '%d/%m/%Y')::DATE) IS NULL),
        'Checked against both ISO and DD/MM/YYYY formats'
    UNION ALL
    SELECT
        'DQ-04', 'Rooms sold above the room count of the property', 'stg_reservations', 'High',
        (SELECT COUNT(*) FROM capacity_breach),
        (SELECT string_agg(property_name || ' on ' || stay_dt || ': ' || rooms || ' rooms vs '
                           || keys_available || ' keys', '; ') FROM capacity_breach)
    UNION ALL
    SELECT
        'DQ-05', 'Zero or unreadable ADR in the raw feed', 'raw_pms_reservations', 'Medium',
        (SELECT COUNT(*) FROM raw_pms_reservations
         WHERE TRY_CAST(REPLACE(REPLACE(REPLACE(adr, '₹', ''), ',', ''), ' ', '') AS DECIMAL(10, 2)) IS NULL
            OR TRY_CAST(REPLACE(REPLACE(REPLACE(adr, '₹', ''), ',', ''), ' ', '') AS DECIMAL(10, 2)) <= 0),
        'Rows are excluded from revenue'
    UNION ALL
    SELECT
        'DQ-06', 'Cancelled reservations removed before reporting', 'raw_pms_reservations', 'Low',
        (SELECT COUNT(*) FROM raw_pms_reservations WHERE LOWER(TRIM(status)) LIKE 'cancel%'),
        'Kept in the raw layer for audit, excluded from sold rooms'
    UNION ALL
    SELECT
        'DQ-07', 'POS refund lines with negative value', 'stg_fnb_sales', 'Low',
        (SELECT COUNT(*) FROM stg_fnb_sales WHERE net_sales < 0),
        'Legitimate refunds; flagged so nobody calls them a sales drop'
    UNION ALL
    SELECT
        'DQ-08', 'Weeks with no manual F&B cost entry', 'mart_fnb_weekly', 'Medium',
        (SELECT COUNT(*) FROM missing_cost_weeks),
        (SELECT string_agg(property_name || ' week of ' || week_start, '; ')
         FROM missing_cost_weeks)
    UNION ALL
    SELECT
        'DQ-09', 'POS feed freshness', 'raw_pos_covers', 'High',
        GREATEST(0, (SELECT as_of_date FROM seed_load_meta)
                    - (SELECT MAX(try_strptime(business_date, '%Y-%m-%d')::DATE)
                       FROM raw_pos_covers
                       WHERE try_strptime(business_date, '%Y-%m-%d') IS NOT NULL)
                    - 1),
        'Days older than the day before the extract'
)
SELECT
    check_id,
    check_name,
    dataset,
    CASE WHEN issues_found = 0 THEN 'PASS'
         WHEN severity = 'High'  THEN 'FAIL'
         ELSE 'WARN' END AS status,
    severity,
    issues_found,
    COALESCE(detail, '') AS detail,
    CURRENT_TIMESTAMP AS checked_at
FROM checks
ORDER BY check_id;
