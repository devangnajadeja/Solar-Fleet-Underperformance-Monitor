"""
ingest.py

Expects the four CSV files in ./data/:
    Plant_1_Generation_Data.csv
    Plant_1_Weather_Sensor_Data.csv
    Plant_2_Generation_Data.csv
    Plant_2_Weather_Sensor_Data.csv
"""

import sqlite3
import time
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).parent / "data"
DB_PATH = Path(__file__).parent / "fleet.db"

SCHEMA = """
DROP TABLE IF EXISTS generation;
DROP TABLE IF EXISTS weather;

CREATE TABLE generation (
    ts            TEXT NOT NULL,
    plant_id      INTEGER NOT NULL,
    inverter_id   TEXT NOT NULL,
    dc_power      REAL,
    ac_power      REAL,
    daily_yield   REAL,
    total_yield   REAL
);

CREATE TABLE weather (
    ts               TEXT NOT NULL,
    plant_id         INTEGER NOT NULL,
    sensor_id        TEXT NOT NULL,
    ambient_temp     REAL,
    module_temp      REAL,
    irradiation      REAL
);
"""

INDEXES = """
CREATE INDEX idx_gen_ts       ON generation(ts);
CREATE INDEX idx_gen_inv      ON generation(inverter_id);
CREATE INDEX idx_gen_plant_ts ON generation(plant_id, ts);
CREATE INDEX idx_wx_plant_ts  ON weather(plant_id, ts);
"""


def parse_timestamp(series: pd.Series) -> pd.Series:
    """The two plants use different datetime formats in the Kaggle dataset."""
    try:
        return pd.to_datetime(series, format="%d-%m-%Y %H:%M")
    except ValueError:
        return pd.to_datetime(series)


def load_generation(path: Path, plant_id: int) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip().upper() for c in df.columns]
    out = pd.DataFrame({
        "ts":          parse_timestamp(df["DATE_TIME"]).dt.strftime("%Y-%m-%d %H:%M:%S"),
        "plant_id":    plant_id,
        "inverter_id": df["SOURCE_KEY"].astype(str),
        "dc_power":    df["DC_POWER"].astype(float),
        "ac_power":    df["AC_POWER"].astype(float),
        "daily_yield": df["DAILY_YIELD"].astype(float),
        "total_yield": df["TOTAL_YIELD"].astype(float),
    })
    return out


def load_weather(path: Path, plant_id: int) -> pd.DataFrame:
    df = pd.read_csv(path)
    df.columns = [c.strip().upper() for c in df.columns]
    out = pd.DataFrame({
        "ts":           parse_timestamp(df["DATE_TIME"]).dt.strftime("%Y-%m-%d %H:%M:%S"),
        "plant_id":     plant_id,
        "sensor_id":    df["SOURCE_KEY"].astype(str),
        "ambient_temp": df["AMBIENT_TEMPERATURE"].astype(float),
        "module_temp":  df["MODULE_TEMPERATURE"].astype(float),
        "irradiation":  df["IRRADIATION"].astype(float),
    })
    return out


def main() -> None:
    t0 = time.time()
    print(f"[ingest] opening {DB_PATH}")
    conn = sqlite3.connect(DB_PATH)

    # Session tuning — SQLite's rough equivalents of the Postgres knobs
    # used in the Reddit project: disable durability during bulk load,
    # then flip it back on at the end.
    conn.executescript("""
        PRAGMA journal_mode = MEMORY;
        PRAGMA synchronous  = OFF;
        PRAGMA temp_store   = MEMORY;
        PRAGMA cache_size   = -200000;  -- ~200 MB page cache
    """)

    print("[ingest] creating schema")
    conn.executescript(SCHEMA)

    gen_frames = []
    wx_frames  = []
    for plant_id in (1, 2):
        gen_path = DATA_DIR / f"Plant_{plant_id}_Generation_Data.csv"
        wx_path  = DATA_DIR / f"Plant_{plant_id}_Weather_Sensor_Data.csv"
        if not gen_path.exists() or not wx_path.exists():
            raise FileNotFoundError(
                f"Missing CSVs for plant {plant_id}. "
                f"Download from https://www.kaggle.com/datasets/anikannal/solar-power-generation-data "
                f"into ./data/"
            )
        print(f"[ingest] loading plant {plant_id}")
        gen_frames.append(load_generation(gen_path, plant_id))
        wx_frames.append(load_weather(wx_path, plant_id))

    gen_all = pd.concat(gen_frames, ignore_index=True)
    wx_all  = pd.concat(wx_frames,  ignore_index=True)

    print(f"[ingest] writing {len(gen_all):,} generation rows")
    gen_all.to_sql("generation", conn, if_exists="append", index=False, chunksize=10_000)

    print(f"[ingest] writing {len(wx_all):,} weather rows")
    wx_all.to_sql("weather", conn, if_exists="append", index=False, chunksize=10_000)

    print("[ingest] building indexes")
    conn.executescript(INDEXES)

    # Durability back on
    conn.executescript("PRAGMA synchronous = NORMAL;")
    conn.commit()
    conn.close()

    elapsed = time.time() - t0
    print(f"[ingest] done in {elapsed:.1f}s")


if __name__ == "__main__":
    main()
