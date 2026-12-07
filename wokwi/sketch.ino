#include <WiFi.h>
#include <PubSubClient.h>
#include <DHT.h>
#include <LiquidCrystal_I2C.h>
#include <ESP32Servo.h>

// ==================== KHAI BÁO CHÂN PHẦN CỨNG ====================
#define DHT22_PIN           4
#define MQ2_PIN             35
#define LID_SR04_TRIG_PIN   23
#define LID_SR04_ECHO_PIN   34
#define BUTTON_PIN          18
#define RED_LED_PIN         27
#define GREEN_LED_PIN       25
#define BUZZER              26
#define BODY_SR04_TRIG_PIN  19
#define BODY_SR04_ECHO_PIN  32
#define SERVO_PIN           17
#define LCD_SDA             21
#define LCD_SCL             22

#define DHT_TYPE            DHT22
#define LCD_ADDR            0x27
#define LCD_COLS            16
#define LCD_ROWS            2

// ==================== THAM SỐ THÙNG & CẢM BIẾN ====================
const float BIN_EMPTY_CM       = 30.0;  // Khoảng cách khi thùng trống hoàn toàn
const float BIN_FULL_CM        = 5.0;   // Khoảng cách khi thùng đầy (100%)

const float PERSON_DIST_CM     = 25.0;  // Người cách cảm biến thân thùng <= 25 cm thì mở nắp

// Ngưỡng cảnh báo mặc định & độ trễ (hysteresis)
bool  alertSystemEnabled = true;
bool  buzzerEnabled      = true;

bool  fillRuleEnabled    = true;
int   fullWarnPercent    = 80;

bool  gasRuleEnabled     = true;
int   gasAlertRaw        = 1800;
const int GAS_HYSTERESIS = 150;

bool  tempRuleEnabled    = false;
float tempAlertC         = 45.0f;
const float TEMP_HYSTERESIS = 1.5f;

bool  humRuleEnabled     = false;
float humAlertPct        = 85.0f;
const float HUM_HYSTERESIS = 3.0f;

const int   SERVO_CLOSE_ANGLE  = 0;
const int   SERVO_OPEN_ANGLE   = 90;
const unsigned long LID_OPEN_DURATION_MS = 10000;

// Chu kỳ lấy mẫu cục bộ, gửi metrics trung bình (15s) & gửi state tức thời (5s)
const unsigned long LOCAL_SENSOR_INTERVAL_MS = 1000;
const unsigned long METRICS_INTERVAL_MS      = 15000;
const unsigned long STATE_INTERVAL_MS        = 5000;
const unsigned long MQTT_RECONNECT_MS        = 5000;

// ==================== CẤU HÌNH WI-FI & MQTT ====================
const char* WIFI_SSID      = "Wokwi-GUEST";
const char* WIFI_PASSWORD  = "";
const char* MQTT_BROKER    = "YOUR_NGROK_HOST";
const int   MQTT_PORT      = 12345;
const char* MQTT_CLIENT_ID = "smart_publisher";

// Topic MQTT tách biệt cho số liệu trung bình và trạng thái tức thời
const char* TOPIC_TELEMETRY_METRICS = "smartbin/telemetry/metrics";
const char* TOPIC_TELEMETRY_STATE   = "smartbin/telemetry/state";
const char* TOPIC_CMD_LID           = "smartbin/cmd/lid";
const char* TOPIC_CMD_BUZZER        = "smartbin/cmd/buzzer";
const char* TOPIC_CMD_ALERT_CONFIG  = "smartbin/cmd/alert_config";

// ==================== ĐỐI TƯỢNG & BIẾN TRẠNG THÁI ====================
DHT dht(DHT22_PIN, DHT_TYPE);
LiquidCrystal_I2C lcd(LCD_ADDR, LCD_COLS, LCD_ROWS);
Servo lidServo;
WiFiClient espClient;
PubSubClient mqttClient(espClient);

float temperatureC = 0.0;
float humidityPct  = 0.0;
float lidDistCm    = 0.0;
float bodyDistCm   = 999.0;
int   fillPercent  = 0;
int   gasRaw       = 0;

// Biến cộng dồn tính trung bình trong chu kỳ METRICS_INTERVAL_MS (15s)
double       tempSum      = 0.0;
unsigned int tempSamples  = 0;
double       humSum       = 0.0;
unsigned int humSamples   = 0;
long         fillSum      = 0;
unsigned int fillSamples  = 0;
long         gasSum       = 0;
unsigned int gasSamples   = 0;

