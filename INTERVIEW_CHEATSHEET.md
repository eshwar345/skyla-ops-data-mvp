# Interview Cheatsheet — Skyla Collective, Data Analyst

Repo: https://github.com/eshwar345/skyla-ops-data-mvp

---

## 1. The 30-second pitch

> "I built a small data platform for a multi-brand hotel operator like Skyla. It takes
> three messy sources — the PMS export, the POS export and a hand-typed F&B cost sheet
> on Google Sheets — and turns them into one clean warehouse with staging and mart
> layers. Every metric has one definition in a table, not in a wiki. Nine quality rules
> run on each load, so a manager sees what broke before they see a wrong number. And
> because your team's next step is early warning, I added a pickup-pace alert: it
> compares the rooms on the books for the next 14 nights with the same lead time last
> year and puts a rupee value on the shortfall. In the demo it catches one property at
> 45 % behind, about ₹1.7 lakh at risk, two weeks before the month-end report would."

Say it in 30 seconds. Then stop talking and open the app.

## 2. The 4-minute demo script

| Minute | Action | What to say |
|---|---|---|
| 0:00 | `make run` in the terminal | "One command: generate feeds, run ELT, run alerts, open the dashboard." |
| 0:40 | Morning brief tab | "Headline: occupancy, ADR, RevPAR. Below it, only the things that need a human." |
| 1:20 | Data health tab | "Nine rules. Two FAILs are real: a missing day and a 70-room manual entry on a 48-key property. The WARNs are problems the pipeline already fixed — duplicates, cancellations, unreadable ADR." |
| 2:10 | Show raw vs staged table | "This is the same data before and after staging. Dates parsed, currency text stripped, duplicate loads dropped." |
| 2:50 | Pace alerts tab | "This is the part your job description asks for next. Speed and pace, not last month." |
| 3:30 | Metric dictionary | "One definition per number. If two dashboards disagree, that table is the referee." |

## 3. Architecture walkthrough (if asked "explain the code")

**Layers, in order:**

1. **Raw** — `raw_pms_reservations`, `raw_pos_covers`, `raw_fnb_cost_sheet`. Everything is
   `VARCHAR`, exactly as it lands. Never edited. This is the audit trail.
2. **Staging** — `stg_reservations`, `stg_fnb_sales`. Parse dates from two formats, strip
   `₹` and commas, map channel variants to one of five names, mark cancellations, drop
   duplicate loads with `ROW_NUMBER() OVER (PARTITION BY reservation_id, stay_dt
   ORDER BY ingested_at DESC)`.
3. **Marts** — `mart_daily_property` (one row per property per date: occupancy, ADR,
   RevPAR, stage = Actual or On the books), `mart_channel_mix`, `mart_fnb_weekly`.
4. **Quality** — `dq_results`, nine rules, each one row: PASS / WARN / FAIL, count,
   human-readable detail.
5. **Alert** — `mart_pace_alerts`, reads `stg_reservations` + `mart_daily_property`.
6. **Presentation** — `app.py`, five Streamlit tabs, read-only DuckDB connection.

**Why the alert reads staging, not the dashboard:** if the alert and the dashboard use
different tables, they will eventually disagree in a meeting. Same table, one truth.

## 4. Hospitality metric glossary (say these correctly)

| Metric | Meaning | Common mistake |
|---|---|---|
| Occupancy | rooms sold ÷ rooms available | using rooms sold before removing cancellations |
| ADR | room revenue ÷ rooms sold | including F&B revenue in room revenue |
| RevPAR | room revenue ÷ rooms available (= occupancy × ADR) | comparing RevPAR across properties of different size without context |
| Pickup | rooms added to the books for a future date over a period | comparing against last year's *final* occupancy instead of the same lead time |
| Channel mix | share of room nights by channel | counting bookings instead of room nights |
| Covers | guests served in F&B outlets | using POS covers as room-guest count only |
| F&B cost ratio | cost ÷ net sales | cost before wastage, or sales after discounts |

## 5. Five tough questions, with answers

**Q1. "Why DuckDB and not BigQuery? Your job description says BigQuery."**
> "Because the demo must run on the interviewer's laptop with one command and no cloud
> billing. The transferable part is the model, not the engine: raw → staging → marts in
> SQL, one metric dictionary, quality rules as tables. In BigQuery I change
> `try_strptime` to `PARSE_DATE`, use `QUALIFY` for the de-duplication, and point the
> dashboard at the scheduled query output. The DAG (extract → transform → quality →
> alert) is identical, and `run_log` already records each step for monitoring."

**Q2. "The data is synthetic. What does that prove?"**
> "It proves the pipeline handles the failures real feeds have, because I generated those
> failures on purpose: a duplicate load, two date formats, currency characters in a number
> column, a cancellation file mixed in, a missing day, one impossible manual entry, a week
> where nobody filled the cost sheet. What I cannot prove with synthetic data is my
> knowledge of your real source systems — that is what your technical interview is for.
> I have read the model, not your production pipeline."

