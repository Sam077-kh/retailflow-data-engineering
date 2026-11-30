"""Generate realistic, deterministic *synthetic* CSV source data."""
from __future__ import annotations

import csv
import random
from datetime import datetime, timedelta
from pathlib import Path

CUSTOMER_HEADERS = ["customer_id", "customer_name", "region", "signup_date"]
PRODUCT_HEADERS = ["product_id", "product_name", "category", "list_price"]
ORDER_HEADERS = ["order_id", "ordered_at", "customer_id", "product_id", "quantity", "unit_price", "discount_pct", "order_status"]

PRODUCTS = [
    ("P001", "Wireless Mouse", "Electronics", 29.99),
    ("P002", "Mechanical Keyboard", "Electronics", 89.00),
    ("P003", "USB-C Hub", "Electronics", 45.50),
    ("P004", "Water Bottle", "Lifestyle", 19.99),
    ("P005", "Desk Lamp", "Home", 39.95),
    ("P006", "Notebook Set", "Stationery", 14.50),
    ("P007", "Backpack", "Lifestyle", 64.00),
    ("P008", "Monitor Stand", "Home", 49.99),
    ("P009", "Pen Pack", "Stationery", 8.75),
    ("P010", "Phone Holder", "Electronics", 17.99),
    ("P011", "Cable Organizer", "Home", 11.25),
    ("P012", "Travel Mug", "Lifestyle", 24.95),
]


def _write_csv(path: Path, fields: list[str], rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def generate_sources(raw_dir: Path, row_count: int = 1200, seed: int = 42) -> dict:
    if row_count < 1:
        raise ValueError("row_count must be positive")
    raw_dir.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    customers = [
        {"customer_id": f"C{i:03d}", "customer_name": f"Customer {i:03d}",
         "region": rng.choice(["North", "South", "East", "West"]),
         "signup_date": (datetime(2025, 1, 1) + timedelta(days=rng.randrange(450))).date().isoformat()}
        for i in range(1, 81)
    ]
    products = [dict(zip(PRODUCT_HEADERS, (pid, name, category, f"{price:.2f}")))
                for pid, name, category, price in PRODUCTS]
    orders = []
    start = datetime(2026, 10, 1, 8, 0, 0)
    for i in range(1, row_count + 1):
        product = rng.choice(products)
        orders.append({
            "order_id": f"O{i:06d}",
            "ordered_at": (start + timedelta(days=rng.randrange(50), minutes=rng.randrange(800))).isoformat(),
            "customer_id": rng.choice(customers)["customer_id"],
            "product_id": product["product_id"],
            "quantity": str(rng.randint(1, 4)),
            "unit_price": product["list_price"],
            "discount_pct": str(rng.choice([0, 0, 0, 5, 10, 15, 20])),
            "order_status": rng.choices(["paid", "shipped", "cancelled"], weights=[45, 45, 10])[0],
        })
    # Inject intentional anomalies to demonstrate quality monitoring.
    # The first three records preserve their original IDs but contain invalid values.
    if row_count >= 1:
        orders[0]["quantity"] = "-2"
    if row_count >= 2:
        orders[1]["customer_id"] = "C999"
    if row_count >= 3:
        orders[2]["ordered_at"] = "not-a-date"
    if row_count >= 4:
        orders.append(orders[3].copy())  # duplicate order ID
    _write_csv(raw_dir / "customers.csv", CUSTOMER_HEADERS, customers)
    _write_csv(raw_dir / "products.csv", PRODUCT_HEADERS, products)
    _write_csv(raw_dir / "orders.csv", ORDER_HEADERS, orders)
    return {"customers": len(customers), "products": len(products), "order_rows": len(orders),
            "injected_bad_rows": min(3, row_count), "injected_duplicates": int(row_count >= 4)}