bool personDetected = false;
bool gasAlert       = false;
bool fullAlert      = false;
bool tempAlert      = false;
bool humAlert       = false;
bool anyAlertActive = false;

bool lidIsOpen      = false;
bool autoLidMode    = true;

unsigned long lidCloseAtMs    = 0;
unsigned long lastLocalReadMs = 0;
unsigned long lastMetricsMs   = 0;
unsigned long lastStateMs     = 0;
unsigned long lastMqttRetryMs = 0;
unsigned long lastLcdUpdateMs = 0;
int lastButtonState           = HIGH;

// ==================== HÀM ĐÁNH GIÁ CẢNH BÁO ====================
void evaluateAlerts() {
  if (!alertSystemEnabled) {
    fullAlert = false;
    gasAlert = false;
    tempAlert = false;
    humAlert = false;
    anyAlertActive = false;
    return;
  }

  // 1. Mức thùng đầy
  if (fillRuleEnabled) {
    if (!fullAlert && fillPercent >= fullWarnPercent) {
      fullAlert = true;
    } else if (fullAlert && fillPercent < fullWarnPercent) {
      fullAlert = false;
    }
  } else {
    fullAlert = false;
  }

  // 2. Khí gas
  if (gasRuleEnabled) {
    if (!gasAlert && gasRaw >= gasAlertRaw) {
      gasAlert = true;
    } else if (gasAlert && gasRaw <= (gasAlertRaw - GAS_HYSTERESIS)) {
      gasAlert = false;
    }
  } else {
    gasAlert = false;
  }

  // 3. Nhiệt độ
  if (tempRuleEnabled && !isnan(temperatureC) && temperatureC >= 0) {
    if (!tempAlert && temperatureC >= tempAlertC) {
      tempAlert = true;
    } else if (tempAlert && temperatureC <= (tempAlertC - TEMP_HYSTERESIS)) {
      tempAlert = false;
    }
  } else {
    tempAlert = false;
  }

  // 4. Độ ẩm
  if (humRuleEnabled && !isnan(humidityPct) && humidityPct >= 0) {
    if (!humAlert && humidityPct >= humAlertPct) {
      humAlert = true;
    } else if (humAlert && humidityPct <= (humAlertPct - HUM_HYSTERESIS)) {
      humAlert = false;
    }
  } else {
    humAlert = false;
  }

  // Thỏa 1 trong 4 điều kiện = ALERT
  anyAlertActive = fullAlert || gasAlert || tempAlert || humAlert;
}

// ==================== HÀM TÍNH TRUNG BÌNH CỬA SỔ METRICS ====================
void resetMetricsWindow() {
  tempSum = 0.0;
  tempSamples = 0;
  humSum = 0.0;
  humSamples = 0;
  fillSum = 0;
  fillSamples = 0;
  gasSum = 0;
  gasSamples = 0;
}

void recordMetricsSample(float t, bool tValid, float h, bool hValid, int fillVal, int gasVal) {
  if (tValid && !isnan(t)) {
    tempSum += t;
    tempSamples++;
  }
  if (hValid && !isnan(h)) {
    humSum += h;
    humSamples++;
  }
  fillSum += fillVal;
  fillSamples++;
  gasSum += gasVal;
  gasSamples++;
}

// ==================== HÀM ĐỌC CẢM BIẾN ====================
float readUltrasonicCm(int trigPin, int echoPin) {
  digitalWrite(trigPin, LOW);
  delayMicroseconds(2);
  digitalWrite(trigPin, HIGH);
  delayMicroseconds(10);
  digitalWrite(trigPin, LOW);

  long durationUs = pulseIn(echoPin, HIGH, 30000); // Timeout 30ms (~5m)
  if (durationUs <= 0) {
    return -1.0;
  }
  return (durationUs * 0.0343f) / 2.0f;
}

int calculateFillPercent(float distCm) {
  if (distCm < 0) return fillPercent;
  if (distCm >= BIN_EMPTY_CM) return 0;
  if (distCm <= BIN_FULL_CM) return 100;
  float ratio = (BIN_EMPTY_CM - distCm) / (BIN_EMPTY_CM - BIN_FULL_CM);
  return (int)round(ratio * 100.0f);
}

int readMq2Filtered(int pin, uint8_t samples = 5) {
  long sum = 0;
  for (uint8_t i = 0; i < samples; i++) {
    sum += analogRead(pin);
    delayMicroseconds(200);
  }
  return (int)(sum / samples);
}

// ==================== HÀM ĐIỀU KHIỂN NẮP (SERVO) ====================
void openLidFor(unsigned long durationMs) {
  lidServo.write(SERVO_OPEN_ANGLE);
  lidIsOpen = true;
  lidCloseAtMs = millis() + durationMs;
}

