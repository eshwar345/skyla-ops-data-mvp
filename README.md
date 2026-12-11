# Skyla Ops Data Platform

A working **ELT pipeline + manager dashboard + pickup-pace alert** for a multi-brand
hotel and café operator — built to mirror the day-to-day data cycle described in the
Skyla Collective Data Analyst job description.

It shows one thing clearly: messy PMS, POS and spreadsheet feeds can be turned into
numbers a hotel manager trusts in the morning, and into an early warning before the
month-end report says the same thing too late.

```
$ make run          # builds the warehouse and opens the dashboard
```

---

## 1. The problem

Skyla runs five hotels across three brands (Skyla Studios & Suites, Hyber Hotels,
Aptly serviced apartments) plus café outlets. The data comes from:

| Source | What it holds | How it arrives |
|---|---|---|
| PMS export | reservations, ADR, channels | CSV / API dump |
| POS export | covers and net sales per outlet | daily export |
| F&B cost sheet | weekly cost per property | **Google Sheets, typed by hand** |

Real exports are dirty: the same night is loaded twice, dates come as both
`2026-03-04` and `04/03/2026`, ADR arrives as `₹3,450`, cancellations sit in the same
file as real bookings, one property misses a whole day, and someone types 70 rooms
into a 48-key property.

If the numbers are wrong, no alert, forecast or dashboard built on top of them can be
right. So the pipeline's first job is **trust**, and its second job is **timing**.

## 2. Architecture

```mermaid
flowchart LR
    subgraph Sources
        A[PMS export<br/>reservation nights]
        B[POS export<br/>covers and sales]
        C[Google Sheets<br/>weekly F&amp;B cost]
    end

    A -->|raw, untyped| R[(DuckDB<br/>raw layer)]
    B -->|raw, untyped| R
    C -->|raw, untyped| R

    R -->|parse · normalise · de-duplicate| S[staging<br/>stg_reservations<br/>stg_fnb_sales]
    S --> M[marts<br/>mart_daily_property<br/>mart_channel_mix<br/>mart_fnb_weekly]
    S --> Q[quality rules<br/>9 checks → dq_results]
    S --> P[pace alert<br/>mart_pace_alerts]
    M --> D[Streamlit dashboard<br/>5 tabs]
    Q --> D
    P --> D
    M -.->|one definition per number| MD[(metric_dictionary)]
    MD -.-> D
```

**Why DuckDB.** The warehouse is DuckDB, a single file, so the whole project runs with
one command and no cloud account. The SQL is written in the same
raw → staging → marts pattern as BigQuery; `try_strptime` becomes
`PARSE_DATE`, `QUALIFY` replaces the de-duplication CTE, and the model moves over
without redesign. Switching to BigQuery is a connection change, not a rewrite.

## 3. Run it

```bash
pip install -r requirements.txt
make run
```

`make run` does three things and then opens the dashboard at `http://localhost:8501`:

1. `python -m src.generate_raw` — builds realistic, deliberately messy raw feeds
2. `python -m src.elt` — runs `sql/transform.sql` and `sql/quality_checks.sql`
3. `python -m src.alerts` — builds the pickup pace alert table

Python 3.10+ only. No API keys, no cloud, no database server.

## 4. What the dashboard answers

| Tab | The manager's question |
|---|---|
| **Morning brief** | Is the data trustworthy, and what needs action today? |
| **Revenue** | Are we selling rooms at the right price, through the right channels? |
| **F&B** | Are covers and food cost under control? |
| **Data health** | What broke in the feeds, and was it fixed before it reached me? |
| **Pace alerts** | Where will we fall short in the next two weeks? *(bonus feature)* |

Screenshots (add your own after first run):

| View | File |
|---|---|
| Morning brief | `docs/screenshots/morning-brief.png` |
| Revenue | `docs/screenshots/revenue.png` |
| Data health | `docs/screenshots/data-health.png` |
| Pace alerts | `docs/screenshots/pace-alerts.png` |

## 5. One definition per number

`metric_dictionary` is a real table in the warehouse, not a page in a wiki that goes
stale. The dashboard renders it, so the definition on screen is the one in the model.

