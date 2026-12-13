import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "data"))

from build_sample_db import build  # noqa: E402

from src.sql_guardrails import validate_sql  # noqa: E402


def test_build_sample_db(tmp_path):
    db = build(n_vessels=5, n_legs=50, n_deliveries=20, seed=1, db_path=tmp_path / "fleet.db")
    conn = sqlite3.connect(db)
    counts = {
        t: conn.execute(validate_sql(f"SELECT COUNT(*) FROM {t}")).fetchone()[0]
        for t in ("vessels", "voyage_legs", "bunker_deliveries")
    }
    assert counts == {"vessels": 5, "voyage_legs": 50, "bunker_deliveries": 20}

    orphans = conn.execute(
        "SELECT COUNT(*) FROM voyage_legs l LEFT JOIN vessels v USING (vessel_id) WHERE v.vessel_id IS NULL"
    ).fetchone()[0]
    assert orphans == 0
    assert conn.execute("SELECT MIN(arrival_time > departure_time) FROM voyage_legs").fetchone()[0] == 1
    conn.close()