void closeLidNow() {
  lidServo.write(SERVO_CLOSE_ANGLE);
  lidIsOpen = false;
}

void updateLidState() {
  if (autoLidMode && personDetected && bodyDistCm > 0 && bodyDistCm <= PERSON_DIST_CM) {
    openLidFor(2000);
  }

  if (lidIsOpen && millis() >= lidCloseAtMs) {
    if (autoLidMode && bodyDistCm > 0 && bodyDistCm <= PERSON_DIST_CM) {
      lidCloseAtMs = millis() + LID_OPEN_DURATION_MS;
    } else {
      closeLidNow();
    }
  }
}

void handlePushButton() {
  int reading = digitalRead(BUTTON_PIN);
  if (reading == LOW && lastButtonState == HIGH) {
    delay(30);
    if (digitalRead(BUTTON_PIN) == LOW) {
      openLidFor(LID_OPEN_DURATION_MS);
    }
  }
  lastButtonState = reading;
}

// ==================== HÀM CẢNH BÁO LED & BUZZER ====================
void updateIndicators() {
  // Nếu Alert đang OFF -> không bật đèn nào cả và tắt còi
  if (!alertSystemEnabled) {
    digitalWrite(RED_LED_PIN, LOW);
    digitalWrite(GREEN_LED_PIN, LOW);
    noTone(BUZZER);
    return;
  }

  // Khi Alert ON: ALERT -> LED đỏ, OK -> LED xanh
  digitalWrite(RED_LED_PIN, anyAlertActive ? HIGH : LOW);
  digitalWrite(GREEN_LED_PIN, anyAlertActive ? LOW : HIGH);

  // Chỉ phát chuông khi đang có cảnh báo và toggle tắt/mở chuông đang bật
  if (anyAlertActive && buzzerEnabled) {
    tone(BUZZER, gasAlert ? 2000 : 1200);
  } else {
    noTone(BUZZER);
  }
}

// ==================== HÀM HIỂN THỊ LCD 16x2 GỌN ====================
void printLcdLine(uint8_t row, const char* text) {
  char buf[LCD_COLS + 1];
  snprintf(buf, sizeof(buf), "%-16.16s", text);
  lcd.setCursor(0, row);
  lcd.print(buf);
}

void updateLcd() {
  if (millis() - lastLcdUpdateMs < 500) return;
  lastLcdUpdateMs = millis();

  if (alertSystemEnabled && gasAlert) {
    printLcdLine(0, "CANH BAO KHI GAS");
    printLcdLine(1, "KIEM TRA NGAY!");
    return;
  }

  if (alertSystemEnabled && fullAlert && fillPercent >= 100) {
    printLcdLine(0, "THUNG DA DAY 100%");
    printLcdLine(1, "VUI LONG DO RAC");
    return;
  }

  if (alertSystemEnabled && fullAlert) {
    char line1[17];
    snprintf(line1, sizeof(line1), "DO DAY: %d%%", fillPercent);
    printLcdLine(0, "CANH BAO GAN DAY");
    printLcdLine(1, line1);
    return;
  }

  if (alertSystemEnabled && anyAlertActive) {
    printLcdLine(0, "CANH BAO MOI TRG");
    printLcdLine(1, "DO AM & NHIET DO");
    return;
  }

  printLcdLine(0, alertSystemEnabled ? "TRANG THAI: TOT" : "ALERT: OFF");
  printLcdLine(1, lidIsOpen ? "NAP DANG MO" : "SAN SANG SU DUNG");
}

// ==================== HÀM ĐỌC TẤT CẢ CẢM BIẾN ====================
void readAllSensors() {
  float h = dht.readHumidity();
  float t = dht.readTemperature();
  bool hValid = !isnan(h);
  bool tValid = !isnan(t);
  if (hValid) humidityPct = h;
  if (tValid) temperatureC = t;

  float dLid = readUltrasonicCm(LID_SR04_TRIG_PIN, LID_SR04_ECHO_PIN);
  if (dLid > 0) {
    lidDistCm = dLid;
    fillPercent = calculateFillPercent(lidDistCm);
  }

  float dBody = readUltrasonicCm(BODY_SR04_TRIG_PIN, BODY_SR04_ECHO_PIN);
  if (dBody > 0) {
    bodyDistCm = dBody;
    personDetected = (bodyDistCm <= PERSON_DIST_CM);
  } else {
    personDetected = false;
  }

  gasRaw = readMq2Filtered(MQ2_PIN, 5);
  evaluateAlerts();

  recordMetricsSample(t, tValid, h, hValid, fillPercent, gasRaw);
}

