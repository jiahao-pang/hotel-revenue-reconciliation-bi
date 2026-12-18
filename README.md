# Hotel Revenue Reconciliation & KPI Pipeline

An automated ETL and Data Quality pipeline designed to audit cross-system hospitality data (PMS, POS, Finance Ledger) and generate actionable revenue KPIs. 

## 📌 Project Overview
In the hospitality industry, revenue leakage often occurs due to disconnected systems (e.g., a cancelled booking still being charged, or POS dining charges failing to post to the guest's folio). 
This project simulates a real-world scenario by generating synthetic hotel data with injected anomalies, and then builds a robust SQL + Python pipeline to catch discrepancies and compute accurate hospitality KPIs.

## 🛠️ Tech Stack
* **Language:** Python 3 (Standard Library: `sqlite3`, `csv`)
* **Database:** SQLite (Simulating an enterprise Data Warehouse environment)
* **SQL Techniques:** Advanced CTEs, Window Functions (`LAG`, `SUM OVER`), Multi-table JOINs, Fan-out Prevention
* **Data Visualization:** `Plotly` (Interactive standalone HTML dashboard)

## 🚀 Pipeline Architecture
1. **Extract & Load (`scripts/generate_data.py`)**: Generates ~3,300 rows of synthetic operational data across `pms_bookings`, `pos_dining`, and `finance_ledger`. Injects ~5% realistic dirty data and loads them into SQLite raw staging tables.
2. **Transform - Reconciliation (`sql/01_reconciliation.sql`)**: Executes cross-system audits catching 6 distinct types of revenue leakage:
   * Duplicate bookings
   * Unposted checked-out stays
   * Cancelled-but-posted charges
   * PMS vs. Finance amount discrepancies
   * Missing required metadata (NULLs)
   * Orphan POS orders
3. **Transform - KPIs (`sql/02_revenue_kpis.sql`)**: Cleanses data, safely pre-aggregates 1-to-many POS charges to prevent fan-out duplication, and computes Monthly KPIs (Occupancy %, ADR, RevPAR, MoM Growth).
4. **Deliver (`scripts/run_pipeline.py`)**: Orchestrates the SQL scripts, exports a 75-row `anomalies_report.csv` for the Finance team, and generates an interactive `revenue_dashboard.html` for Revenue Managers.

## ⚙️ How to Run Locally
Clone the repository and run the following commands in your terminal:

```bash
# 1. Install required visualization library
pip install plotly

# 2. Generate synthetic data & SQLite database
python scripts/generate_data.py

# 3. Execute SQL pipeline, generate CSV report and HTML dashboard
python scripts/run_pipeline.py
```

## 📊 Business Impact
* Automated Auditing: Replaced manual Excel VLOOKUPs with a deterministic SQL pipeline, catching 100% of injected anomalies (75 records) with zero false positives.

* Fan-out Prevention: Successfully merged room revenue and dining revenue using CTE pre-aggregation, ensuring baseline room revenue remained strictly accurate.

* Self-Service BI: Delivered a zero-dependency, interactive HTML dashboard allowing stakeholders to instantly visualize RevPAR and Occupancy trends