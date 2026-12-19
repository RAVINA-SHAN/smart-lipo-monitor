"""PySerial background acquisition manager with automatic COM port detection."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, Dict, List, Optional

import serial
import serial.tools.list_ports


def list_serial_ports() -> List[Dict[str, str]]:
    """Return available USB/UART COM ports on the host."""
    ports = []
    for p in serial.tools.list_ports.comports():
        ports.append({
            "device": p.device,
            "description": p.description or "Serial Device",
            "hwid": p.hwid or "",
        })
    return ports


def _pick_auto_port() -> Optional[str]:
    """Select likely ESP32/STM32 USB-Serial port if present."""
    candidates = list(serial.tools.list_ports.comports())
    if not candidates:
        return None
    for p in candidates:
        desc = (p.description or "").lower()
        if any(k in desc for k in ("cp210", "ch340", "ch910", "ftdi", "usb serial", "stm", "esp32")):
            return p.device
    return candidates[0].device


class SerialAcquisitionManager:
    """Manages non-blocking PySerial connection and JSON-line streaming."""

    def __init__(
        self,
        on_sample: Callable[[Dict[str, Any], str], None],
        on_status: Callable[[str, Optional[str]], None],
        baudrate: int = 115200,
    ) -> None:
        self._on_sample = on_sample
        self._on_status = on_status
        self._baudrate = baudrate
        self._desired_port: Optional[str] = None
        self._auto_mode = True
        self._stop_event = threading.Event()
        self._reconnect_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._reconnect_event.set()

    def select_port(self, port: Optional[str]) -> None:
        """Select a specific COM port or None for auto-detection."""
        self._desired_port = port
        self._auto_mode = port is None or port == "AUTO"
        self._reconnect_event.set()

    def _run_loop(self) -> None:
        while not self._stop_event.is_set():
            self._reconnect_event.clear()
            port = _pick_auto_port() if self._auto_mode else self._desired_port
            if not port:
                self._on_status("DISCONNECTED", None)
                self._reconnect_event.wait(2.0)
                continue

            try:
                with serial.Serial(port, self._baudrate, timeout=1.5) as ser:
                    self._on_status("CONNECTING", port)
                    while not self._stop_event.is_set() and not self._reconnect_event.is_set():
                        raw = ser.readline()
                        if not raw:
                            continue
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line.startswith("{"):
                            continue
                        try:
                            data = json.loads(line)
                            if isinstance(data, dict):
                                self._on_sample(data, port)
                        except json.JSONDecodeError:
                            continue
            except (serial.SerialException, OSError):
                self._on_status("DISCONNECTED", None)
                self._reconnect_event.wait(2.0)