// ==================== PARSE CẤU HÌNH ALERT TỪ MQTT ====================
bool extractBoolKey(const String& src, const char* key, bool fallback) {
  String pat = String("\"") + key + "\"";
  int idx = src.indexOf(pat);
  if (idx < 0) return fallback;
  int colon = src.indexOf(':', idx + pat.length());
  if (colon < 0) return fallback;
  String rest = src.substring(colon + 1);
  rest.trim();
  if (rest.startsWith("true")) return true;
  if (rest.startsWith("false")) return false;
  return fallback;
}

int extractIntKey(const String& src, const char* key, int fallback) {
  String pat = String("\"") + key + "\"";
  int idx = src.indexOf(pat);
  if (idx < 0) return fallback;
  int colon = src.indexOf(':', idx + pat.length());
  if (colon < 0) return fallback;
  String rest = src.substring(colon + 1);
  rest.trim();
  return rest.toInt();
}

float extractFloatKey(const String& src, const char* key, float fallback) {
  String pat = String("\"") + key + "\"";
  int idx = src.indexOf(pat);
  if (idx < 0) return fallback;
  int colon = src.indexOf(':', idx + pat.length());
  if (colon < 0) return fallback;
  String rest = src.substring(colon + 1);
  rest.trim();
  return rest.toFloat();
}

void applyAlertConfigJson(const String& jsonStr) {
  alertSystemEnabled = extractBoolKey(jsonStr, "alertEnabled", alertSystemEnabled);
  buzzerEnabled      = extractBoolKey(jsonStr, "buzzerEnabled", buzzerEnabled);

  int fillIdx = jsonStr.indexOf("\"fill\"");
  if (fillIdx >= 0) {
    String sub = jsonStr.substring(fillIdx);
    fillRuleEnabled = extractBoolKey(sub, "enabled", fillRuleEnabled);
    fullWarnPercent = extractIntKey(sub, "threshold", fullWarnPercent);
  }

  int gasIdx = jsonStr.indexOf("\"gas\"");
  if (gasIdx >= 0) {
    String sub = jsonStr.substring(gasIdx);
    gasRuleEnabled = extractBoolKey(sub, "enabled", gasRuleEnabled);
    gasAlertRaw    = extractIntKey(sub, "threshold", gasAlertRaw);
  }

  int tempIdx = jsonStr.indexOf("\"temp\"");
  if (tempIdx >= 0) {
    String sub = jsonStr.substring(tempIdx);
    tempRuleEnabled = extractBoolKey(sub, "enabled", tempRuleEnabled);
    tempAlertC      = extractFloatKey(sub, "threshold", tempAlertC);
  }

  int humIdx = jsonStr.indexOf("\"hum\"");
  if (humIdx >= 0) {
    String sub = jsonStr.substring(humIdx);
    humRuleEnabled = extractBoolKey(sub, "enabled", humRuleEnabled);
    humAlertPct    = extractFloatKey(sub, "threshold", humAlertPct);
  }

  evaluateAlerts();
  updateIndicators();
}

// ==================== MQTT CALLBACK & PUBLISH ====================
void mqttCallback(char* topic, byte* payload, unsigned int length) {
  String msg;
  for (unsigned int i = 0; i < length; i++) {
    msg += (char)payload[i];
  }
  msg.trim();

  String topicStr(topic);
  if (topicStr == TOPIC_CMD_LID) {
    if (msg.equalsIgnoreCase("OPEN")) {
      openLidFor(LID_OPEN_DURATION_MS);
    } else if (msg.equalsIgnoreCase("CLOSE")) {
      closeLidNow();
    } else if (msg.equalsIgnoreCase("AUTO_ON")) {
      autoLidMode = true;
    } else if (msg.equalsIgnoreCase("AUTO_OFF")) {
      autoLidMode = false;
    }
  } else if (topicStr == TOPIC_CMD_BUZZER) {
    if (msg.equalsIgnoreCase("ON")) {
      buzzerEnabled = true;
    } else if (msg.equalsIgnoreCase("OFF")) {
      buzzerEnabled = false;
    }
    updateIndicators();
  } else if (topicStr == TOPIC_CMD_ALERT_CONFIG) {
    applyAlertConfigJson(msg);
  }
}

