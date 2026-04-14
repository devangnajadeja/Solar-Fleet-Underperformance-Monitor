"""
analysis.py
-----------
Compute the peer-comparison baseline and flag underperforming inverters.

For every (plant, timestamp) group during daylight hours, we compute the
median DC_POWER across all inverters at that plant at that moment. Any
inverter producing below FLAG_THRESHOLD * median is flagged.

Daylight hours are defined as intervals where the plant-wide median
DC_POWER is above MIN_DAYLIGHT_POWER — this avoids flagging every
inverter at night (when everyone is at zero and the ratio is undefined).

"""

import sqlite3
import time
from pathlib import Path

import pandas as pd

DB_PATH = Path(__file__).parent / "fleet.db"

FLAG_THRESHOLD     = 0.85   # below 85% of peer median = flagged
MIN_DAYLIGHT_POWER = 100.0  # plant median must exceed this to count as daylight


REBUILD_SQL = """
DROP TABLE IF EXISTS flags;

CREATE TABLE flags (
    ts           TEXT NOT NULL,
    plant_id     INTEGER NOT NULL,
    inverter_id  TEXT NOT NULL,
    dc_power     REAL,
    peer_median  REAL,
    ratio        REAL,
    is_flagged   INTEGER,
    is_daylight  INTEGER
);

CREATE INDEX idx_flags_inv      ON flags(inverter_id);
CREATE INDEX idx_flags_plant_ts ON flags(plant_id, ts);
"""


def main() -> None:
    t0 = time.time()
    conn = sqlite3.connect(DB_PATH)

    print("[analysis] loading generation table")
    gen = pd.read_sql_query(
        "SELECT ts, plant_id, inverter_id, dc_power FROM generation",
        conn,
    )
    print(f"[analysis] loaded {len(gen):,} rows")

    print("[analysis] computing peer median per (plant, ts)")
    peer = (
        gen.groupby(["plant_id", "ts"])["dc_power"]
           .median()
           .rename("peer_median")
           .reset_index()
    )

    merged = gen.merge(peer, on=["plant_id", "ts"], how="left")
    merged["is_daylight"] = (merged["peer_median"] > MIN_DAYLIGHT_POWER).astype(int)
    merged["ratio"] = merged.apply(
        lambda r: (r["dc_power"] / r["peer_median"]) if r["peer_median"] > 0 else None,
        axis=1,
    )
    merged["is_flagged"] = (
        (merged["is_daylight"] == 1) &
        (merged["ratio"] < FLAG_THRESHOLD)
    ).astype(int)

    print("[analysis] writing flags table")
    conn.executescript(REBUILD_SQL)
    merged[[
        "ts", "plant_id", "inverter_id",
        "dc_power", "peer_median", "ratio",
        "is_flagged", "is_daylight",
    ]].to_sql("flags", conn, if_exists="append", index=False, chunksize=10_000)

    conn.commit()

    # Quick summary
    summary = pd.read_sql_query(
        """
        SELECT plant_id,
               COUNT(*)                                       AS total_readings,
               SUM(is_daylight)                               AS daylight_readings,
               SUM(is_flagged)                                AS flagged_readings,
               ROUND(100.0 * SUM(is_flagged) /
                     NULLIF(SUM(is_daylight), 0), 2)           AS flag_pct_daylight
        FROM flags
        GROUP BY plant_id
        """,
        conn,
    )
    print("[analysis] summary by plant:")
    print(summary.to_string(index=False))

    worst = pd.read_sql_query(
        """
        SELECT plant_id,
               inverter_id,
               ROUND(100.0 * SUM(is_flagged) /
                     NULLIF(SUM(is_daylight), 0), 2) AS flag_pct
        FROM flags
        GROUP BY plant_id, inverter_id
        HAVING SUM(is_daylight) > 0
        ORDER BY flag_pct DESC
        LIMIT 10
        """,
        conn,
    )
    print("\n[analysis] top 10 underperforming inverters (daylight hours only):")
    print(worst.to_string(index=False))

    conn.close()
    print(f"\n[analysis] done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
