import sqlite3
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

DB_PATH = Path(__file__).parent / "fleet.db"

st.set_page_config(
    page_title="Solar Fleet Monitor",
    page_icon="☀️",
    layout="wide",
)


@st.cache_data
def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    with sqlite3.connect(DB_PATH) as conn:
        return pd.read_sql_query(sql, conn, params=params)


# ──────────────────────────── sidebar ────────────────────────────
st.sidebar.title("☀️ Solar Fleet Monitor")
st.sidebar.caption("Peer-comparison baseline • 85% threshold")

view = st.sidebar.radio(
    "View",
    ["Fleet health", "Ranked underperformers", "Inverter drill-down"],
)

plants = query("SELECT DISTINCT plant_id FROM flags ORDER BY plant_id")
plant_filter = st.sidebar.selectbox(
    "Plant",
    options=["All"] + plants["plant_id"].astype(str).tolist(),
)
plant_where = "" if plant_filter == "All" else f"WHERE plant_id = {int(plant_filter)}"


# ──────────────────────────── view 1 ────────────────────────────
if view == "Fleet health":
    st.title("Fleet health summary")

    kpi = query(f"""
        SELECT COUNT(DISTINCT inverter_id)                  AS inverters,
               SUM(is_flagged)                              AS flagged,
               SUM(is_daylight)                             AS daylight,
               ROUND(100.0 * SUM(is_flagged) /
                     NULLIF(SUM(is_daylight), 0), 2)         AS flag_pct
        FROM flags
        {plant_where}
    """)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Inverters",         f"{int(kpi['inverters'][0]):,}")
    c2.metric("Daylight readings", f"{int(kpi['daylight'][0]):,}")
    c3.metric("Flagged readings",  f"{int(kpi['flagged'][0]):,}")
    c4.metric("Flag rate",         f"{kpi['flag_pct'][0]}%")

    st.subheader("Daily flag rate")
    daily = query(f"""
        SELECT SUBSTR(ts, 1, 10)                         AS date,
               ROUND(100.0 * SUM(is_flagged) /
                     NULLIF(SUM(is_daylight), 0), 2)      AS flag_pct
        FROM flags
        {plant_where}
        GROUP BY date
        ORDER BY date
    """)
    fig = px.bar(daily, x="date", y="flag_pct",
                 labels={"flag_pct": "Flag rate (%)", "date": "Date"})
    fig.update_layout(height=400)
    st.plotly_chart(fig, use_container_width=True)

    st.caption(
        "Flag rate = share of daylight readings where an inverter produced "
        "below 85% of its plant's median inverter at that timestamp."
    )


# ──────────────────────────── view 2 ────────────────────────────
elif view == "Ranked underperformers":
    st.title("Ranked underperformers")
    st.caption("Inverters ranked by daylight-hour flag rate. Top rows need attention first.")

    ranked = query(f"""
        SELECT plant_id,
               inverter_id,
               SUM(is_daylight)                             AS daylight_readings,
               SUM(is_flagged)                              AS flagged_readings,
               ROUND(100.0 * SUM(is_flagged) /
                     NULLIF(SUM(is_daylight), 0), 2)         AS flag_pct,
               ROUND(AVG(CASE WHEN is_daylight = 1
                              THEN ratio END), 3)            AS avg_ratio
        FROM flags
        {plant_where}
        GROUP BY plant_id, inverter_id
        HAVING SUM(is_daylight) > 0
        ORDER BY flag_pct DESC
    """)
    st.dataframe(ranked, use_container_width=True, height=500)

    st.download_button(
        "Download as CSV",
        data=ranked.to_csv(index=False),
        file_name="ranked_underperformers.csv",
        mime="text/csv",
    )


# ──────────────────────────── view 3 ────────────────────────────
elif view == "Inverter drill-down":
    st.title("Inverter drill-down")

    inverters = query(f"""
        SELECT DISTINCT plant_id, inverter_id
        FROM flags
        {plant_where}
        ORDER BY plant_id, inverter_id
    """)
    inverters["label"] = (
        "Plant " + inverters["plant_id"].astype(str) +
        " — " + inverters["inverter_id"]
    )
    choice = st.selectbox("Select an inverter", inverters["label"].tolist())

    row = inverters[inverters["label"] == choice].iloc[0]
    plant_id = int(row["plant_id"])
    inverter = row["inverter_id"]

    ts = query("""
        SELECT ts, dc_power, peer_median, ratio, is_flagged, is_daylight
        FROM flags
        WHERE plant_id = ? AND inverter_id = ?
        ORDER BY ts
    """, params=(plant_id, inverter))
    ts["ts"] = pd.to_datetime(ts["ts"])

    fig = go.Figure()
    fig.add_trace(go.Scatter(
        x=ts["ts"], y=ts["peer_median"],
        mode="lines", name="Peer median (expected)",
        line=dict(color="#9CA3AF", width=1.5),
    ))
    fig.add_trace(go.Scatter(
        x=ts["ts"], y=ts["dc_power"],
        mode="lines", name="This inverter",
        line=dict(color="#2563EB", width=1.5),
    ))
    flagged = ts[ts["is_flagged"] == 1]
    if not flagged.empty:
        fig.add_trace(go.Scatter(
            x=flagged["ts"], y=flagged["dc_power"],
            mode="markers", name="Flagged",
            marker=dict(color="#DC2626", size=5),
        ))
    fig.update_layout(
        height=500,
        xaxis_title="Timestamp",
        yaxis_title="DC power (kW)",
        legend=dict(orientation="h", yanchor="bottom", y=1.02),
    )
    st.plotly_chart(fig, use_container_width=True)

    daylight_rows = int(ts["is_daylight"].sum())
    flagged_rows  = int(ts["is_flagged"].sum())
    pct = round(100 * flagged_rows / daylight_rows, 2) if daylight_rows else 0.0

    c1, c2, c3 = st.columns(3)
    c1.metric("Daylight readings", f"{daylight_rows:,}")
    c2.metric("Flagged readings",  f"{flagged_rows:,}")
    c3.metric("Flag rate",         f"{pct}%")