void ensureMqttConnected() {
  if (WiFi.status() != WL_CONNECTED) return;
  if (mqttClient.connected()) return;

  if (millis() - lastMqttRetryMs < MQTT_RECONNECT_MS) return;
  lastMqttRetryMs = millis();

  if (mqttClient.connect(MQTT_CLIENT_ID)) {
    mqttClient.subscribe(TOPIC_CMD_LID);
    mqttClient.subscribe(TOPIC_CMD_BUZZER);
    mqttClient.subscribe(TOPIC_CMD_ALERT_CONFIG);
  }
}

void publishMetricsTelemetry() {
  if (!mqttClient.connected()) return;

  float avgTemp = (tempSamples > 0) ? (float)(tempSum / tempSamples) : (isnan(temperatureC) ? -1.0f : temperatureC);
  float avgHum  = (humSamples > 0)  ? (float)(humSum / humSamples)   : (isnan(humidityPct) ? -1.0f : humidityPct);
  int   avgFill = (fillSamples > 0) ? (int)round((double)fillSum / fillSamples) : fillPercent;
  float avgGas  = (gasSamples > 0)  ? (float)(gasSum / gasSamples)   : (float)gasRaw;

  char payload[160];
  snprintf(
    payload,
    sizeof(payload),
    "{\"temp\":%.1f,\"hum\":%.1f,\"fill\":%d,\"gas\":%.1f}",
    avgTemp,
    avgHum,
    avgFill,
    avgGas
  );

  if (mqttClient.publish(TOPIC_TELEMETRY_METRICS, payload)) {
    resetMetricsWindow();
  }
}

void publishStateTelemetry() {
  if (!mqttClient.connected()) return;

  char payload[96];
  snprintf(
    payload,
    sizeof(payload),
    "{\"person\":%s,\"lid\":%s}",
    personDetected ? "true" : "false",
    lidIsOpen ? "true" : "false"
  );

  mqttClient.publish(TOPIC_TELEMETRY_STATE, payload);
}

// ==================== SETUP & LOOP ====================
void setup() {
  Serial.begin(115200);

  pinMode(LID_SR04_TRIG_PIN, OUTPUT);
  pinMode(LID_SR04_ECHO_PIN, INPUT);
  pinMode(BODY_SR04_TRIG_PIN, OUTPUT);
  pinMode(BODY_SR04_ECHO_PIN, INPUT);
  pinMode(MQ2_PIN, INPUT);
  pinMode(BUTTON_PIN, INPUT_PULLUP); // Dùng INPUT_PULLUP nội bộ cho GPIO 18

  analogReadResolution(12);                     // Đảm bảo độ phân giải ADC 12-bit (0 - 4095)
  analogSetPinAttenuation(MQ2_PIN, ADC_11db);   // Dải đo đầy đủ ~0 - 3.3V

  pinMode(RED_LED_PIN, OUTPUT);
  pinMode(GREEN_LED_PIN, OUTPUT);
  pinMode(BUZZER, OUTPUT);

  Wire.begin(LCD_SDA, LCD_SCL);
  lcd.init();
  lcd.backlight();
  printLcdLine(0, "Smart Waste Bin");
  printLcdLine(1, "Initializing...");

  lidServo.attach(SERVO_PIN);
  closeLidNow();

  dht.begin();

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD, 6);
  mqttClient.setServer(MQTT_BROKER, MQTT_PORT);
  mqttClient.setCallback(mqttCallback);

  readAllSensors();
  updateIndicators();
}

void loop() {
  handlePushButton();
  updateLidState();
  updateIndicators();
  updateLcd();

  // Lấy mẫu cảm biến cục bộ mỗi 1000ms
  if (millis() - lastLocalReadMs >= LOCAL_SENSOR_INTERVAL_MS) {
    lastLocalReadMs = millis();
    readAllSensors();
  }

  // Gửi trạng thái đóng/mở nắp & phát hiện người mỗi 5000ms
  if (millis() - lastStateMs >= STATE_INTERVAL_MS) {
    lastStateMs = millis();
    publishStateTelemetry();
  }

  // Gửi giá trị số trung bình mỗi 15000ms (phù hợp nhịp cập nhật ThingSpeak)
  if (millis() - lastMetricsMs >= METRICS_INTERVAL_MS) {
    lastMetricsMs = millis();
    publishMetricsTelemetry();

    Serial.printf(
      "Metrics sent | T:%.1fC | H:%.1f%% | Fill:%d%% | Gas:%.1f | Person:%d | Lid:%s\n",
      temperatureC, humidityPct, fillPercent, (float)gasRaw,
      personDetected ? 1 : 0, lidIsOpen ? "OPEN" : "CLOSE"
    );
  }

  ensureMqttConnected();
  mqttClient.loop();

  delay(10);
}
