"""Generate realistic, deliberately messy raw feeds for the Skyla data platform.

Sources modelled
----------------
raw_pms_reservations : property management system export, one row per reservation night
raw_pos_covers       : restaurant / cafe point of sale export, one row per outlet per day
raw_fnb_cost_sheet   : weekly F&B cost sheet that a manager still keeps in Google Sheets
seed_properties      : room inventory (keys per property)
seed_load_meta       : the extract date ("as of" date) for this run

The mess is on purpose: duplicate loads, mixed date formats, currency text,
one missing day, cancelled rows and one bad manual entry. The pipeline must
catch all of it, which is exactly what the quality checks prove.

Run: python -m src.generate_raw
"""

from __future__ import annotations

import random
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
DB_PATH = ROOT / "data" / "skyla.duckdb"

RNG = random.Random(42)
AS_OF = date(2026, 12, 10)        # the day this extract was taken
HISTORY_START = date(2025, 12, 1)  # first date with actual stays
BOOKING_HORIZON = date(2027, 2, 28)  # future stay dates already on the books

# ---------------------------------------------------------------------------
# Seed data. Property names mirror the brands on skylacollective.com.
# Numbers are illustrative, not Skyla's real financials.
# ---------------------------------------------------------------------------
PROPERTIES = [
    {"property_name": "Skyla Studios & Suites, Kondapur", "code": "SK-KON", "brand": "Skyla",
     "keys": 48, "base_occ": 0.79, "base_adr": 3450, "cafe": True},
    {"property_name": "Skyla Studios & Suites, Madhapur", "code": "SK-MAD", "brand": "Skyla",
     "keys": 44, "base_occ": 0.77, "base_adr": 3600, "cafe": False},
    {"property_name": "Skyla Studios & Suites, Jubilee Hills", "code": "SK-JUB", "brand": "Skyla",
     "keys": 28, "base_occ": 0.74, "base_adr": 4200, "cafe": True},
    {"property_name": "Hyber Hotels, Gachibowli", "code": "HY-GAC", "brand": "Hyber",
     "keys": 36, "base_occ": 0.82, "base_adr": 2950, "cafe": True},
    {"property_name": "Aptly Serviced Apartments, HITEC City", "code": "AP-HTC", "brand": "Aptly",
     "keys": 14, "base_occ": 0.71, "base_adr": 2600, "cafe": False},
]

CHANNEL_MIX = {
    "Skyla": [("Direct", 0.24), ("Booking.com", 0.24), ("MakeMyTrip", 0.22),
              ("Corporate", 0.22), ("Walk-in", 0.08)],
    "Hyber": [("Direct", 0.20), ("Booking.com", 0.24), ("MakeMyTrip", 0.24),
              ("Corporate", 0.26), ("Walk-in", 0.06)],
    "Aptly": [("Direct", 0.30), ("Booking.com", 0.22), ("MakeMyTrip", 0.20),
              ("Corporate", 0.20), ("Walk-in", 0.08)],
}

ROOM_TYPES = {
    "Skyla": ["Studio", "Studio with Kitchenette", "Suite"],
    "Hyber": ["Smart Queen", "Smart Twin", "Work Suite"],
    "Aptly": ["1BHK", "2BHK"],
}

# outlet name -> (covers per sold room, average spend per cover in INR)
OUTLETS = {
    "In-house Dining": (0.62, 430),
    "Room Service": (0.22, 520),
    "FondOf Coffee": (1.15, 240),
}

LOADED_AT = datetime(2026, 12, 10, 6, 0, 0)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def weighted_choice(options: list[tuple[str, float]]) -> str:
    """Pick one option using its weight."""
    names = [name for name, _ in options]
    weights = [weight for _, weight in options]
    return RNG.choices(names, weights=weights, k=1)[0]


