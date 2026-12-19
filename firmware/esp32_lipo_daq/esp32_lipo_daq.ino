/*
 * REAL-TIME SMART LiPo BATTERY CHARGING AND MONITORING SYSTEM
 * ESP32 Data Acquisition Firmware (1 Hz USB Serial JSON Stream @ 115200 baud)
 *
 * Hardware Connections (with voltage conditioning & protection):
 *   - I2C (SDA=GPIO21, SCL=GPIO22):
 *       * INA219 #1 (0x40): 12V SMPS -> SkyRC B6 V2 Input Voltage & Current
 *       * INA219 #2 (0x41): SkyRC B6 V2 -> 3S LiPo Output Voltage & Current
 *   - 1-Wire (GPIO4 + 4.7k pull-up to 3.3V):
 *       * DS18B20 Waterproof Temp Sensor strapped to 3S LiPo Pack
 *   - 3S Balance Tap ADC Inputs (via precision resistor dividers + 100nF RC + 3.3V Schottky/Zener clamp):
 *       * GPIO34 (ADC1_CH6): Cell 1 tap (0 - 4.2V -> scaled <= 3.3V)
 *       * GPIO35 (ADC1_CH7): Cell 1+2 tap (0 - 8.4V -> scaled <= 3.3V)
 *       * GPIO32 (ADC1_CH4): Cell 1+2+3 tap (0 - 12.6V -> scaled <= 3.3V)
 *
 * NEVER connect raw battery cell voltages directly to ESP32 GPIO pins!
 * NEVER generate random/simulated numbers: missing sensors report null.
 */

#include <Wire.h>
#include <Adafruit_INA219.h>
#include <OneWire.h>
#include <DallasTemperature.h>

#define ONE_WIRE_BUS   4
#define PIN_CELL1_ADC  34
#define PIN_CELL2_ADC  35
#define PIN_CELL3_ADC  32

#define SAMPLE_PERIOD_MS 1000UL
#define ADC_SAMPLES      32

// Resistor divider scale factors: V_actual = V_adc * ((R_top + R_bot) / R_bot)
// Example: R_top=100k, R_bot=100k -> 2.0 (for <= 6.6V); R_top=100k, R_bot=33k -> 4.0303 (for <= 13.3V)
static const float DIV_SCALE_1 = 2.000f;   // 100k / 100k
static const float DIV_SCALE_2 = 3.128f;   // 100k / 47k
static const float DIV_SCALE_3 = 4.030f;   // 100k / 33k
static const float ADC_VREF    = 3.300f;

Adafruit_INA219 ina_smps(0x40);
Adafruit_INA219 ina_batt(0x41);
OneWire oneWire(ONE_WIRE_BUS);
DallasTemperature tempSensors(&oneWire);

static bool g_smps_ok = false;
static bool g_batt_ok = false;
static unsigned long g_last_ms = 0;

static float readDividerVoltage(uint8_t pin, float scale) {
    uint32_t acc = 0;
    for (int i = 0; i < ADC_SAMPLES; i++) {
        acc += analogRead(pin);
        delayMicroseconds(150);
    }
    float avg = (float)acc / (float)ADC_SAMPLES;
    return (avg / 4095.0f) * ADC_VREF * scale;
}

void setup() {
    Serial.begin(115200);
    Wire.begin(21, 22);
    analogReadResolution(12);
    analogSetAttenuation(ADC_11db);

    g_smps_ok = ina_smps.begin();
    g_batt_ok = ina_batt.begin();
    tempSensors.begin();
}

void loop() {
    unsigned long now = millis();
    if (now - g_last_ms < SAMPLE_PERIOD_MS) {
        return;
    }
    g_last_ms = now;

    tempSensors.requestTemperatures();
    float tempC = tempSensors.getTempCByIndex(0);
    bool temp_valid = (tempC != DEVICE_DISCONNECTED_C && tempC > -40.0f && tempC < 125.0f);

    float v_node1 = readDividerVoltage(PIN_CELL1_ADC, DIV_SCALE_1);
    float v_node2 = readDividerVoltage(PIN_CELL2_ADC, DIV_SCALE_2);
    float v_node3 = readDividerVoltage(PIN_CELL3_ADC, DIV_SCALE_3);

    float c1 = v_node1;
    float c2 = v_node2 - v_node1;
    float c3 = v_node3 - v_node2;

    Serial.print("{\"uptime_ms\":");
    Serial.print(now);

    if (g_smps_ok) {
        float smps_v = ina_smps.getBusVoltage_V() + (ina_smps.getShuntVoltage_mV() / 1000.0f);
        float smps_i = ina_smps.getCurrent_mA() / 1000.0f;
        Serial.print(",\"smps_voltage_v\":");
        Serial.print(smps_v, 3);
        Serial.print(",\"smps_current_a\":");
        Serial.print(smps_i, 3);
    } else {
        Serial.print(",\"smps_voltage_v\":null,\"smps_current_a\":null");
    }

    if (g_batt_ok) {
        float batt_v = ina_batt.getBusVoltage_V() + (ina_batt.getShuntVoltage_mV() / 1000.0f);
        float batt_i = ina_batt.getCurrent_mA() / 1000.0f;
        Serial.print(",\"battery_voltage_v\":");
        Serial.print(batt_v, 3);
        Serial.print(",\"battery_current_a\":");
        Serial.print(batt_i, 3);
    } else {
        Serial.print(",\"battery_voltage_v\":null,\"battery_current_a\":null");
    }

    if (temp_valid) {
        Serial.print(",\"temp_c\":");
        Serial.print(tempC, 2);
    } else {
        Serial.print(",\"temp_c\":null");
    }

    Serial.print(",\"cell1_v\":");
    Serial.print(c1, 3);
    Serial.print(",\"cell2_v\":");
    Serial.print(c2, 3);
    Serial.print(",\"cell3_v\":");
    Serial.print(c3, 3);
    Serial.println("}");
}
