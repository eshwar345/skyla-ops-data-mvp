"""BONUS FEATURE - Pickup Pace Alert.

Skyla's next step (from the job description) is to move from reporting what
happened to flagging what is about to happen. This module does exactly that for
the most expensive number in a hotel: the rooms not yet sold for the next two
weeks.

The idea, in plain terms
------------------------
Last year, on this same date, how many rooms did we already have on the books
for the next 14 nights? Compare it with today. If we are behind, a manager has
two weeks to fix it (rates, sales calls, OTA push) instead of reading about it
in a month-end report.

Output table: mart_pace_alerts
  rooms_on_books              rooms already sold for the next 14 nights
  rooms_last_year_same_lead   the same window, as it stood on this date last year
  pace_vs_last_year           (now / last year) - 1
  pace_vs_30d_ago             booking velocity over the last 30 days
  revenue_at_risk             room-night shortfall x recent ADR, in rupees
  alert_status                ACT NOW / WATCH / ON TRACK / AHEAD

Run: python -m src.alerts
"""

from __future__ import annotations

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "skyla.duckdb"

PACE_SQL = """
CREATE OR REPLACE TABLE mart_pace_alerts AS
WITH params AS (
    SELECT
        as_of_date,
        (as_of_date + INTERVAL 1 DAY)::DATE                   AS window_start,
        (as_of_date + INTERVAL 14 DAY)::DATE                  AS window_end,
        (as_of_date - INTERVAL 30 DAY)::DATE                  AS viewed_30d_ago,
        (as_of_date - INTERVAL 1 YEAR)::DATE                  AS last_year_as_of,
        (as_of_date + INTERVAL 1 DAY - INTERVAL 1 YEAR)::DATE AS last_year_start,
        (as_of_date + INTERVAL 14 DAY - INTERVAL 1 YEAR)::DATE AS last_year_end
    FROM seed_load_meta
),
current_otb AS (
    SELECT r.property_name, SUM(r.rooms) AS rooms
    FROM stg_reservations r, params p
    WHERE r.stay_dt BETWEEN p.window_start AND p.window_end
      AND r.booking_dt <= p.as_of_date
    GROUP BY 1
),
prior_otb AS (
    SELECT r.property_name, SUM(r.rooms) AS rooms
    FROM stg_reservations r, params p
    WHERE r.stay_dt BETWEEN p.window_start AND p.window_end
      AND r.booking_dt <= p.viewed_30d_ago
    GROUP BY 1
),
last_year_otb AS (
    SELECT r.property_name, SUM(r.rooms) AS rooms
    FROM stg_reservations r, params p
    WHERE r.stay_dt BETWEEN p.last_year_start AND p.last_year_end
      AND r.booking_dt <= p.last_year_as_of
    GROUP BY 1
),
recent_adr AS (
    SELECT m.property_name, SUM(m.room_revenue) / NULLIF(SUM(m.rooms_sold), 0) AS adr
    FROM mart_daily_property m, params p
    WHERE m.stage = 'Actual'
      AND m.business_date BETWEEN (p.as_of_date - INTERVAL 40 DAY)::DATE AND p.as_of_date
    GROUP BY 1
),
joined AS (
    SELECT
        p.property_name,
        d.brand,
        COALESCE(c.rooms, 0)                      AS rooms_on_books,
        COALESCE(l.rooms, 0)                      AS rooms_last_year_same_lead,
        COALESCE(pr.rooms, 0)                     AS rooms_30d_ago,
        COALESCE(a.adr, 0)                        AS recent_adr,
        CASE WHEN COALESCE(l.rooms, 0) = 0 THEN NULL
             ELSE (COALESCE(c.rooms, 0) - l.rooms) / l.rooms END AS pace_vs_last_year,
        CASE WHEN COALESCE(pr.rooms, 0) = 0 THEN NULL
             ELSE (COALESCE(c.rooms, 0) - pr.rooms) / pr.rooms END AS pace_vs_30d_ago
    FROM dim_property d
    JOIN (SELECT property_name FROM dim_property) p USING (property_name)
    LEFT JOIN current_otb   c  USING (property_name)
    LEFT JOIN prior_otb     pr USING (property_name)
    LEFT JOIN last_year_otb l  USING (property_name)
    LEFT JOIN recent_adr    a  USING (property_name)
)
SELECT
    property_name,
    brand,
    rooms_on_books,
    rooms_last_year_same_lead,
    ROUND(pace_vs_last_year, 3) AS pace_vs_last_year,
    ROUND(pace_vs_30d_ago, 3)   AS pace_vs_30d_ago,
    ROUND(recent_adr, 0)        AS recent_adr,
    ROUND(GREATEST(0, rooms_last_year_same_lead - rooms_on_books) * recent_adr, 0)
        AS revenue_at_risk,
    CASE
        WHEN pace_vs_last_year IS NULL      THEN 'NO BENCHMARK'
        WHEN pace_vs_last_year < -0.20      THEN 'ACT NOW'
        WHEN pace_vs_last_year < -0.10      THEN 'WATCH'
        WHEN pace_vs_last_year < 0.05       THEN 'ON TRACK'
        ELSE 'AHEAD'
    END AS alert_status
FROM joined
ORDER BY pace_vs_last_year NULLS LAST;
"""


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("No database found. Run `python -m src.generate_raw` first.")

    con = duckdb.connect(str(DB_PATH))
    con.execute(PACE_SQL)
    rows = con.execute(
        "SELECT property_name, rooms_on_books, rooms_last_year_same_lead, "
        "pace_vs_last_year, revenue_at_risk, alert_status "
        "FROM mart_pace_alerts ORDER BY pace_vs_last_year NULLS LAST"
    ).fetchall()
    window = con.execute("SELECT as_of_date FROM seed_load_meta").fetchone()[0]
    con.close()

    print(f"Pickup pace for the next 14 nights (as of {window})\n")
    print(f"{'Property':<44}{'OTB':>5}{'LY':>5}{'Pace':>9}{'At risk (INR)':>15}  Status")
    print("-" * 90)
    for name, otb, ly, pace, risk, status in rows:
        pace_txt = "n/a" if pace is None else f"{pace:+.0%}"
        print(f"{name[:43]:<44}{otb:>5}{ly:>5}{pace_txt:>9}{risk:>15,.0f}  {status}")


if __name__ == "__main__":
    main()
