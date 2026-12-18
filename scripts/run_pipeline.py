# scripts/run_pipeline.py
import sqlite3
import csv
import urllib.request
from pathlib import Path
try:
    import plotly.graph_objects as go
    from plotly.subplots import make_subplots
except ImportError:
    print("Error: Plotly not installed. Please run 'pip install plotly'")
    exit(1)

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "hotel.db"
SQL_DIR = BASE_DIR / "sql"
OUTPUT_CSV = BASE_DIR / "data" / "anomalies_report.csv"
OUTPUT_HTML = BASE_DIR / "data" / "revenue_dashboard.html"

def run_reconciliation(conn: sqlite3.Connection) -> None:
    """Execute reconciliation SQL and export anomalies to CSV for Finance team."""
    print("Running 01_reconciliation.sql...")
    sql_query = (SQL_DIR / "01_reconciliation.sql").read_text(encoding="utf-8")
    
    cur = conn.cursor()
    cur.execute(sql_query)
    rows = cur.fetchall()
    headers = [desc[0] for desc in cur.description]
    
    with open(OUTPUT_CSV, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
        
    print(f" -> Exported {len(rows)} anomalies to {OUTPUT_CSV.name}")

def run_kpis_and_dashboard(conn: sqlite3.Connection) -> None:
    """Execute KPI SQL and generate an interactive HTML dashboard using Plotly."""
    print("Running 02_revenue_kpis.sql and building dashboard...")
    sql_query = (SQL_DIR / "02_revenue_kpis.sql").read_text(encoding="utf-8")
    
    cur = conn.cursor()
    cur.execute(sql_query)
    rows = cur.fetchall()
    
    # Parse rows into columns for Plotly
    months = sorted(list(set(r[0] for r in rows)))
    room_types = sorted(list(set(r[1] for r in rows)))
    
    # Initialize a 2-row subplot (Top: RevPAR, Bottom: Occupancy)
    fig = make_subplots(
        rows=2, cols=1, 
        shared_xaxes=True,
        subplot_titles=("RevPAR by Room Type ($)", "Occupancy Rate by Room Type (%)"),
        vertical_spacing=0.1
    )
    
    colors = {"Standard": "#1f77b4", "Deluxe": "#ff7f0e", "Fallsview": "#2ca02c", "Suite": "#d62728"}
    
    for room in room_types:
        # Filter data for specific room type
        room_data = [r for r in rows if r[1] == room]
        x_months = [r[0] for r in room_data]
        y_revpar = [r[7] for r in room_data]    # Index 7 is revpar
        y_occ = [r[5] for r in room_data]       # Index 5 is occupancy_pct
        
        # Add RevPAR Bar Chart
        fig.add_trace(
            go.Bar(name=room, x=x_months, y=y_revpar, marker_color=colors[room], legendgroup=room),
            row=1, col=1
        )
        # Add Occupancy Line Chart
        fig.add_trace(
            go.Scatter(name=room, x=x_months, y=y_occ, mode="lines+markers", marker_color=colors[room], legendgroup=room, showlegend=False),
            row=2, col=1
        )

    fig.update_layout(
        title_text="Canadian Niagara Hotels - Monthly Revenue & KPI Dashboard",
        height=800,
        hovermode="x unified",
        template="plotly_white"
    )
    
    # Save standalone HTML file
    fig.write_html(str(OUTPUT_HTML))
    print(f" -> Dashboard successfully generated at {OUTPUT_HTML.name}")

def main():
    if not DB_PATH.exists():
        print(f"Database {DB_PATH.name} not found. Please run generate_data.py first.")
        return
        
    conn = sqlite3.connect(DB_PATH)
    run_reconciliation(conn)
    run_kpis_and_dashboard(conn)
    conn.close()
    
    print("\n=== Pipeline Execution Complete ===")

if __name__ == "__main__":
    main()