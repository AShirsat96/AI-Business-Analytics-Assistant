"""
Generate a synthetic SQLite database for the fleet-operations demo.

Creates data/fleet_operations.db with three tables:
  vessels, voyage_legs, bunker_deliveries

All data is randomly generated (seeded for reproducibility) - no real vessels/companies.

Usage:
    python data/build_sample_db.py [--vessels 25] [--legs 1500] [--deliveries 600] [--seed 42]
"""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent / "fleet_operations.db"

VESSEL_TYPES = {
    # type: (dwt range, cargo types, base fuel MT/day)
    "Bulk Carrier": ((35_000, 210_000), ["Iron Ore", "Coal", "Grain", "Bauxite"], 28),
    "Oil Tanker": ((50_000, 320_000), ["Crude Oil", "Fuel Oil"], 35),
    "Chemical Tanker": ((8_000, 50_000), ["Methanol", "Caustic Soda", "Palm Oil"], 18),
    "Container Ship": ((20_000, 200_000), ["Containers"], 60),
    "LNG Carrier": ((70_000, 100_000), ["LNG"], 45),
}
FLAGS = ["Singapore", "Panama", "Liberia", "Marshall Islands", "Malta", "Bahamas", "Hong Kong", "Greece"]
OPERATORS = ["Oceanic Bulk Pte", "Blue Horizon Shipping", "Meridian Tankers", "Coral Sea Lines", "Northstar Maritime"]
NAME_A = ["Pacific", "Atlantic", "Golden", "Silver", "Northern", "Eastern", "Ocean", "Star", "Coral", "Jade", "Iron", "Pearl"]
NAME_B = ["Pioneer", "Voyager", "Spirit", "Glory", "Harmony", "Venture", "Fortune", "Trader", "Dawn", "Phoenix", "Express", "Breeze"]
PORTS = {
    # port: (lat, lon)
    "Singapore": (1.26, 103.84), "Rotterdam": (51.95, 4.14), "Shanghai": (31.23, 121.47),
    "Fujairah": (25.12, 56.33), "Houston": (29.73, -95.27), "Santos": (-23.96, -46.30),
    "Port Hedland": (-20.31, 118.58), "Qingdao": (36.07, 120.32), "Busan": (35.10, 129.04),
    "Durban": (-29.87, 31.03), "Algeciras": (36.13, -5.44), "Ras Tanura": (26.64, 50.16),
}
BUNKER_PORTS = ["Singapore", "Rotterdam", "Fujairah", "Houston", "Algeciras", "Busan", "Durban"]
FUEL_BASE_PRICE = {"VLSFO": 620, "HSFO": 470, "MGO": 820, "LNG": 700}
SUPPLIERS = ["Harbour Fuels", "MarineEnergy Co", "Straits Bunkering", "Global Oil Supply", "BlueFlame LNG"]

START = datetime(2023, 1, 1)
END = datetime(2024, 12, 31)

SCHEMA = """
CREATE TABLE vessels (
    vessel_id     INTEGER PRIMARY KEY,
    imo_number    TEXT UNIQUE NOT NULL,
    vessel_name   TEXT NOT NULL,
    vessel_type   TEXT NOT NULL,
    flag_state    TEXT NOT NULL,
    dwt           INTEGER NOT NULL,
    year_built    INTEGER NOT NULL,
    operator      TEXT NOT NULL
);
CREATE TABLE voyage_legs (
    leg_id            INTEGER PRIMARY KEY,
    vessel_id         INTEGER NOT NULL REFERENCES vessels(vessel_id),
    departure_port    TEXT NOT NULL,
    arrival_port      TEXT NOT NULL,
    departure_time    TEXT NOT NULL,
    arrival_time      TEXT NOT NULL,
    distance_nm       REAL NOT NULL,
    cargo_type        TEXT NOT NULL,
    cargo_tonnes      REAL NOT NULL,
    fuel_consumed_mt  REAL NOT NULL,
    avg_speed_knots   REAL NOT NULL
);
CREATE TABLE bunker_deliveries (
    delivery_id       INTEGER PRIMARY KEY,
    vessel_id         INTEGER NOT NULL REFERENCES vessels(vessel_id),
    port              TEXT NOT NULL,
    delivery_date     TEXT NOT NULL,
    fuel_grade        TEXT NOT NULL,
    quantity_mt       REAL NOT NULL,
    price_usd_per_mt  REAL NOT NULL,
    supplier          TEXT NOT NULL
);
CREATE INDEX idx_legs_vessel ON voyage_legs(vessel_id);
CREATE INDEX idx_bunker_vessel ON bunker_deliveries(vessel_id);
"""