def target_occupancy(prop: dict, stay: date) -> float:
    """Final occupancy a property is expected to reach for one date."""
    occ = prop["base_occ"]
    dow = stay.weekday()
    if prop["brand"] == "Hyber":          # business hotel: weekdays are stronger
        occ *= 1.06 if dow < 4 else 0.84
    else:                                  # long-stay: weekends are stronger
        occ *= 0.95 if dow < 4 else 1.09
    if stay.month in (1, 2, 11, 12):       # peak season in Hyderabad
        occ *= 1.08
    elif stay.month in (7, 8, 9):          # monsoon lull
        occ *= 0.96
    occ *= RNG.uniform(0.93, 1.07)

    # The story behind the bonus alert: one property is pacing behind for the
    # next three weeks. The pipeline should shout about it.
    if prop["brand"] == "Aptly" and date(2026, 12, 11) <= stay <= date(2026, 12, 31):
        occ *= 0.60
    return max(0.35, min(0.97, occ))


def booking_lead_days() -> int:
    """Days between booking and arrival. Most bookings land 0-20 days out."""
    return int(RNG.triangular(0, 95, 11))


def build_reservations() -> tuple[list[dict], dict[tuple[str, date], int]]:
    """Create one synthetic row per reservation night, keeping only rows booked
    on or before AS_OF so the future books look like a real pickup curve."""
    rows: list[dict] = []
    rooms_booked: dict[tuple[str, date], int] = {}
    stay = HISTORY_START
    while stay <= BOOKING_HORIZON:
        for prop in PROPERTIES:
            if prop["property_name"] == "Hyber Hotels, Gachibowli" and stay == date(2026, 9, 14):
                continue  # the missing day the quality check must catch
            final_rooms = int(round(prop["keys"] * target_occupancy(prop, stay)))
            sold_today = 0
            night = 0
            while sold_today < final_rooms:
                rooms = min(RNG.choice([1, 1, 1, 2, 2, 3]), final_rooms - sold_today)
                lead = booking_lead_days()
                booked_on = stay - timedelta(days=lead)
                if booked_on > AS_OF:
                    sold_today += rooms  # not booked yet, but skip so we finish
                    continue
                night += 1
                adr = prop["base_adr"] * RNG.uniform(0.88, 1.18)
                adr = round(adr / 50) * 50
                if prop["brand"] == "Skyla" and rooms >= 2:
                    adr = adr * 0.94  # small discount for longer blocks
                rows.append({
                    "_stay": stay,
                    "_book": booked_on,
                    "reservation_id": f"{prop['code']}-{stay:%y%m%d}-{night:03d}",
                    "property_name": prop["property_name"],
                    "brand": prop["brand"],
                    "room_type": RNG.choice(ROOM_TYPES[prop["brand"]]),
                    "channel": weighted_choice(CHANNEL_MIX[prop["brand"]]),
                    "rooms": rooms,
                    "_adr": float(adr),
                    "status": "Confirmed" if stay > AS_OF else "Checked Out",
                    "ingested_at": LOADED_AT + timedelta(minutes=RNG.randint(0, 90)),
                })
                sold_today += rooms
            if stay <= AS_OF:
                rooms_booked[(prop["property_name"], stay)] = final_rooms
        stay += timedelta(days=1)
    return rows, rooms_booked


def add_source_mess(rows: list[dict]) -> list[dict]:
    """Add duplicates and a few cancelled reservations, as real feeds do."""
    extra = []
    for row in rows:
        if RNG.random() < 0.012:  # duplicate load of the same night
            dup = dict(row)
            dup["_adr"] = round(row["_adr"] * RNG.uniform(0.95, 1.05), 2)
            dup["ingested_at"] = LOADED_AT + timedelta(hours=2, minutes=RNG.randint(0, 59))
            extra.append(dup)
        if row["_stay"] <= AS_OF and RNG.random() < 0.02:  # cancelled booking
            cxl = dict(row)
            cxl["reservation_id"] = row["reservation_id"] + "-CXL"
            cxl["status"] = "Cancelled"
            extra.append(cxl)
    return rows + extra


def render_stay(d: date) -> str:
    """Some rows arrive as DD/MM/YYYY, the rest as ISO."""
    return d.strftime("%d/%m/%Y") if RNG.random() < 0.07 else d.isoformat()


def render_booking(d: date) -> str:
    return d.strftime("%d-%m-%Y") if RNG.random() < 0.05 else d.isoformat()


