-- =============================================================================
-- Skyla Ops Data Platform - transformation layer
--   Layer 1 (staging) : parse, normalise, de-duplicate the raw feeds
--   Layer 2 (marts)   : one clean table per business question
-- Every statement is plain SQL so it moves to BigQuery almost unchanged.
-- =============================================================================

-- ---------- dimensions -------------------------------------------------------
CREATE OR REPLACE TABLE dim_property AS
SELECT property_name, brand, keys_available
FROM seed_properties;

-- ---------- staging: reservations -------------------------------------------
-- Raw dates arrive in two formats, ADR arrives with "₹" and commas, and the
-- same night can be loaded twice. We parse, then keep the latest load only.
CREATE OR REPLACE TABLE stg_reservations AS
WITH parsed AS (
    SELECT
        reservation_id,
        property_name,
        brand,
        room_type,
        rooms,
        ingested_at,
        COALESCE(
            try_strptime(stay_date, '%Y-%m-%d')::DATE,
            try_strptime(stay_date, '%d/%m/%Y')::DATE
        ) AS stay_dt,
        COALESCE(
            try_strptime(booking_date, '%Y-%m-%d')::DATE,
            try_strptime(booking_date, '%d-%m-%Y')::DATE
        ) AS booking_dt,
        LOWER(TRIM(channel)) AS channel_key,
        TRY_CAST(REPLACE(REPLACE(REPLACE(adr, '₹', ''), ',', ''), ' ', '') AS DECIMAL(10, 2)) AS adr_inr,
        LOWER(TRIM(status)) AS status_key
    FROM raw_pms_reservations
),
normalised AS (
    SELECT
        *,
        CASE
            WHEN channel_key LIKE '%booking%'                     THEN 'Booking.com'
            WHEN channel_key LIKE '%mmt%' OR channel_key LIKE '%make%my%' THEN 'MakeMyTrip'
            WHEN channel_key LIKE '%corporate%'                   THEN 'Corporate'
            WHEN channel_key LIKE '%walk%'                        THEN 'Walk-in'
            WHEN channel_key LIKE '%direct%' OR channel_key LIKE '%website%' THEN 'Direct'
            ELSE 'Other'
        END AS channel_name,
        CASE
            WHEN channel_key LIKE '%booking%' OR channel_key LIKE '%mmt%'
              OR channel_key LIKE '%make%my%' THEN 'OTA'
            WHEN channel_key LIKE '%corporate%' THEN 'Corporate'
            WHEN channel_key LIKE '%walk%'      THEN 'Walk-in'
            ELSE 'Direct'
        END AS channel_group,
        (status_key LIKE 'cancel%') AS is_cancelled
    FROM parsed
),
deduplicated AS (
    SELECT *, ROW_NUMBER() OVER (
        PARTITION BY reservation_id, stay_dt ORDER BY ingested_at DESC
    ) AS load_rank
    FROM normalised
)
SELECT
    reservation_id, property_name, brand, room_type, channel_name, channel_group,
    stay_dt, booking_dt, adr_inr, rooms, ingested_at
FROM deduplicated
WHERE load_rank = 1          -- duplicate load dropped
  AND NOT is_cancelled       -- cancelled bookings are not sold rooms
  AND stay_dt IS NOT NULL     -- unparseable dates go to the quality report
  AND rooms > 0
  AND adr_inr > 0;

-- ---------- staging: F&B point of sale --------------------------------------
CREATE OR REPLACE TABLE stg_fnb_sales AS
WITH parsed AS (
    SELECT
        pos_id,
        property_name,
        outlet,
        covers,
        ingested_at,
        COALESCE(
            try_strptime(business_date, '%Y-%m-%d')::DATE,
            try_strptime(business_date, '%d/%m/%Y')::DATE
        ) AS business_date,
        TRY_CAST(REPLACE(REPLACE(REPLACE(net_sales, '₹', ''), ',', ''), ' ', '') AS DECIMAL(12, 2)) AS net_sales
    FROM raw_pos_covers
),
deduplicated AS (
    SELECT *, ROW_NUMBER() OVER (PARTITION BY pos_id ORDER BY ingested_at DESC) AS load_rank
    FROM parsed
)
SELECT pos_id, property_name, outlet, business_date, covers, net_sales
FROM deduplicated
WHERE load_rank = 1
  AND business_date IS NOT NULL
  AND net_sales IS NOT NULL;

