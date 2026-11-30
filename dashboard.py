"""Streamlit analytics dashboard backed by SQLite marts."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

from retailflow.generator import generate_sources
from retailflow.pipeline import run_pipeline

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "retailflow.db"
RAW_DIR = ROOT / "data" / "raw"

st.set_page_config(page_title="RetailFlow | Data Engineering", page_icon="📊", layout="wide")
st.title("RetailFlow | Retail Order Pipeline")
st.caption("Synthetic CSV sources → validation & deduplication → SQLite warehouse → SQL data marts")

if not DB_PATH.exists():
    with st.spinner("Preparing reproducible sample dataset and data warehouse..."):
        if not all((RAW_DIR / filename).exists() for filename in ("customers.csv", "products.csv", "orders.csv")):
            generate_sources(RAW_DIR)
        run_pipeline(RAW_DIR, DB_PATH)

if st.sidebar.button("Re-run ETL pipeline"):
    run_pipeline(RAW_DIR, DB_PATH)
    st.rerun()

with sqlite3.connect(DB_PATH) as conn:
    metrics = pd.read_sql_query("""SELECT COUNT(*) AS orders, COALESCE(SUM(net_revenue_cents),0) / 100.0 AS revenue,
        COUNT(DISTINCT customer_id) AS customers FROM fact_orders""", conn).iloc[0]
    day = pd.read_sql_query("""SELECT order_date, total_orders, completed_orders,
        revenue_cents / 100.0 AS revenue FROM mart_daily_sales ORDER BY order_date""", conn)
    category = pd.read_sql_query("""SELECT category, total_orders, completed_orders,
        revenue_cents / 100.0 AS revenue FROM mart_category_sales ORDER BY revenue_cents DESC""", conn)
    runs = pd.read_sql_query("""SELECT started_at, source_rows, accepted_rows, rejected_rows,
        duplicate_rows, fact_count, status FROM pipeline_runs ORDER BY run_id DESC LIMIT 10""", conn)
    rejects = pd.read_sql_query("""SELECT source_line,order_id,reason
        FROM rejected_records WHERE run_id=(SELECT MAX(run_id) FROM pipeline_runs)
        ORDER BY source_line LIMIT 20""", conn)

m1, m2, m3 = st.columns(3)
m1.metric("Valid orders", f"{int(metrics['orders']):,}")
m2.metric("Net revenue (USD)", f"${float(metrics['revenue']):,.2f}")
m3.metric("Unique customers", f"{int(metrics['customers']):,}")

left, right = st.columns(2)
with left:
    st.subheader("Daily net revenue")
    st.line_chart(day.set_index("order_date")["revenue"], y_label="USD")
with right:
    st.subheader("Revenue by product category")
    st.bar_chart(category.set_index("category")["revenue"], y_label="USD")

st.subheader("Data quality & pipeline observability")
st.caption("The example source deliberately includes three invalid rows and one duplicate for QA demonstration.")
st.dataframe(runs, use_container_width=True, hide_index=True)
with st.expander("Rejected & duplicate source records (most recent run)"):
    st.dataframe(rejects, use_container_width=True, hide_index=True)
with st.expander("Aggregated data marts"):
    st.dataframe(day, use_container_width=True, hide_index=True)
    st.dataframe(category, use_container_width=True, hide_index=True)
st.caption("All records are generated for demonstration. No real customer or payment data is used.")