def render_adr(value: float) -> str:
    roll = RNG.random()
    if roll < 0.004:
        return "n/a"                  # typed by hand, unrecoverable
    if roll < 0.03:
        return f"₹{value:,.0f}"      # pasted from a formatted spreadsheet
    if roll < 0.09:
        return f"{value:,.0f}"       # thousand separator, no decimals
    return f"{value:.2f}"


def render_channel(name: str) -> str:
    roll = RNG.random()
    if roll < 0.05:
        return name.upper()
    if roll < 0.08:
        return name.lower()
    if name == "MakeMyTrip" and roll < 0.11:
        return "Make My Trip"
    return name


def render_status(status: str) -> str:
    roll = RNG.random()
    if roll < 0.04:
        return status.upper()
    if roll < 0.07:
        return status.lower()
    return status


def build_pos(rooms_booked: dict[tuple[str, date], int]) -> tuple[list[dict], dict]:
    """Dining/cafe sales. Only for dates that already happened."""
    rows: list[dict] = []
    weekly_sales: dict[tuple[str, date], float] = {}
    serial = 0
    day = HISTORY_START
    while day <= AS_OF:
        for prop in PROPERTIES:
            sold = rooms_booked.get((prop["property_name"], day), 0)
            monday = day - timedelta(days=day.weekday())
            for outlet, (cover_factor, spend) in OUTLETS.items():
                if outlet == "FondOf Coffee" and not prop["cafe"]:
                    continue
                base = sold if outlet != "FondOf Coffee" else sold + 12  # walk-in guests
                covers = int(round(base * cover_factor * RNG.uniform(0.8, 1.2)))
                if covers <= 0:
                    continue
                sales = covers * spend * RNG.uniform(0.85, 1.15)
                serial += 1
                rows.append({
                    "pos_id": f"POS-{day:%y%m%d}-{serial:05d}",
                    "property_name": prop["property_name"],
                    "business_date": day.strftime("%d/%m/%Y") if RNG.random() < 0.04 else day.isoformat(),
                    "outlet": outlet,
                    "covers": covers,
                    "net_sales": f"₹{sales:,.0f}" if RNG.random() < 0.05 else f"{sales:.2f}",
                    "ingested_at": LOADED_AT + timedelta(minutes=RNG.randint(0, 120)),
                })
                weekly_sales[(prop["property_name"], monday)] = (
                    weekly_sales.get((prop["property_name"], monday), 0.0) + sales
                )
                if RNG.random() < 0.01:  # duplicate POS upload
                    dup = dict(rows[-1])
                    dup["ingested_at"] = LOADED_AT + timedelta(hours=3)
                    rows.append(dup)
        day += timedelta(days=1)

    # A handful of refund lines, negative and easy to mis-sum.
    for _ in range(6):
        ref = dict(RNG.choice(rows))
        ref["pos_id"] = ref["pos_id"] + "-REF"
        ref["covers"] = 0
        ref["net_sales"] = f"-{float(ref['net_sales'].replace('₹', '').replace(',', '')) * 0.3:.2f}"
        rows.append(ref)
    return rows, weekly_sales


def build_cost_sheet(weekly_sales: dict) -> list[dict]:
    """Weekly manual F&B cost sheet: one row per property per Monday."""
    rows = []
    week = HISTORY_START
    while week <= AS_OF:
        for prop in PROPERTIES:
            sales = weekly_sales.get((prop["property_name"], week), 0.0)
            pct = RNG.uniform(0.28, 0.35)
            cost = sales * pct
            if prop["property_name"] == "Hyber Hotels, Gachibowli" and week == date(2026, 6, 1):
                continue  # nobody filled the sheet that week
            value = f"{cost:,.0f}"
            if prop["property_name"] == "Aptly Serviced Apartments, HITEC City" and week == date(2026, 8, 3):
                value = "n/a"  # typed by hand, not a number
            rows.append({
                "week_start": week,
                "property_name": prop["property_name"],
                "fnb_cost_inr": value,
                "notes": "Manual sheet, shared drive",
            })
        week += timedelta(days=7)
    return rows


