"""SQLite persistence and CSV export for Smart LiPo Charging Monitor."""

from __future__ import annotations

import csv
import io
import os
import sqlite3
import threading
from typing import Any, Dict, List

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, "lipo_telemetry.db")

_db_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    """Create telemetry_samples table if it does not exist."""
    with _db_lock, _connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS telemetry_samples (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                port TEXT,
                smps_voltage_v REAL,
                smps_current_a REAL,
                input_power_w REAL,
                battery_voltage_v REAL,
                battery_current_a REAL,
                charging_power_w REAL,
                charged_mah REAL,
                soc_estimated_pct REAL,
                temp_c REAL,
                cell1_v REAL,
                cell2_v REAL,
                cell3_v REAL,
                cell_diff_v REAL,
                phase TEXT,
                faults TEXT
            )
            """
        )
        conn.commit()


def insert_sample(record: Dict[str, Any]) -> None:
    """Persist one validated hardware telemetry sample."""
    with _db_lock, _connect() as conn:
        conn.execute(
            """
            INSERT INTO telemetry_samples (
                timestamp, port, smps_voltage_v, smps_current_a, input_power_w,
                battery_voltage_v, battery_current_a, charging_power_w, charged_mah,
                soc_estimated_pct, temp_c, cell1_v, cell2_v, cell3_v, cell_diff_v,
                phase, faults
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record.get("timestamp"),
                record.get("port"),
                record.get("smps_voltage_v"),
                record.get("smps_current_a"),
                record.get("input_power_w"),
                record.get("battery_voltage_v"),
                record.get("battery_current_a"),
                record.get("charging_power_w"),
                record.get("charged_mah"),
                record.get("soc_estimated_pct"),
                record.get("temp_c"),
                record.get("cell1_v"),
                record.get("cell2_v"),
                record.get("cell3_v"),
                record.get("cell_diff_v"),
                record.get("phase"),
                ",".join(f["code"] for f in record.get("alerts", [])),
            ),
        )
        conn.commit()


def get_recent_history(limit: int = 100) -> List[Dict[str, Any]]:
    """Fetch most recent telemetry samples from SQLite."""
    with _db_lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM telemetry_samples ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]


def export_csv() -> str:
    """Export all stored telemetry samples as CSV text."""
    with _db_lock, _connect() as conn:
        rows = conn.execute(
            "SELECT * FROM telemetry_samples ORDER BY id ASC"
        ).fetchall()
        output = io.StringIO()
        writer = csv.writer(output)
        headers = [
            "id", "timestamp", "port", "smps_voltage_v", "smps_current_a",
            "input_power_w", "battery_voltage_v", "battery_current_a",
            "charging_power_w", "charged_mah", "soc_estimated_pct", "temp_c",
            "cell1_v", "cell2_v", "cell3_v", "cell_diff_v", "phase", "faults",
        ]
        writer.writerow(headers)
        for r in rows:
            writer.writerow([r[h] for h in headers])
        return output.getvalue()