def _distance_nm(a: str, b: str, rng: random.Random) -> float:
    """Rough great-circle-ish distance with a routing factor."""
    import math

    (lat1, lon1), (lat2, lon2) = PORTS[a], PORTS[b]
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlon = math.radians(lon2 - lon1)
    central = math.acos(min(1, max(-1, math.sin(p1) * math.sin(p2) + math.cos(p1) * math.cos(p2) * math.cos(dlon))))
    return round(central * 3440.065 * rng.uniform(1.15, 1.35), 1)


def build(n_vessels: int, n_legs: int, n_deliveries: int, seed: int, db_path: Path = DB_PATH) -> Path:
    rng = random.Random(seed)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)

    vessels, used_names, used_imo = [], set(), set()
    for vid in range(1, n_vessels + 1):
        vtype = rng.choice(list(VESSEL_TYPES))
        (lo, hi), _, _ = VESSEL_TYPES[vtype]
        while (name := f"MV {rng.choice(NAME_A)} {rng.choice(NAME_B)}") in used_names:
            pass
        used_names.add(name)
        while (imo := str(rng.randint(9_000_000, 9_999_999))) in used_imo:
            pass
        used_imo.add(imo)
        vessels.append((vid, imo, name, vtype, rng.choice(FLAGS), rng.randint(lo, hi) // 100 * 100,
                        rng.randint(2005, 2023), rng.choice(OPERATORS)))
    conn.executemany("INSERT INTO vessels VALUES (?,?,?,?,?,?,?,?)", vessels)

    legs = []
    span_days = (END - START).days
    for lid in range(1, n_legs + 1):
        v = rng.choice(vessels)
        vtype, dwt, year_built = v[3], v[5], v[6]
        _, cargos, base_fuel = VESSEL_TYPES[vtype]
        dep, arr = rng.sample(list(PORTS), 2)
        dist = _distance_nm(dep, arr, rng)
        speed = round(rng.uniform(10.5, 15.5) if vtype != "Container Ship" else rng.uniform(15, 21), 1)
        hours = dist / speed
        dep_time = START + timedelta(days=rng.uniform(0, span_days - 40))
        arr_time = dep_time + timedelta(hours=hours)
        ballast = rng.random() < 0.3
        cargo = "Ballast" if ballast else rng.choice(cargos)
        cargo_t = 0.0 if ballast else round(dwt * rng.uniform(0.7, 0.97), 0)
        age_factor = 1 + max(0, 2024 - year_built) * 0.006
        speed_factor = (speed / 13.0) ** 3
        fuel = round(base_fuel * speed_factor * age_factor * (0.85 if ballast else 1.0) * hours / 24 * rng.uniform(0.92, 1.08), 1)
        legs.append((lid, v[0], dep, arr, dep_time.isoformat(timespec="minutes"),
                     arr_time.isoformat(timespec="minutes"), dist, cargo, cargo_t, fuel, speed))
    conn.executemany("INSERT INTO voyage_legs VALUES (?,?,?,?,?,?,?,?,?,?,?)", legs)

    deliveries = []
    for did in range(1, n_deliveries + 1):
        v = rng.choice(vessels)
        grade = "LNG" if v[3] == "LNG Carrier" else rng.choices(["VLSFO", "HSFO", "MGO"], weights=[6, 3, 1])[0]
        date = START + timedelta(days=rng.randint(0, span_days))
        trend = 1 + 0.08 * ((date - START).days / span_days) * rng.choice([-1, 1])
        price = round(FUEL_BASE_PRICE[grade] * trend * rng.uniform(0.9, 1.1), 2)
        qty = round(rng.uniform(80, 400) if grade == "MGO" else rng.uniform(500, 3000), 1)
        supplier = "BlueFlame LNG" if grade == "LNG" else rng.choice(SUPPLIERS[:4])
        deliveries.append((did, v[0], rng.choice(BUNKER_PORTS), date.date().isoformat(), grade, qty, price, supplier))
    conn.executemany("INSERT INTO bunker_deliveries VALUES (?,?,?,?,?,?,?,?)", deliveries)

    conn.commit()
    conn.close()
    return db_path


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--vessels", type=int, default=25)
    p.add_argument("--legs", type=int, default=1500)
    p.add_argument("--deliveries", type=int, default=600)
    p.add_argument("--seed", type=int, default=42)
    a = p.parse_args()
    path = build(a.vessels, a.legs, a.deliveries, a.seed)
    print(f"Database created: {path}")
    print(f"  vessels={a.vessels}, voyage_legs={a.legs}, bunker_deliveries={a.deliveries}")


if __name__ == "__main__":
    main()
