"""Measurement-based safety evaluation, SOC estimation, and CC/CV phase logic."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# 3S LiPo (11.1V nominal, 12.6V max, 5400mAh, 2.7A proposed charge) limits
MAX_PACK_V = 12.65
MIN_PACK_V = 9.00
MAX_CELL_V = 4.22
MIN_CELL_V = 3.00
MAX_CHARGE_A = 3.00       # 2.7A proposed + 0.3A sensor tolerance
WARN_TEMP_C = 45.0
FAULT_TEMP_C = 55.0
WARN_IMBALANCE_V = 0.05
FAULT_IMBALANCE_V = 0.15
SMPS_MIN_V = 10.50
SMPS_MAX_V = 13.80


def estimate_soc_from_voltage(pack_v: Optional[float]) -> Optional[float]:
    """Estimate 3S LiPo SOC% from pack voltage using piece-wise OCV curve."""
    if pack_v is None or pack_v <= 0:
        return None
    cell_v = pack_v / 3.0
    points = [
        (3.00, 0.0),
        (3.50, 10.0),
        (3.70, 25.0),
        (3.80, 45.0),
        (3.85, 55.0),
        (3.95, 70.0),
        (4.05, 85.0),
        (4.15, 95.0),
        (4.20, 100.0),
    ]
    if cell_v <= points[0][0]:
        return 0.0
    if cell_v >= points[-1][0]:
        return 100.0
    for i in range(len(points) - 1):
        v0, s0 = points[i]
        v1, s1 = points[i + 1]
        if v0 <= cell_v <= v1:
            return round(s0 + (cell_v - v0) * (s1 - s0) / (v1 - v0), 1)
    return None


def determine_charging_phase(
    pack_v: Optional[float],
    charge_a: Optional[float],
    was_charging: bool,
) -> Dict[str, Any]:
    """Determine CC/CV charging phase and completion status from real measurements."""
    if pack_v is None or charge_a is None:
        return {"phase": "UNKNOWN", "completion": "NO TELEMETRY", "progress_pct": None}

    if charge_a < -0.20:
        return {"phase": "FAULT", "completion": "REVERSE CURRENT", "progress_pct": None}

    if pack_v >= 12.50 and charge_a < 0.15 and was_charging:
        return {"phase": "COMPLETE", "completion": "CHARGING COMPLETE", "progress_pct": 100.0}

    if charge_a < 0.05:
        soc = estimate_soc_from_voltage(pack_v)
        return {"phase": "IDLE / STANDBY", "completion": "STANDBY", "progress_pct": soc}

    if pack_v >= 12.45:
        # CV taper progress from 2.7A down to 0.15A
        taper = max(0.0, min(1.0, (2.70 - charge_a) / (2.70 - 0.15)))
        pct = round(85.0 + 15.0 * taper, 1)
        return {"phase": "CV (CONSTANT VOLTAGE)", "completion": "CHARGING", "progress_pct": pct}

    soc = estimate_soc_from_voltage(pack_v)
    pct = round(min(85.0, soc if soc is not None else 0.0), 1)
    return {"phase": "CC (CONSTANT CURRENT)", "completion": "CHARGING", "progress_pct": pct}


def evaluate_safety(sample: Dict[str, Any]) -> List[Dict[str, str]]:
    """Evaluate all 7 measurement-based safety conditions."""
    alerts: List[Dict[str, str]] = []

    smps_v = sample.get("smps_voltage_v")
    batt_v = sample.get("battery_voltage_v")
    batt_i = sample.get("battery_current_a")
    temp_c = sample.get("temp_c")
    c1 = sample.get("cell1_v")
    c2 = sample.get("cell2_v")
    c3 = sample.get("cell3_v")

    # 1. Reverse Polarity
    if (smps_v is not None and smps_v < 0) or (batt_v is not None and batt_v < 0) or (batt_i is not None and batt_i < -0.2):
        alerts.append({"code": "REVERSE_POLARITY", "level": "FAULT", "message": "Reverse polarity or negative current detected!"})

    # 2. SMPS Failure
    if smps_v is not None and (smps_v < SMPS_MIN_V or smps_v > SMPS_MAX_V):
        alerts.append({"code": "SMPS_FAILURE", "level": "FAULT", "message": f"SMPS output out of range ({smps_v:.2f} V)."})

    # 3. Overvoltage
    cells = [v for v in (c1, c2, c3) if v is not None]
    if (batt_v is not None and batt_v > MAX_PACK_V) or any(v > MAX_CELL_V for v in cells):
        alerts.append({"code": "OVERVOLTAGE", "level": "FAULT", "message": "Pack or cell overvoltage (>4.22V/cell or >12.65V)!"} )

    # 4. Undervoltage
    if (batt_v is not None and 0 <= batt_v < MIN_PACK_V) or any(0 <= v < MIN_CELL_V for v in cells):
        alerts.append({"code": "UNDERVOLTAGE", "level": "FAULT", "message": "Pack or cell undervoltage (<3.00V/cell or <9.00V)!"})

    # 5. Excessive Charging Current
    if batt_i is not None and batt_i > MAX_CHARGE_A:
        alerts.append({"code": "OVERCURRENT", "level": "FAULT", "message": f"Charging current {batt_i:.2f} A exceeds 3.00 A limit!"})

    # 6. High Temperature
    if temp_c is not None:
        if temp_c >= FAULT_TEMP_C:
            alerts.append({"code": "HIGH_TEMP", "level": "FAULT", "message": f"Critical battery temperature: {temp_c:.1f} °C!"})
        elif temp_c >= WARN_TEMP_C:
            alerts.append({"code": "HIGH_TEMP", "level": "WARNING", "message": f"Elevated battery temperature: {temp_c:.1f} °C."})

    # 7. Cell Imbalance
    if len(cells) == 3:
        diff = max(cells) - min(cells)
        if diff >= FAULT_IMBALANCE_V:
            alerts.append({"code": "CELL_IMBALANCE", "level": "FAULT", "message": f"Severe cell imbalance: ΔV = {diff:.3f} V!"})
        elif diff >= WARN_IMBALANCE_V:
            alerts.append({"code": "CELL_IMBALANCE", "level": "WARNING", "message": f"Cell imbalance detected: ΔV = {diff:.3f} V."})

    return alerts
