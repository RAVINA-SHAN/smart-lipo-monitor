"""Real-Time Smart LiPo Battery Charging & Monitoring System — Flask-SocketIO Backend."""

from __future__ import annotations

import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, Optional

from flask import Flask, Response, jsonify, request, send_from_directory
from flask_socketio import SocketIO

from database import export_csv, get_recent_history, init_db, insert_sample
from safety import determine_charging_phase, estimate_soc_from_voltage, evaluate_safety
from serial_acq import SerialAcquisitionManager, list_serial_ports

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FRONTEND_DIR = os.path.abspath(os.path.join(BASE_DIR, ".."))
HTTP_PORT = int(os.environ.get("LIPO_HTTP_PORT", "5050"))

app = Flask(__name__, static_folder=FRONTEND_DIR, static_url_path="")
app.config["SECRET_KEY"] = "smart-lipo-monitor-2026"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

state_lock = threading.Lock()
init_db()

session_state: Dict[str, Any] = {
    "connection_status": "DISCONNECTED",
    "port": None,
    "last_rx_mono": None,
    "charge_start_mono": None,
    "was_charging": False,
    "charged_mah": 0.0,
    "last_coulomb_mono": None,
    "latest": None,
}


def _safe_float(v: Any) -> Optional[float]:
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def process_hardware_sample(raw: Dict[str, Any], port: str) -> Dict[str, Any]:
    """Process one validated sensor sample from ESP32/STM32 and emit via WebSocket."""
    now_mono = time.monotonic()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    smps_v = _safe_float(raw.get("smps_voltage_v"))
    smps_i = _safe_float(raw.get("smps_current_a"))
    batt_v = _safe_float(raw.get("battery_voltage_v"))
    batt_i = _safe_float(raw.get("battery_current_a"))
    temp_c = _safe_float(raw.get("temp_c"))
    c1 = _safe_float(raw.get("cell1_v"))
    c2 = _safe_float(raw.get("cell2_v"))
    c3 = _safe_float(raw.get("cell3_v"))

    input_power_w = round(smps_v * smps_i, 2) if (smps_v is not None and smps_i is not None) else None
    charging_power_w = round(batt_v * batt_i, 2) if (batt_v is not None and batt_i is not None) else None

    cells = [v for v in (c1, c2, c3) if v is not None]
    cell_diff_v = round(max(cells) - min(cells), 3) if len(cells) == 3 else None

    if cell_diff_v is None:
        balancing_condition = "UNAVAILABLE"
    elif cell_diff_v < 0.02:
        balancing_condition = "BALANCED"
    elif cell_diff_v < 0.05:
        balancing_condition = "BALANCING ACTIVE"
    else:
        balancing_condition = "IMBALANCED"

    with state_lock:
        session_state["connection_status"] = "LIVE"
        session_state["port"] = port
        session_state["last_rx_mono"] = now_mono

        if batt_i is not None and batt_i >= 0.05:
            session_state["was_charging"] = True
            if session_state["charge_start_mono"] is None:
                session_state["charge_start_mono"] = now_mono
            if session_state["last_coulomb_mono"] is not None:
                dt = now_mono - session_state["last_coulomb_mono"]
                if 0 < dt < 10.0:
                    session_state["charged_mah"] += (batt_i * 1000.0 * dt) / 3600.0
            session_state["last_coulomb_mono"] = now_mono
        else:
            session_state["last_coulomb_mono"] = now_mono

        elapsed_s = (
            int(now_mono - session_state["charge_start_mono"])
            if session_state["charge_start_mono"] is not None
            else 0
        )

        phase_info = determine_charging_phase(batt_v, batt_i, session_state["was_charging"])
        soc_est = estimate_soc_from_voltage(batt_v)
        smps_status = (
            "FAULT"
            if (smps_v is not None and (smps_v < 10.5 or smps_v > 13.8))
            else ("NORMAL" if smps_v is not None else "NO DATA")
        )

        record: Dict[str, Any] = {
            "connection_status": "LIVE",
            "port": port,
            "timestamp": now_str,
            "smps_voltage_v": round(smps_v, 3) if smps_v is not None else None,
            "smps_current_a": round(smps_i, 3) if smps_i is not None else None,
            "input_power_w": input_power_w,
            "charger_input_v": round(smps_v, 3) if smps_v is not None else None,
            "smps_status": smps_status,
            "battery_voltage_v": round(batt_v, 3) if batt_v is not None else None,
            "battery_current_a": round(batt_i, 3) if batt_i is not None else None,
            "charging_power_w": charging_power_w,
            "charged_mah": round(session_state["charged_mah"], 2),
            "soc_estimated_pct": soc_est,
            "temp_c": round(temp_c, 2) if temp_c is not None else None,
            "cell1_v": round(c1, 3) if c1 is not None else None,
            "cell2_v": round(c2, 3) if c2 is not None else None,
            "cell3_v": round(c3, 3) if c3 is not None else None,
            "cell_diff_v": cell_diff_v,
            "balancing_condition": balancing_condition,
            "phase": phase_info["phase"],
            "completion": phase_info["completion"],
            "progress_pct": phase_info["progress_pct"],
            "elapsed_seconds": elapsed_s,
            "alerts": evaluate_safety({
                "smps_voltage_v": smps_v,
                "battery_voltage_v": batt_v,
                "battery_current_a": batt_i,
                "temp_c": temp_c,
                "cell1_v": c1,
                "cell2_v": c2,
                "cell3_v": c3,
            }),
        }
        session_state["latest"] = record

    insert_sample(record)
    socketio.emit("telemetry", record)
    return record