| Metric | Definition | Owner |
|---|---|---|
| Occupancy | `rooms_sold / keys_available` | Revenue Manager |
| ADR | `room_revenue / rooms_sold` | Revenue Manager |
| RevPAR | `room_revenue / keys_available` (= occupancy × ADR) | Revenue Manager |
| Covers | `SUM(covers)` from POS | F&B Manager |
| F&B cost ratio | `fnb_cost / fnb_sales` | F&B Manager |
| Pickup pace | `current_otb / last_year_otb - 1` | Revenue Manager |
| Revenue at risk | `MAX(0, last_year_otb - current_otb) × recent_adr` | Commercial lead |

## 6. Data quality is not a slide, it is a table

Nine rules run on every load and write to `dq_results`:

| Rule | Catches | Result in this demo |
|---|---|---|
| DQ-01 | missing property-days | FAIL — Hyber Gachibowli, 14 Sep 2026 |
| DQ-02 | duplicate reservation nights | WARN — 409, removed in staging |
| DQ-03 | unparseable dates | PASS |
| DQ-04 | rooms sold above room count | FAIL — 70 rooms vs 48 keys, excluded from marts |
| DQ-05 | zero or unreadable ADR | WARN — 142 rows, excluded from revenue |
| DQ-06 | cancelled bookings | WARN — 597, kept for audit, not counted |
| DQ-07 | POS refund lines | WARN — 6, flagged so nobody calls them a sales drop |
| DQ-08 | weeks with no manual cost entry | WARN — 2 weeks |
| DQ-09 | POS feed freshness | PASS |

A **FAIL** means bad data could reach a manager. A **WARN** means the pipeline caught
it and fixed it in staging, but the source still needs fixing — which is exactly the
"fix the root cause, not the symptom" part of the job.

## 7. Why I built the bonus feature: Pickup Pace Alert

The job description says the next step for Skyla's data team is to move "from
reporting what happened to flagging what's about to happen". Almost every hospitality
dashboard stops at yesterday. The expensive number is not yesterday's occupancy — it
is the rooms **not yet sold** for the next two weeks.

So `src/alerts.py` answers one question per property:

> On this date last year, how many rooms did we already hold for the next 14 nights,
> and how many do we hold now?

- **Pace** = current on-the-books ÷ last year at the same lead time
- **Revenue at risk** = room-night shortfall × the property's recent ADR
- **Thresholds** = below −20 % `ACT NOW`, below −10 % `WATCH`

In the demo data, **Aptly Serviced Apartments, HITEC City is 45 % behind** and about
**₹1.7 lakh of room revenue is at risk** for a 14-night window — a figure a manager
can act on today by adjusting OTA rates or calling corporate accounts, instead of
reading it in a month-end pack.

It also reports booking velocity (`pace_vs_30d_ago`), so a property that is behind
but recovering is visible, and a property that is ahead but slowing gets noticed.

Two design choices worth defending:

1. **It reads the same `stg_reservations` table as the revenue dashboard.** An alert
   that disagrees with the report is worse than no alert.
2. **It benchmarks against the same lead time, not the same final number.** Comparing
   today's books with last year's *final* occupancy would always look catastrophic.
   Lead-time matching is the comparison a revenue manager actually trusts.

## 8. Repository layout

```
.
├── app.py                  # Streamlit dashboard, 5 tabs
├── Makefile                # install / pipeline / run / verify
├── requirements.txt
├── sql/
│   ├── transform.sql       # staging, marts, metric dictionary
│   └── quality_checks.sql  # 9 data quality rules → dq_results
└── src/
    ├── generate_raw.py     # synthetic PMS + POS + Sheets feeds, with realistic mess
    ├── elt.py              # runs the SQL layers, writes run_log
    └── alerts.py           # bonus: pickup pace alert → mart_pace_alerts
```

## 9. Trade-offs and honest limits

- **Synthetic data.** Real Skyla numbers are not public. Property names, brand mix and
  ADR bands follow their public site; the reservation values are generated with a
  seeded random generator so the demo is reproducible.
- **DuckDB instead of BigQuery.** Chosen for a one-command demo with no cloud billing.
  The layering, the metric definitions and the SQL patterns are the transferable part.
- **No orchestrator.** `make run` is the scheduler. In production this is a Cloud
  Composer / Airflow DAG with the same three steps and the same `run_log` table.
- **Alerts are computed, not pushed.** A production next step is to send the
  `ACT NOW` rows to a property WhatsApp group or email every morning at 7 am.
- **No forecasting model.** Pace is a benchmark, not a forecast. A pickup-curve model
  per property and segment is the natural next iteration.