-- ---------- mart: daily property performance --------------------------------
-- Grain: one row per property per business date (actual and on-the-books).
CREATE OR REPLACE TABLE mart_daily_property AS
WITH sold AS (
    SELECT
        property_name,
        stay_dt AS business_date,
        SUM(rooms)                AS rooms_sold,
        SUM(rooms * adr_inr)      AS room_revenue
    FROM stg_reservations
    WHERE stay_dt <= DATE '2027-02-28'
    GROUP BY 1, 2
),
joined AS (
    SELECT
        s.property_name, p.brand, s.business_date, p.keys_available,
        s.rooms_sold, ROUND(s.room_revenue, 2) AS room_revenue
    FROM sold s
    JOIN dim_property p USING (property_name)
),
metrics AS (
    SELECT
        property_name, brand, business_date, keys_available, rooms_sold, room_revenue,
        rooms_sold::DOUBLE / keys_available      AS occupancy,
        room_revenue / NULLIF(rooms_sold, 0)     AS adr,
        room_revenue / keys_available            AS revpar
    FROM joined
    WHERE rooms_sold <= keys_available  -- bad manual entries never reach managers
)
SELECT
    m.*,
    CASE WHEN m.business_date <= (SELECT as_of_date FROM seed_load_meta)
         THEN 'Actual' ELSE 'On the books' END AS stage
FROM metrics m;

-- ---------- mart: channel mix ----------------------------------------------
CREATE OR REPLACE TABLE mart_channel_mix AS
SELECT
    property_name,
    date_trunc('month', stay_dt)::DATE AS month_start,
    channel_group,
    channel_name,
    SUM(rooms)           AS room_nights,
    ROUND(SUM(rooms * adr_inr), 2) AS revenue
FROM stg_reservations
WHERE stay_dt <= (SELECT as_of_date FROM seed_load_meta)
GROUP BY ALL
HAVING SUM(rooms) > 0;

-- ---------- mart: weekly F&B sales vs cost ---------------------------------
CREATE OR REPLACE TABLE mart_fnb_weekly AS
WITH sales AS (
    SELECT
        property_name,
        date_trunc('week', business_date)::DATE AS week_start,
        SUM(covers)    AS covers,
        ROUND(SUM(net_sales), 2) AS fnb_sales
    FROM stg_fnb_sales
    GROUP BY 1, 2
),
cost AS (
    SELECT
        property_name,
        week_start,
        TRY_CAST(REPLACE(REPLACE(fnb_cost_inr, '₹', ''), ',', '') AS DECIMAL(12, 2)) AS fnb_cost
    FROM raw_fnb_cost_sheet
)
SELECT
    s.property_name,
    s.week_start,
    s.covers,
    s.fnb_sales,
    c.fnb_cost,
    CASE WHEN c.fnb_cost IS NULL OR s.fnb_sales <= 0 THEN NULL
         ELSE c.fnb_cost / s.fnb_sales END AS cost_ratio
FROM sales s
LEFT JOIN cost c USING (property_name, week_start)
ORDER BY s.week_start, s.property_name;

-- ---------- one definition per metric --------------------------------------
CREATE OR REPLACE TABLE metric_dictionary AS
SELECT * FROM (VALUES
    ('Occupancy', 'Sold room nights divided by available room nights, same property and date.',
     'rooms_sold / keys_available', 'Revenue Manager'),
    ('ADR', 'Average Daily Rate: room revenue divided by sold room nights.',
     'room_revenue / rooms_sold', 'Revenue Manager'),
    ('RevPAR', 'Revenue per available room. Equals occupancy x ADR.',
     'room_revenue / keys_available', 'Revenue Manager'),
    ('Room revenue', 'Sum of ADR x rooms for every reservation night, duplicates and cancellations removed.',
     'SUM(rooms * adr_inr)', 'Finance'),
    ('Channel mix', 'Share of room nights by booking channel, grouped into Direct, OTA, Corporate, Walk-in.',
     'room_nights / total_room_nights', 'Commercial lead'),
    ('Covers', 'Guests served in a dining or coffee outlet in one day.',
     'SUM(covers) from POS', 'F&B Manager'),
    ('F&B cost ratio', 'Weekly F&B cost divided by weekly F&B net sales.',
     'fnb_cost / fnb_sales', 'F&B Manager'),
    ('Pickup pace', 'Rooms on the books today for a future window vs the same lead time last year.',
     'current_otb / last_year_otb - 1', 'Revenue Manager'),
    ('Revenue at risk', 'Room-night shortfall against last year, valued at the recent ADR.',
     'MAX(0, last_year_otb - current_otb) * recent_adr', 'Commercial lead')
) AS t(metric, definition, formula, owner);
