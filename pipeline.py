"""CSV -> validated dimensions/facts -> SQLite data mart. Standard library only."""
from __future__ import annotations

import csv
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS dim_customers (
    customer_id TEXT PRIMARY KEY,
    customer_name TEXT NOT NULL,
    region TEXT NOT NULL,
    signup_date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS dim_products (
    product_id TEXT PRIMARY KEY,
    product_name TEXT NOT NULL,
    category TEXT NOT NULL,
    list_price_cents INTEGER NOT NULL CHECK(list_price_cents >= 0)
);
CREATE TABLE IF NOT EXISTS fact_orders (
    order_id TEXT PRIMARY KEY,
    ordered_at TEXT NOT NULL,
    order_date TEXT NOT NULL,
    customer_id TEXT NOT NULL REFERENCES dim_customers(customer_id),
    product_id TEXT NOT NULL REFERENCES dim_products(product_id),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK(unit_price_cents >= 0),
    discount_pct INTEGER NOT NULL CHECK(discount_pct BETWEEN 0 AND 100),
    order_status TEXT NOT NULL CHECK(order_status IN ('paid','shipped','cancelled')),
    net_revenue_cents INTEGER NOT NULL CHECK(net_revenue_cents >= 0)
);
CREATE INDEX IF NOT EXISTS idx_orders_date ON fact_orders(order_date);
CREATE INDEX IF NOT EXISTS idx_orders_product ON fact_orders(product_id);
CREATE TABLE IF NOT EXISTS mart_daily_sales (
    order_date TEXT PRIMARY KEY,
    total_orders INTEGER NOT NULL,
    completed_orders INTEGER NOT NULL,
    revenue_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS mart_category_sales (
    category TEXT PRIMARY KEY,
    total_orders INTEGER NOT NULL,
    completed_orders INTEGER NOT NULL,
    revenue_cents INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    source_rows INTEGER NOT NULL,
    accepted_rows INTEGER NOT NULL,
    rejected_rows INTEGER NOT NULL,
    duplicate_rows INTEGER NOT NULL,
    fact_count INTEGER NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejected_records (
    reject_id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id INTEGER NOT NULL REFERENCES pipeline_runs(run_id),
    source_line INTEGER NOT NULL,
    order_id TEXT,
    reason TEXT NOT NULL
);
"""


def _csv_rows(path: Path):
    with path.open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        if not reader.fieldnames:
            raise ValueError(f"CSV has no header: {path}")
        for line_number, row in enumerate(reader, start=2):
            yield line_number, row


def _cents(value: str) -> int:
    try:
        amount = Decimal(str(value))
        if not amount.is_finite() or amount < 0:
            raise ValueError("price must be nonnegative and finite")
        return int((amount * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))
    except (InvalidOperation, TypeError) as exc:
        raise ValueError("price is not a number") from exc


def _load_dimensions(conn: sqlite3.Connection, raw_dir: Path):
    for _, row in _csv_rows(raw_dir / "customers.csv"):
        datetime.strptime(row["signup_date"], "%Y-%m-%d")
        conn.execute("""INSERT INTO dim_customers VALUES (?, ?, ?, ?)
            ON CONFLICT(customer_id) DO UPDATE SET customer_name=excluded.customer_name,
            region=excluded.region, signup_date=excluded.signup_date""",
            (row["customer_id"], row["customer_name"], row["region"], row["signup_date"]))
    for _, row in _csv_rows(raw_dir / "products.csv"):
        conn.execute("""INSERT INTO dim_products VALUES (?, ?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET product_name=excluded.product_name,
            category=excluded.category, list_price_cents=excluded.list_price_cents""",
            (row["product_id"], row["product_name"], row["category"], _cents(row["list_price"])))


def _validate(row: dict, customers: set[str], products: set[str]) -> tuple:
    order_id = row["order_id"].strip()
    if not order_id:
        raise ValueError("missing order_id")
    if row["customer_id"] not in customers:
        raise ValueError("unknown customer_id")
    if row["product_id"] not in products:
        raise ValueError("unknown product_id")
    try:
        date = datetime.fromisoformat(row["ordered_at"])
    except (ValueError, TypeError) as exc:
        raise ValueError("invalid ordered_at") from exc
    try:
        quantity = int(row["quantity"])
        discount = int(row["discount_pct"])
    except (TypeError, ValueError) as exc:
        raise ValueError("quantity or discount is not an integer") from exc
    if quantity <= 0:
        raise ValueError("quantity must be positive")
    if not 0 <= discount <= 100:
        raise ValueError("discount_pct must be between 0 and 100")
    if row["order_status"] not in {"paid", "shipped", "cancelled"}:
        raise ValueError("invalid order_status")
    cents = _cents(row["unit_price"])
    # Integer arithmetic ensures cents are not lost to floating point.
    revenue = 0 if row["order_status"] == "cancelled" else (cents * quantity * (100 - discount) + 50) // 100
    return (order_id, date.isoformat(), date.date().isoformat(), row["customer_id"],
            row["product_id"], quantity, cents, discount, row["order_status"], revenue)


def _refresh_marts(conn: sqlite3.Connection) -> None:
    conn.execute("DELETE FROM mart_daily_sales")
    conn.execute("""INSERT INTO mart_daily_sales
        SELECT order_date, COUNT(*),
        SUM(CASE WHEN order_status != 'cancelled' THEN 1 ELSE 0 END),
        COALESCE(SUM(net_revenue_cents), 0)
        FROM fact_orders GROUP BY order_date""")
    conn.execute("DELETE FROM mart_category_sales")
    conn.execute("""INSERT INTO mart_category_sales
        SELECT p.category, COUNT(*),
        SUM(CASE WHEN f.order_status != 'cancelled' THEN 1 ELSE 0 END),
        COALESCE(SUM(f.net_revenue_cents), 0)
        FROM fact_orders f JOIN dim_products p ON p.product_id = f.product_id
        GROUP BY p.category""")


def run_pipeline(raw_dir: Path, db_path: Path) -> dict:
    """Atomically load/upsert data, quarantine invalid rows, and rebuild marts.

    A second run with the same sources does not duplicate facts or revenue.
    The audit log records each pipeline execution separately.
    """
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(db_path) as conn:
        conn.executescript(SCHEMA)
        # A single transaction for dimensions, facts, marts and run audit.
        with conn:
            _load_dimensions(conn, raw_dir)
            customers = {r[0] for r in conn.execute("SELECT customer_id FROM dim_customers")}
            products = {r[0] for r in conn.execute("SELECT product_id FROM dim_products")}
            seen = set()
            source_rows = accepted = rejected = duplicates = 0
            bad_records = []
            for line, row in _csv_rows(raw_dir / "orders.csv"):
                source_rows += 1
                try:
                    record = _validate(row, customers, products)
                    if record[0] in seen:
                        duplicates += 1
                        bad_records.append((line, record[0], "duplicate order_id in source"))
                        continue
                    seen.add(record[0])
                    conn.execute("""INSERT INTO fact_orders
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(order_id) DO UPDATE SET
                        ordered_at=excluded.ordered_at, order_date=excluded.order_date,
                        customer_id=excluded.customer_id, product_id=excluded.product_id,
                        quantity=excluded.quantity, unit_price_cents=excluded.unit_price_cents,
                        discount_pct=excluded.discount_pct, order_status=excluded.order_status,
                        net_revenue_cents=excluded.net_revenue_cents""", record)
                    accepted += 1
                except (ValueError, KeyError, sqlite3.IntegrityError) as exc:
                    rejected += 1
                    bad_records.append((line, row.get("order_id", ""), str(exc)))
            _refresh_marts(conn)
            fact_count = conn.execute("SELECT COUNT(*) FROM fact_orders").fetchone()[0]
            started_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
            cursor = conn.execute("""INSERT INTO pipeline_runs
                (started_at,source_rows,accepted_rows,rejected_rows,duplicate_rows,fact_count,status)
                VALUES (?,?,?,?,?,?,?)""",
                (started_at, source_rows, accepted, rejected, duplicates, fact_count, "success"))
            for line, order_id, reason in bad_records:
                conn.execute("""INSERT INTO rejected_records(run_id,source_line,order_id,reason)
                    VALUES (?,?,?,?)""", (cursor.lastrowid, line, order_id, reason))
    return {"run_id": cursor.lastrowid, "source_rows": source_rows, "accepted_rows": accepted,
            "rejected_rows": rejected, "duplicate_rows": duplicates, "fact_count": fact_count,
            "status": "success"}


def quality_checks(db_path: Path) -> dict:
    """Run post-load integrity checks; error if the warehouse is inconsistent."""
    if not db_path.exists():
        raise FileNotFoundError(db_path)
    with sqlite3.connect(db_path) as conn:
        checks = {
            "no_orphan_customers": """SELECT COUNT(*) FROM fact_orders f LEFT JOIN dim_customers c
                ON c.customer_id=f.customer_id WHERE c.customer_id IS NULL""",
            "no_orphan_products": """SELECT COUNT(*) FROM fact_orders f LEFT JOIN dim_products p
                ON p.product_id=f.product_id WHERE p.product_id IS NULL""",
            "no_negative_revenue": "SELECT COUNT(*) FROM fact_orders WHERE net_revenue_cents < 0",
            "no_cancelled_revenue": "SELECT COUNT(*) FROM fact_orders WHERE order_status='cancelled' AND net_revenue_cents != 0",
            "daily_mart_matches_facts": """SELECT ABS(
                (SELECT COALESCE(SUM(net_revenue_cents),0) FROM fact_orders) -
                (SELECT COALESCE(SUM(revenue_cents),0) FROM mart_daily_sales))""",
            "category_mart_matches_facts": """SELECT ABS(
                (SELECT COALESCE(SUM(net_revenue_cents),0) FROM fact_orders) -
                (SELECT COALESCE(SUM(revenue_cents),0) FROM mart_category_sales))""",
        }
        result = {name: conn.execute(query).fetchone()[0] == 0 for name, query in checks.items()}
    return result


def report(db_path: Path) -> dict:
    with sqlite3.connect(db_path) as conn:
        orders, revenue_cents = conn.execute("SELECT COUNT(*), COALESCE(SUM(net_revenue_cents),0) FROM fact_orders").fetchone()
        daily = conn.execute("SELECT COUNT(*) FROM mart_daily_sales").fetchone()[0]
        categories = conn.execute("SELECT COUNT(*) FROM mart_category_sales").fetchone()[0]
        last_run = conn.execute("""SELECT source_rows,accepted_rows,rejected_rows,duplicate_rows,status
            FROM pipeline_runs ORDER BY run_id DESC LIMIT 1""").fetchone()
    return {"orders_in_warehouse": orders, "total_revenue": f"{revenue_cents / 100:,.2f}",
            "days": daily, "categories": categories,
            "last_run": {"source_rows": last_run[0], "accepted": last_run[1],
                         "rejected": last_run[2], "duplicates": last_run[3], "status": last_run[4]}}