def _on_serial_status(status: str, port: Optional[str]) -> None:
    with state_lock:
        session_state["connection_status"] = status
        session_state["port"] = port
        if status == "DISCONNECTED":
            session_state["latest"] = None
    socketio.emit("connection_status", {"connection_status": status, "port": port})


serial_mgr = SerialAcquisitionManager(
    on_sample=process_hardware_sample,
    on_status=_on_serial_status,
)


@app.route("/")
def serve_index() -> Any:
    return send_from_directory(FRONTEND_DIR, "index.html")


@app.route("/api/state", methods=["GET"])
def api_state() -> Any:
    with state_lock:
        return jsonify({
            "connection_status": session_state["connection_status"],
            "port": session_state["port"],
            "latest": session_state["latest"],
        })


@app.route("/api/ports", methods=["GET"])
def api_ports() -> Any:
    return jsonify({"ports": list_serial_ports()})


@app.route("/api/connect", methods=["POST"])
def api_connect() -> Any:
    body = request.get_json(silent=True) or {}
    port = body.get("port")
    serial_mgr.select_port(port)
    return jsonify({"ok": True, "selected_port": port or "AUTO"})


@app.route("/api/history", methods=["GET"])
def api_history() -> Any:
    limit = min(500, max(1, int(request.args.get("limit", "100"))))
    return jsonify({"history": get_recent_history(limit)})


@app.route("/api/export.csv", methods=["GET"])
def api_export_csv() -> Any:
    csv_text = export_csv()
    return Response(
        csv_text,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=lipo_charging_log.csv"},
    )


@app.route("/api/ingest", methods=["POST"])
def api_ingest() -> Any:
    """Ingest a validated JSON telemetry sample (e.g. from USB/Wi-Fi bridge)."""
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        return jsonify({"ok": False, "error": "Expected JSON object"}), 400
    port = str(payload.get("port") or "SERIAL_BRIDGE")
    record = process_hardware_sample(payload, port)
    return jsonify({"ok": True, "record": record}), 200


if __name__ == "__main__":
    serial_mgr.start()
    print("=" * 64)
    print("  SMART LiPo BATTERY CHARGING & MONITORING SYSTEM")
    print("=" * 64)
    print(f"  Dashboard URL : http://127.0.0.1:{HTTP_PORT}")
    print("  Hardware      : 12V SMPS -> SkyRC B6 V2 -> 3S 5400mAh LiPo")
    print("  Acquisition   : PySerial Auto-Detect (115200 baud)")
    print("=" * 64)
    socketio.run(app, host="0.0.0.0", port=HTTP_PORT, allow_unsafe_werkzeug=True)
