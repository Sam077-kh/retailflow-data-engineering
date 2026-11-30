# Architecture and decisions

```mermaid
flowchart LR
    A[customers.csv] --> D[CSV ingestion]
    B[products.csv] --> D
    C[orders.csv] --> D
    D --> E[Schema + business validation]
    E --> F[Invalid + duplicates quarantine]
    E --> G[SQLite dim_customers / dim_products]
    G --> H[SQLite fact_orders: UPSERT]
    E --> H
    H --> I[SQL aggregation marts]
    I --> J[Streamlit dashboard]
    H --> K[Post-load quality checks]
    F --> L[Pipeline run audit]
    H --> L
```

## Data contract

- `dim_customers` keyed on `customer_id`.
- `dim_products` keyed on `product_id`.
- `fact_orders` keyed on `order_id`, referencing both dimensions.
- `mart_daily_sales` is one row per order date.
- `mart_category_sales` is one row per product category.
- `pipeline_runs` persists run-level source/accepted/rejected/duplicate/fact counts.
- `rejected_records` stores source line, order ID and rejection reason per run.

### Rules and business semantics

- Validate foreign keys, timestamps, positive integer quantity, valid status, nonnegative numeric price, and 0–100% discount.
- `cancelled` orders remain in fact tables but contribute **zero** net revenue and are excluded from `completed_orders`.
- `paid` and `shipped` orders are counted as completed.
- `net_revenue_cents = round_half_up(unit_price_cents * quantity * (100 - discount_pct) / 100)` for non-cancelled orders.
- Store monetary values as *integer cents* to avoid floating point drift.
- De-duplicate IDs within each source file; first valid occurrence wins; duplicate lines appear in quarantine.
- Fact rows are UPSERTed by order ID: re-running the same source will not double-count facts, customers, or sales.
- Marts are rebuilt from facts on each run, ensuring aggregates reflect revised data.

### Trade-offs / production roadmap

This intentionally small local pipeline uses CSV, SQLite, and Python standard library: easy to evaluate without cloud access. For production-scale deployment, add source-arrival orchestration (Airflow), object storage, partitioned analytical formats (Parquet), incremental CDC, schema migrations, lineage tracking, monitoring alerts, and role-based access controls. An important limitation: if a source order disappears from the CSV, it is **not** deleted from the existing warehouse; a production design needs explicit delete/tombstone handling. Data generation is reproducible and synthetic; no external integrations or live sales data are claimed.
