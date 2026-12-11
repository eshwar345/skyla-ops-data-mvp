"""Run the ELT cycle: raw feeds -> staging -> marts -> data quality report.

Run: python -m src.elt
"""

from __future__ import annotations

import time
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "skyla.duckdb"
SQL_DIR = ROOT / "sql"

SQL_STEPS = ["transform.sql", "quality_checks.sql"]


def main() -> None:
    if not DB_PATH.exists():
        raise SystemExit("No database found. Run `python -m src.generate_raw` first.")

    con = duckdb.connect(str(DB_PATH))
    con.execute(
        "CREATE OR REPLACE TABLE run_log ("
        "step VARCHAR, duration_seconds DOUBLE, status VARCHAR, logged_at TIMESTAMP)"
    )

    for name in SQL_STEPS:
        started = time.time()
        con.execute((SQL_DIR / name).read_text(encoding="utf-8"))
        duration = round(time.time() - started, 2)
        con.execute(
            "INSERT INTO run_log VALUES (?, ?, 'ok', CURRENT_TIMESTAMP)", [name, duration]
        )
        print(f"{name:<22} ok in {duration:>5}s")

    print("\nRow counts")
    for table in ["stg_reservations", "mart_daily_property", "mart_channel_mix",
                  "mart_fnb_weekly", "metric_dictionary", "dq_results"]:
        count = con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        print(f"  {table:<22} {count:>7}")

    passed = con.execute("SELECT COUNT(*) FROM dq_results WHERE status = 'PASS'").fetchone()[0]
    total = con.execute("SELECT COUNT(*) FROM dq_results").fetchone()[0]
    print(f"\nData quality: {passed}/{total} checks pass")
    for row in con.execute(
        "SELECT check_id, status, check_name, issues_found FROM dq_results "
        "WHERE status <> 'PASS' ORDER BY check_id"
    ).fetchall():
        print(f"  {row[1]:<4} {row[0]} {row[2]} ({row[3]} issue(s))")

    con.close()


if __name__ == "__main__":
    main()
