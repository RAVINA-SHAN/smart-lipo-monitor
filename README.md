# Real-Time Smart LiPo Battery Charging & Monitoring System

Hardware-integrated charging monitor for a **3S 11.1V 5400mAh LiPo** battery (max **12.6V**, Balance Charge @ **2.7A**) powered by a **12V SMPS** and **SkyRC B6 V2** balance charger.

## 1. SkyRC B6 V2 Telemetry Investigation

The **SkyRC B6 V2** uses a proprietary Micro-USB HID interface for Charge Master PC software and does not expose SMPS input current, external pack temperature, or open UART/Serial telemetry. To avoid bypassing or interfering with the B6 V2's built-in charging and safety control, this system uses **independent, non-invasive measurement circuits** on an **ESP32** streaming JSON over USB Serial (`115200` baud) to the Python backend.

## 2. System Architecture & Wiring Diagram

```
[12V DC SMPS] ---> [INA219 #1 (0x40)] ---> [SkyRC B6 V2 Charger] ---> [INA219 #2 (0x41)] ---> [3S LiPo 11.1V 5400mAh]
                          |                                                  |                        |
                          +---------------------> [ESP32 I2C: GPIO21/22] <---+                        |
                                                        |                                             |
[DS18B20 Temp Sensor (4.7k pull-up)] ---------> [ESP32 GPIO4]                                         |
                                                        |                                             |
[JST-XH 4-Pin Balance Tap] ---> [Precision Voltage Dividers + 100nF RC + 3.3V Clamp] ---> [ESP32 GPIO34/35/32]
                                                        |
                                                 [USB Serial 115200]
                                                        |
                                       [Python Flask-SocketIO + SQLite]
                                                        |
                                            [Web Dashboard (Chart.js)]
```

### Voltage Conditioning & GPIO Protection (Mandatory)
**Never** connect LiPo cells directly to ESP32 ADC pins (max `3.3V`):
- **Cell 1 Tap (0–4.2V):** `100kΩ` (0.1%) top / `100kΩ` (0.1%) bottom → `GPIO34` (`≤ 2.10V`)
- **Cell 1+2 Tap (0–8.4V):** `100kΩ` (0.1%) top / `47kΩ` (0.1%) bottom → `GPIO35` (`≤ 2.68V`)
- **Cell 1+2+3 Tap (0–12.6V):** `100kΩ` (0.1%) top / `33kΩ` (0.1%) bottom → `GPIO32` (`≤ 3.13V`)
- Place a `100nF` ceramic capacitor and a `3.3V` Zener / BAT54S Schottky clamp diode at each ADC node to GND/3.3V.

## 3. Bill of Materials (Component List)

| Component | Specification / Rating | Qty |
|---|---|---|
| Switching Power Supply | 12V DC, ≥ 5A (60W+) regulated SMPS | 1 |
| Balance Charger | SkyRC B6 V2 (set to LiPo Balance, 3S, 2.7A) | 1 |
| Battery | 11.1V 5400mAh 3S LiPo (XT60 + JST-XH 4-pin) | 1 |
| Microcontroller | ESP32 DevKit V1 (CP2102/CH340 USB-Serial) | 1 |
| Current/Voltage Sensors | INA219 breakout (0x40 SMPS, 0x41 Battery; 0.05Ω shunt for ≥3A) | 2 |
| Temperature Sensor | DS18B20 waterproof probe + 4.7kΩ pull-up resistor | 1 |
| Voltage Divider Resistors | 100kΩ (×4), 47kΩ (×1), 33kΩ (×1) 0.1% metal film | 6 |
| ADC Protection | 100nF ceramic capacitors (×3), 3.3V Zener/BAT54S (×3) | 6 |

## 4. Installation & Running

1. Flash `firmware/esp32_lipo_daq/esp32_lipo_daq.ino` to the ESP32 using Arduino IDE (`Adafruit INA219`, `OneWire`, `DallasTemperature` libraries).
2. Install Python dependencies and start the backend:
   ```powershell
   cd "D:\agents\smart_lipo_monitor\backend"
   pip install -r requirements.txt
   python app.py
   ```
3. Open `http://127.0.0.1:5050` in your browser.

## 5. Laboratory Testing Procedure

1. **Cold Check (No Battery):** Power only the ESP32 via USB. Confirm dashboard shows `DISCONNECTED` until serial opens, then `LIVE` with `NO FIX` / `--` where sensors are absent.
2. **Divider Verification:** Measure each ADC node with a multimeter against a bench PSU (`4.2V`, `8.4V`, `12.6V`) before connecting the ESP32 to confirm all ADC pins stay `≤ 3.3V`.
3. **SMPS & Charger Check:** Connect 12V SMPS → INA219 #1 → SkyRC B6 V2. Verify SMPS voltage (`~12.0V`) and `NORMAL` status.
4. **Live Balance Charge:** Connect the 3S LiPo (XT60 + JST-XH balance tap + DS18B20 strapped to pack). Start **LiPo Balance Charge 3S 2.7A** on the B6 V2 and verify Cell 1/2/3 voltages, CC→CV phase transition, live Chart.js curves, SQLite logging, and CSV export.
