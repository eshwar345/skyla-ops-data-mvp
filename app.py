"""Skyla Ops Data Platform - manager dashboard.

Five tabs, each answering one question a manager actually asks in the morning:
  1. Morning brief   - is the data trustworthy and what needs action today?
  2. Revenue         - are we selling rooms at the right price?
  3. F&B             - are covers and food cost under control?
  4. Data health     - what is broken in the feeds, and is it fixed?
  5. Pace alerts     - where will we fall short in the next two weeks? (bonus)

Run: streamlit run app.py
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import streamlit as st

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "skyla.duckdb"

st.set_page_config(page_title="Skyla Ops Data Platform", page_icon="🏨", layout="wide")


@st.cache_data(ttl=120)
def query(sql: str) -> pd.DataFrame:
    """Read-only query against the warehouse. Cached for two minutes."""
    con = duckdb.connect(str(DB_PATH), read_only=True)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def inr(value: float) -> str:
    return f"₹{value:,.0f}"


if not DB_PATH.exists():
    st.error("No warehouse yet. Run `python -m src.generate_raw`, `python -m src.elt`, then `python -m src.alerts`.")
    st.stop()

meta = query("SELECT as_of_date, loaded_at FROM seed_load_meta").iloc[0]
kpi = query(
    """
    SELECT
        AVG(occupancy)                              AS occupancy,
        SUM(room_revenue) / NULLIF(SUM(rooms_sold), 0) AS adr,
        SUM(room_revenue) / NULLIF(SUM(keys_available), 0) AS revpar,
        SUM(rooms_sold)                             AS rooms_sold
    FROM mart_daily_property
    WHERE stage = 'Actual'
      AND business_date >  (SELECT as_of_date FROM seed_load_meta) - INTERVAL 7 DAY
      AND business_date <= (SELECT as_of_date FROM seed_load_meta)
    """
).iloc[0]
dq = query("SELECT * FROM dq_results ORDER BY check_id")
alerts = query("SELECT * FROM mart_pace_alerts ORDER BY pace_vs_last_year NULLS LAST")
checks_passed = int((dq["status"] == "PASS").sum())
checks_failed = int((dq["status"] == "FAIL").sum())
checks_warned = int((dq["status"] == "WARN").sum())
open_alerts = int(alerts["alert_status"].isin(["ACT NOW", "WATCH"]).sum())

st.title("Skyla Ops Data Platform")
st.caption(
    f"Data as of **{meta['as_of_date']}** · last load {meta['loaded_at']} · "
    "synthetic demo data built from Skyla's property and brand structure"
)

c1, c2, c3, c4, c5 = st.columns(5)
c1.metric("Occupancy (7 days)", f"{kpi['occupancy']:.1%}")
c2.metric("ADR", inr(kpi["adr"]))
c3.metric("RevPAR", inr(kpi["revpar"]))
c4.metric("Issues needing a human", int(checks_failed), help=f"{checks_passed} checks pass clean, {checks_warned} problems are caught and fixed in staging")
c5.metric("Pace alerts open", int(open_alerts))

tab_brief, tab_revenue, tab_fnb, tab_health, tab_pace = st.tabs(
    ["Morning brief", "Revenue", "F&B", "Data health", "Pace alerts"]
)

# ---------------------------------------------------------------- 1. brief
with tab_brief:
    left, right = st.columns([3, 2])

    with left:
        st.subheader("What changed this week")
        weekly = query(
            """
            SELECT date_trunc('week', business_date)::DATE AS week_start,
                   AVG(occupancy)                                  AS occupancy,
                   SUM(room_revenue) / NULLIF(SUM(keys_available), 0) AS revpar
            FROM mart_daily_property
            WHERE stage = 'Actual'
              AND business_date > (SELECT as_of_date FROM seed_load_meta) - INTERVAL 120 DAY
            GROUP BY 1 ORDER BY 1
            """
        )
        fig = px.line(
            weekly.melt(id_vars="week_start", var_name="metric", value_name="value"),
            x="week_start", y="value", color="metric", markers=True,
            labels={"week_start": "Week starting", "value": "", "metric": "Metric"},
            title="Portfolio occupancy and RevPAR by week",
        )
        fig.update_layout(height=340, legend_title_text="", margin=dict(t=50, b=10))
        st.plotly_chart(fig, width="stretch")

    with right:
        st.subheader("Needs attention")
        for row in alerts.itertuples():
            if row.alert_status in ("ACT NOW", "WATCH"):
                st.warning(
                    f"**{row.property_name}** is {row.pace_vs_last_year:.0%} behind last year's "
                    f"pickup for the next 14 nights. Revenue at risk: {inr(row.revenue_at_risk)}."
                )
        broken = dq[dq["status"] == "FAIL"]
        for row in broken.itertuples():
            st.error(f"**{row.check_id}** {row.check_name} — {int(row.issues_found)} issue(s). {row.detail}")
        if checks_warned:
            st.caption(f"{checks_warned} further problems were caught and fixed in staging "
                       f"(duplicates, cancellations, unreadable values). See Data health.")

        st.subheader("Last 30 days by property")
        snapshot = query(
            """
            SELECT property_name,
                   ROUND(AVG(occupancy) * 100, 1) AS "Occupancy %",
                   ROUND(SUM(room_revenue) / NULLIF(SUM(rooms_sold), 0), 0) AS "ADR",
                   ROUND(SUM(room_revenue) / NULLIF(SUM(keys_available), 0), 0) AS "RevPAR"
            FROM mart_daily_property
            WHERE stage = 'Actual'
              AND business_date > (SELECT as_of_date FROM seed_load_meta) - INTERVAL 30 DAY
            GROUP BY 1 ORDER BY "RevPAR" DESC
            """
        )
        st.dataframe(snapshot, hide_index=True, width="stretch")

# ---------------------------------------------------------------- 2. revenue
with tab_revenue:
    st.subheader("ADR by property (weekly)")
    adr_trend = query(
        """
        SELECT date_trunc('week', business_date)::DATE AS week_start,
               property_name,
               SUM(room_revenue) / NULLIF(SUM(rooms_sold), 0) AS adr
        FROM mart_daily_property
        WHERE stage = 'Actual'
          AND business_date > (SELECT as_of_date FROM seed_load_meta) - INTERVAL 120 DAY
        GROUP BY 1, 2 ORDER BY 1
        """
    )
    fig = px.line(adr_trend, x="week_start", y="adr", color="property_name",
                  labels={"week_start": "Week starting", "adr": "ADR (₹)", "property_name": ""})
    fig.update_layout(height=330, legend_title_text="", margin=dict(t=20, b=10))
    st.plotly_chart(fig, width="stretch")

    left, right = st.columns(2)
    with left:
        st.subheader("Channel mix (last 90 days)")
        mix = query(
            """
            SELECT channel_group, SUM(room_nights) AS room_nights
            FROM mart_channel_mix
            WHERE month_start >= (SELECT date_trunc('month', as_of_date) FROM seed_load_meta)
                                   - INTERVAL 3 MONTH
            GROUP BY 1 ORDER BY 2 DESC
            """
        )
        fig = px.pie(mix, names="channel_group", values="room_nights", hole=0.45,
                     title=None)
        fig.update_layout(height=320, margin=dict(t=10, b=10))
        st.plotly_chart(fig, width="stretch")
        ota_share = mix.loc[mix.channel_group == "OTA", "room_nights"].sum() / mix.room_nights.sum()
        st.caption(f"OTA share of room nights: **{ota_share:.0%}** — every point moved to Direct saves commission.")

    with right:
        st.subheader("Next 30 days on the books")
        otb = query(
            """
            SELECT property_name,
                   ROUND(AVG(occupancy) * 100, 1) AS "Occupancy %",
                   SUM(rooms_sold) AS "Rooms sold",
                   SUM(keys_available) AS "Room nights available"
            FROM mart_daily_property
            WHERE stage = 'On the books'
              AND business_date <= (SELECT as_of_date FROM seed_load_meta) + INTERVAL 30 DAY
            GROUP BY 1 ORDER BY "Occupancy %" DESC
            """
        )
        st.dataframe(otb, hide_index=True, width="stretch")

    st.subheader("Metric dictionary — one definition per number")
    st.dataframe(query("SELECT metric, definition, formula, owner FROM metric_dictionary"),
                 hide_index=True, width="stretch")

# ---------------------------------------------------------------- 3. F&B
with tab_fnb:
    st.subheader("Weekly F&B sales and cost ratio")
    fnb = query(
        """
        SELECT w.week_start,
               SUM(w.fnb_sales) AS fnb_sales,
               SUM(w.fnb_cost)  AS fnb_cost
        FROM mart_fnb_weekly w
        GROUP BY 1 ORDER BY 1
        """
    )
    fnb["cost_ratio"] = (fnb["fnb_cost"] / fnb["fnb_sales"]).round(3)
    left, right = st.columns(2)
    with left:
        fig = px.bar(fnb, x="week_start", y="fnb_sales",
                     labels={"week_start": "Week starting", "fnb_sales": "F&B net sales (₹)"})
        fig.update_layout(height=320, margin=dict(t=20, b=10))
        st.plotly_chart(fig, width="stretch")
    with right:
        fig = px.line(fnb, x="week_start", y="cost_ratio", markers=True,
                      labels={"week_start": "Week starting", "cost_ratio": "Cost ratio"})
        fig.update_layout(height=320, margin=dict(t=20, b=10), yaxis_tickformat=".0%")
        st.plotly_chart(fig, width="stretch")

    st.subheader("Covers by outlet (last 30 days)")
    covers = query(
        """
        SELECT outlet, SUM(covers) AS covers, ROUND(SUM(net_sales), 0) AS net_sales
        FROM stg_fnb_sales
        WHERE business_date > (SELECT as_of_date FROM seed_load_meta) - INTERVAL 30 DAY
        GROUP BY 1 ORDER BY covers DESC
        """
    )
    st.dataframe(covers, hide_index=True, width="stretch")
    st.caption("Covers come from the POS feed. The weekly cost sheet is still manual, "
               "so two weeks have no cost entry — flagged in Data health.")

# ---------------------------------------------------------------- 4. health
with tab_health:
    st.subheader("Quality rules, run on every load")
    st.dataframe(
        dq[["check_id", "check_name", "dataset", "status", "severity", "issues_found", "detail"]],
        hide_index=True, width="stretch",
    )
    st.caption(f"Every check runs on each load. FAIL means bad data would reach a manager; "
               f"WARN means the pipeline caught and fixed it in staging. "
               f"Now: {checks_passed} pass, {checks_warned} auto-fixed, {checks_failed} open.")

    st.subheader("How the raw feed actually looks")
    st.dataframe(
        query(
            """
            SELECT reservation_id, property_name, stay_date, booking_date,
                   channel, rooms, adr, status
            FROM raw_pms_reservations
            WHERE stay_date LIKE '%/%' OR adr LIKE '%₹%' OR adr LIKE '%,%'
            LIMIT 8
            """
        ),
        hide_index=True, width="stretch",
    )
    st.markdown(
        "Same rows after staging: dates parsed to `DATE`, currency text removed, "
        "duplicate loads dropped, cancellations excluded, over-capacity entries stopped "
        "before the marts. The clean numbers live in `mart_daily_property`."
    )
    st.dataframe(
        query(
            """
            SELECT reservation_id, property_name, stay_dt, booking_dt,
                   channel_name, rooms, adr_inr
            FROM stg_reservations
            ORDER BY stay_dt DESC LIMIT 8
            """
        ),
        hide_index=True, width="stretch",
    )

    st.subheader("Pipeline run log")
    st.dataframe(query("SELECT step, duration_seconds, status, logged_at FROM run_log ORDER BY logged_at"),
                 hide_index=True, width="stretch")

# ---------------------------------------------------------------- 5. pace
with tab_pace:
    st.subheader("Pickup pace — are we behind for the next 14 nights?")
    st.caption(
        "Compares rooms already on the books for the next 14 nights with the same window as it "
        "stood on this date last year. A manager gets two weeks to act, not a month-end surprise."
    )
    view = alerts.copy()
    view["pace_vs_last_year"] = view["pace_vs_last_year"].map(
        lambda v: "n/a" if pd.isna(v) else f"{v:+.0%}")
    view["pace_vs_30d_ago"] = view["pace_vs_30d_ago"].map(
        lambda v: "n/a" if pd.isna(v) else f"{v:+.0%}")
    view = view.rename(columns={
        "property_name": "Property", "brand": "Brand",
        "rooms_on_books": "Rooms on books",
        "rooms_last_year_same_lead": "Same lead time last year",
        "pace_vs_last_year": "Pace vs last year",
        "pace_vs_30d_ago": "Pace vs 30 days ago",
        "recent_adr": "Recent ADR (₹)",
        "revenue_at_risk": "Revenue at risk (₹)",
        "alert_status": "Status",
    })
    st.dataframe(view, hide_index=True, width="stretch")

    total_risk = float(alerts["revenue_at_risk"].sum())
    st.metric("Revenue at risk across the portfolio", inr(total_risk))
    st.markdown(
        "**How it is built.** One SQL table (`mart_pace_alerts`) reads the same staged reservations "
        "as the revenue dashboard, so the alert can never disagree with the report. "
        "Shortfall = last year's on-the-books minus today's, valued at each property's recent ADR. "
        "Thresholds: below -20% ACT NOW, below -10% WATCH."
    )
    st.markdown("**What a manager does next:** open the OTA rate grid, call the two largest corporate "
                "accounts, and check whether housekeeping or F&B needs staffing down for a soft week.")