# ---------------------------------------------------------------------------
# Load
# ---------------------------------------------------------------------------
def write_table(con: duckdb.DuckDBPyConnection, name: str, ddl: str,
                rows: list[dict], columns: list[str]) -> None:
    con.execute(f"DROP TABLE IF EXISTS {name}")
    con.execute(f"CREATE TABLE {name} ({ddl})")
    if not rows:
        return
    frame = pd.DataFrame(rows)[columns]
    con.register("_batch", frame)
    con.execute(f"INSERT INTO {name} SELECT {', '.join(columns)} FROM _batch")
    con.unregister("_batch")


def main() -> None:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH))

    reservations, rooms_booked = build_reservations()
    reservations = add_source_mess(reservations)

    # One bad manual entry: 70 rooms typed into a property with 48 keys.
    reservations.append({
        "_stay": date(2026, 10, 3), "_book": date(2026, 9, 1),
        "reservation_id": "MANUAL-0001",
        "property_name": "Skyla Studios & Suites, Kondapur", "brand": "Skyla",
        "room_type": "Studio", "channel": "Direct", "rooms": 70, "_adr": 3400.0,
        "status": "Checked Out", "ingested_at": LOADED_AT,
    })

    pms_rows = [{
        "reservation_id": r["reservation_id"],
        "property_name": r["property_name"],
        "brand": r["brand"],
        "stay_date": render_stay(r["_stay"]),
        "booking_date": render_booking(r["_book"]),
        "channel": render_channel(r["channel"]),
        "room_type": r["room_type"],
        "rooms": int(r["rooms"]),
        "adr": render_adr(r["_adr"]),
        "status": render_status(r["status"]),
        "ingested_at": r["ingested_at"],
    } for r in reservations]

    pos_rows, weekly_sales = build_pos(rooms_booked)
    cost_rows = build_cost_sheet(weekly_sales)

    write_table(
        con, "raw_pms_reservations",
        "reservation_id VARCHAR, property_name VARCHAR, brand VARCHAR, stay_date VARCHAR, "
        "booking_date VARCHAR, channel VARCHAR, room_type VARCHAR, rooms INTEGER, adr VARCHAR, "
        "status VARCHAR, ingested_at TIMESTAMP",
        pms_rows,
        ["reservation_id", "property_name", "brand", "stay_date", "booking_date", "channel",
         "room_type", "rooms", "adr", "status", "ingested_at"],
    )
    write_table(
        con, "raw_pos_covers",
        "pos_id VARCHAR, property_name VARCHAR, business_date VARCHAR, outlet VARCHAR, "
        "covers INTEGER, net_sales VARCHAR, ingested_at TIMESTAMP",
        pos_rows,
        ["pos_id", "property_name", "business_date", "outlet", "covers", "net_sales", "ingested_at"],
    )
    write_table(
        con, "raw_fnb_cost_sheet",
        "week_start DATE, property_name VARCHAR, fnb_cost_inr VARCHAR, notes VARCHAR",
        cost_rows,
        ["week_start", "property_name", "fnb_cost_inr", "notes"],
    )
    write_table(
        con, "seed_properties",
        "property_name VARCHAR, brand VARCHAR, keys_available INTEGER",
        [{"property_name": p["property_name"], "brand": p["brand"],
          "keys_available": p["keys"]} for p in PROPERTIES],
        ["property_name", "brand", "keys_available"],
    )
    con.execute("DROP TABLE IF EXISTS seed_load_meta")
    con.execute(
        "CREATE TABLE seed_load_meta AS SELECT ?::DATE AS as_of_date, ?::TIMESTAMP AS loaded_at, "
        "'synthetic PMS + POS + Sheets export' AS source_note",
        [AS_OF, LOADED_AT],
    )

    con.close()
    print(f"raw_pms_reservations : {len(pms_rows):>6} rows")
    print(f"raw_pos_covers       : {len(pos_rows):>6} rows")
    print(f"raw_fnb_cost_sheet   : {len(cost_rows):>6} rows")
    print(f"database             : {DB_PATH}")


if __name__ == "__main__":
    main()