**Q3. "How do you know the de-duplication keeps the right row?"**
> "It keeps the most recent load per reservation and stay date, because our extract always
> re-sends the newest state of a record. That rule has one known weakness: if a booking
> legitimately produces two rows for the same reservation and night — a split folio, for
> example — I would drop real revenue. Before production I would add a source primary key
> to the partition and count what the rule removes each day, so a silent overlap shows up
> as a number in the quality report instead of a mystery. That check is a one-line
> addition to `dq_results`."

**Q4. "How would you run this at Skyla, with real APIs and a small team?"**
> "Same four steps, scheduled: API pull into BigQuery raw tables, SQL transform, quality
> rules, alert. The parts that change are ingestion and delivery. Ingestion: API keys in
> secret manager, incremental load on a watermark column, a run log row per source per
> day, and a failure alert to the team channel — a pipeline that fails quietly is worse
> than one that fails loudly. Delivery: the ACT NOW rows go to a property WhatsApp group
> or a 7 am email, plain language, one action each. Ownership: a Jira ticket per request,
> with the decision the manager is trying to make written in the description before I
> scope it, and a Confluence page per source and per metric, because documentation that
> lives in chat dies in a month."

**Q5. "Your pace alert compares to last year. Skyla is growing from 170 keys to 210.
Does that not make the comparison meaningless?"**
> "Yes, if it is unadjusted — that is the honest answer, and it is why the table shows
> rooms on the books next to last year's number, not only a percentage. The fix is
> normalisation: compare occupancy on the books, not raw room counts, and compare the same
> property set — a property that opened this year has no last-year benchmark, so it shows
> `NO BENCHMARK` rather than a fake number. For a portfolio that is growing, a same-store
> pace plus an explicit new-property group is the honest split. I would build that before
> anyone sees the alert."

**Bonus Q. "A manager says the occupancy number is wrong. What do you do?"**
> "Ask which screen and which date first, then walk the metric back one layer at a time:
> the mart row, the staged reservation nights behind it, then the raw rows. Because the
> metric has one definition and one path, there is only one place for the disagreement to
> live. Usually it is one of three things: a cancelled booking still counted, a duplicate
> load, or a date that landed in the wrong timezone. I fix the source rule, add a check
> that would have caught it, and tell the manager what changed in plain language."

## 6. Live SQL drills — prepared answers

These are the patterns most likely in a live exercise:

```sql
-- 1. De-duplicate, keeping the latest load
SELECT * EXCLUDE (rn) FROM (
  SELECT *, ROW_NUMBER() OVER (PARTITION BY reservation_id, stay_dt
                               ORDER BY ingested_at DESC) AS rn
  FROM raw_pms_reservations
) WHERE rn = 1;

-- 2. Occupancy and ADR per property per month
SELECT property_name, date_trunc('month', stay_dt) AS month,
       SUM(rooms)::DOUBLE / ANY_VALUE(keys_available) AS occupancy,
       SUM(rooms * adr_inr) / SUM(rooms) AS adr
FROM stg_reservations JOIN dim_property USING (property_name)
GROUP BY 1, 2;

-- 3. Running 7-day ADR (window function with a frame)
SELECT business_date,
       AVG(adr) OVER (PARTITION BY property_name
                      ORDER BY business_date
                      ROWS BETWEEN 6 PRECEDING AND CURRENT ROW) AS adr_7d
FROM mart_daily_property;

-- 4. Month-over-month growth with LAG
SELECT month, revenue,
       revenue / LAG(revenue) OVER (ORDER BY month) - 1 AS mom_growth
FROM monthly_revenue;

-- 5. Share of total (window aggregate, no self-join)
SELECT channel_name, SUM(room_nights) AS nights,
       SUM(room_nights) / SUM(SUM(room_nights)) OVER () AS share
FROM mart_channel_mix GROUP BY 1;
```

## 7. Known trade-offs (say these before they find them)

- Synthetic data, seeded so it reproduces. Property names and rate bands follow the public
  site; the reservation values do not.
- DuckDB instead of BigQuery, for a zero-setup demo.
- `make run` is the scheduler; production needs Composer/Airflow plus alerting on failure.
- Pace is a benchmark, not a forecast. A pickup-curve model per segment is the next step.
- Alerts are computed, not pushed. Delivery is the missing production piece.
- The demo assumes one timezone. A multi-city rollout would need a property-level timezone
  on every date column, or late-night POS rows land on the wrong business date.

## 8. Questions to ask them

1. Which source breaks most often today — the PMS API, the POS export, or the Sheets files?
2. When a manager says "the number is wrong", who investigates now, and how long does it take?
3. Which one decision would you most like to make earlier than you do today? *(this is the
   alert I would build first)*
4. How much of the reporting still depends on a person remembering to send a file?
5. What does success look like for this role in 90 days — a trusted dashboard, or fewer
   spreadsheet requests?
