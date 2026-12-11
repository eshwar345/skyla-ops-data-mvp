# LinkedIn Post (draft — do not auto-post)

Repo: https://github.com/eshwar345/skyla-ops-data-mvp

---

Most hotel dashboards tell you what already happened.

I wanted to build one that speaks up before the month closes.

So I built a small data platform for a multi-brand hotel and café operator:

→ Three messy sources (PMS, POS, hand-typed F&B cost sheet) into one clean warehouse
→ Raw → staging → marts, so every metric has exactly one definition
→ Nine quality rules on every load: missing days, duplicates, impossible entries
→ A dashboard a manager can open at 7 am and trust

The part I care about most: a **pickup pace alert**. It compares the rooms on the
books for the next 14 nights with the same lead time last year, then prices the gap.
In the demo it catches one property 45% behind — about ₹1.7 lakh of room revenue at
risk, with two weeks to fix it.

Built with SQL, DuckDB and Streamlit. One command to run.

Repo: https://github.com/eshwar345/skyla-ops-data-mvp

Worth a look if you work in hospitality data.

#DataAnalytics #Hospitality #SQL #DataEngineering #RevenueManagement
