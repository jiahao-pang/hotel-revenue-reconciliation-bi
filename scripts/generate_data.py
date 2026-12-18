# scripts/generate_data.py
import csv
import random
import sqlite3
from datetime import date, timedelta
from pathlib import Path

# Fix random seed for reproducible synthetic dataset and anomaly counts
random.seed(42)

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
DB_PATH = BASE_DIR / "data" / "hotel.db"

ROOM_RATES = {
    "Standard": 180.0,
    "Deluxe": 240.0,
    "Fallsview": 310.0,
    "Suite": 380.0,
}
CHANNELS = ["Direct", "Expedia", "Booking"]
OUTLETS = ["Fallsview Steakhouse", "Lobby Cafe", "Waterpark Grill", "Room Service"]
PAYMENT_METHODS = ["Credit Card", "Debit", "Corporate Account"]


def random_date(start: date, end: date) -> date:
    """Return a random date between start and end (inclusive)."""
    delta = (end - start).days
    return start + timedelta(days=random.randint(0, delta))


def generate_datasets() -> None:
    """Generate synthetic PMS, POS, and Finance CSVs with controlled data anomalies."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    start_dt = date(2026, 9, 15)
    end_dt = date(2026, 12, 14)

    bookings = []
    # 1. Generate 1,200 base hotel booking records
    for i in range(1, 1201):
        booking_id = f"BKG-{10000 + i}"
        guest_id = f"GST-{random.randint(1000, 1600)}"
        room_type = random.choices(
            list(ROOM_RATES.keys()), weights=[0.4, 0.3, 0.2, 0.1]
        )[0]
        check_in = random_date(start_dt, end_dt - timedelta(days=3))
        nights = random.randint(1, 5)
        check_out = check_in + timedelta(days=nights)

        # Apply slight seasonal rate variance
        nightly_rate = round(ROOM_RATES[room_type] * random.uniform(0.95, 1.15), 2)
        total_amount = round(nightly_rate * nights, 2)

        status = random.choices(
            ["Checked-out", "Confirmed", "Cancelled"], weights=[0.75, 0.15, 0.10]
        )[0]
        channel = random.choices(CHANNELS, weights=[0.45, 0.30, 0.25])[0]

        bookings.append(
            {
                "booking_id": booking_id,
                "guest_id": guest_id,
                "room_type": room_type,
                "check_in": check_in.isoformat(),
                "check_out": check_out.isoformat(),
                "nightly_rate": nightly_rate,
                "total_amount": total_amount,
                "status": status,
                "channel": channel,
            }
        )

    # Partition disjoint index slices to inject ~5% realistic dirty data
    checked_out_idxs = [i for i, b in enumerate(bookings) if b["status"] == "Checked-out"]
    cancelled_idxs = [i for i, b in enumerate(bookings) if b["status"] == "Cancelled"]

    dup_idxs = set(checked_out_idxs[0:10])             # 10 duplicate booking rows
    unposted_idxs = set(checked_out_idxs[10:20])       # 10 checked-out bookings missing in ledger
    discrepancy_idxs = set(checked_out_idxs[20:35])    # 15 bookings with PMS vs. ledger amount mismatch
    null_rate_idxs = set(checked_out_idxs[35:41])      # 6 bookings with missing nightly_rate (NULL)
    null_channel_idxs = set(checked_out_idxs[41:53])   # 12 bookings with missing channel (NULL)
    cancelled_posted_idxs = set(cancelled_idxs[0:12])  # 12 cancelled bookings erroneously posted to ledger

    # Inject missing values (NULLs)
    for idx in null_rate_idxs:
        bookings[idx]["nightly_rate"] = None
    for idx in null_channel_idxs:
        bookings[idx]["channel"] = None

    # Inject duplicate booking rows
    duplicate_rows = [dict(bookings[idx]) for idx in dup_idxs]
    all_bookings = bookings + duplicate_rows

    # 2. Generate finance ledger entries for PMS bookings
    ledger = []
    ledger_counter = 1

    for idx, b in enumerate(bookings):
        should_post = (b["status"] == "Checked-out" and idx not in unposted_idxs) or (
            idx in cancelled_posted_idxs
        )
        if not should_post:
            continue

        amount = b["total_amount"]
        if idx in discrepancy_idxs:
            # Simulate $15-$150 mismatch caused by OTA commissions or unlogged adjustments
            diff = round(random.uniform(15.0, 150.0), 2)
            amount = round(max(10.0, amount - diff), 2)

        ledger.append(
            {
                "ledger_id": f"LDG-{20000 + ledger_counter}",
                "ref_id": b["booking_id"],
                "source_system": "PMS",
                "posted_date": b["check_out"],
                "amount_posted": amount,
                "payment_method": random.choice(PAYMENT_METHODS),
            }
        )
        ledger_counter += 1

    # 3. Generate POS dining orders and matching finance ledger entries
    pos_orders = []
    valid_checked_out_ids = [
        bookings[i]["booking_id"] for i in checked_out_idxs[53:]
    ]

    for i in range(1, 601):
        order_id = f"POS-{30000 + i}"
        if i <= 10:
            # 10 orphan records referencing non-existent booking_ids
            linked_bkg = f"BKG-999{i:02d}"
            order_dt = random_date(start_dt, end_dt).isoformat()
        elif i <= 160:
            # Walk-in dining guests with no associated room booking (NULL)
            linked_bkg = None
            order_dt = random_date(start_dt, end_dt).isoformat()
        else:
            # In-house guests charging meals to room (creates 1-to-many join relationship)
            linked_bkg = random.choice(valid_checked_out_ids[:220])
            order_dt = random_date(start_dt, end_dt).isoformat()

        subtotal = round(random.uniform(18.0, 165.0), 2)
        tip = round(subtotal * random.uniform(0.12, 0.22), 2)
        total_charge = round(subtotal + tip, 2)

        pos_orders.append(
            {
                "order_id": order_id,
                "booking_id": linked_bkg,
                "outlet_name": random.choice(OUTLETS),
                "order_date": order_dt,
                "subtotal": subtotal,
                "tip": tip,
                "total_charge": total_charge,
            }
        )

        # Record corresponding POS settlement in finance ledger
        ledger.append(
            {
                "ledger_id": f"LDG-{20000 + ledger_counter}",
                "ref_id": order_id,
                "source_system": "POS",
                "posted_date": order_dt,
                "amount_posted": total_charge,
                "payment_method": random.choice(PAYMENT_METHODS),
            }
        )
        ledger_counter += 1

    # Export raw datasets to CSV
    write_csv(RAW_DIR / "pms_bookings.csv", all_bookings)
    write_csv(RAW_DIR / "pos_dining.csv", pos_orders)
    write_csv(RAW_DIR / "finance_ledger.csv", ledger)

    # Load raw CSVs into SQLite staging tables
    load_csvs_to_sqlite()

    print("=== Synthetic Data Generation & Ingestion Complete ===")
    print(f"pms_bookings rows:   {len(all_bookings)} (includes {len(dup_idxs)} duplicates)")
    print(f"pos_dining rows:     {len(pos_orders)}")
    print(f"finance_ledger rows: {len(ledger)}")
    print("\n=== Injected Anomaly Ground Truth (Verify Against SQL Outputs) ===")
    print(f"1. Duplicate booking_id:       {len(dup_idxs)}")
    print(f"2. Unposted checked-out stays: {len(unposted_idxs)}")
    print(f"3. Cancelled but posted:       {len(cancelled_posted_idxs)}")
    print(f"4. PMS vs. Ledger mismatch:    {len(discrepancy_idxs)}")
    print(f"5. Missing NULLs (rate/chan):  {len(null_rate_idxs)} / {len(null_channel_idxs)}")
    print("6. Orphan POS booking_id:      10")


def write_csv(filepath: Path, rows: list[dict]) -> None:
    """Write a list of dictionaries to a CSV file."""
    if not rows:
        return
    with open(filepath, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)


def clean_val(val, cast_type=str):
    """Convert empty CSV strings to None (SQL NULL) and cast non-empty values."""
    if val == "" or val is None:
        return None
    return cast_type(val)


def load_csvs_to_sqlite() -> None:
    """Create raw staging tables in SQLite and bulk-load the generated CSV files."""
    if DB_PATH.exists():
        DB_PATH.unlink()

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()

    # Omit PRIMARY KEY constraints on raw staging tables so duplicate upstream rows
    # can be ingested and detected during SQL reconciliation.
    cur.execute(
        """
        CREATE TABLE pms_bookings (
            booking_id TEXT,
            guest_id TEXT,
            room_type TEXT,
            check_in TEXT,
            check_out TEXT,
            nightly_rate REAL,
            total_amount REAL,
            status TEXT,
            channel TEXT
        );
        """
    )
    cur.execute(
        """
        CREATE TABLE pos_dining (
            order_id TEXT,
            booking_id TEXT,
            outlet_name TEXT,
            order_date TEXT,
            subtotal REAL,
            tip REAL,
            total_charge REAL
        );
        """
    )
    cur.execute(
        """
        CREATE TABLE finance_ledger (
            ledger_id TEXT,
            ref_id TEXT,
            source_system TEXT,
            posted_date TEXT,
            amount_posted REAL,
            payment_method TEXT
        );
        """
    )

    with open(RAW_DIR / "pms_bookings.csv", "r", encoding="utf-8") as f:
        rows = [
            (
                clean_val(r["booking_id"]),
                clean_val(r["guest_id"]),
                clean_val(r["room_type"]),
                clean_val(r["check_in"]),
                clean_val(r["check_out"]),
                clean_val(r["nightly_rate"], float),
                clean_val(r["total_amount"], float),
                clean_val(r["status"]),
                clean_val(r["channel"]),
            )
            for r in csv.DictReader(f)
        ]
        cur.executemany(
            "INSERT INTO pms_bookings VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows
        )

    with open(RAW_DIR / "pos_dining.csv", "r", encoding="utf-8") as f:
        rows = [
            (
                clean_val(r["order_id"]),
                clean_val(r["booking_id"]),
                clean_val(r["outlet_name"]),
                clean_val(r["order_date"]),
                clean_val(r["subtotal"], float),
                clean_val(r["tip"], float),
                clean_val(r["total_charge"], float),
            )
            for r in csv.DictReader(f)
        ]
        cur.executemany("INSERT INTO pos_dining VALUES (?, ?, ?, ?, ?, ?, ?)", rows)

    with open(RAW_DIR / "finance_ledger.csv", "r", encoding="utf-8") as f:
        rows = [
            (
                clean_val(r["ledger_id"]),
                clean_val(r["ref_id"]),
                clean_val(r["source_system"]),
                clean_val(r["posted_date"]),
                clean_val(r["amount_posted"], float),
                clean_val(r["payment_method"]),
            )
            for r in csv.DictReader(f)
        ]
        cur.executemany(
            "INSERT INTO finance_ledger VALUES (?, ?, ?, ?, ?, ?)", rows
        )

    conn.commit()
    conn.close()


if __name__ == "__main__":
    generate_datasets()