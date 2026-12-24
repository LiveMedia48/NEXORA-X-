/*
 * NEXORA-X serial JSON reference firmware for Arduino-compatible boards.
 * Install ArduinoJson (6.x/7.x) from the Library Manager.
 *
 * Host configuration:
 * {"id":"arduino-demo","domain":"edge-iot","driver":"serial-json",
 *  "endpoint":"COM4","settings":{"baudrate":115200,"allow_writes":false,"command_allowlist":["set_led"]}}
 *
 * This example only reads A0 and toggles the built-in LED. Replace the
 * command allow-list with device-specific safe operations and interlocks.
 */
#include <ArduinoJson.h>

static const unsigned long SERIAL_BAUD = 115200;
static const int SENSOR_PIN = A0;
static const int LED_PIN = LED_BUILTIN;
static const size_t MAX_LINE = 4096;

void sendResponse(JsonDocument &doc) {
  serializeJson(doc, Serial);
  Serial.println();
}

void setup() {
  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);
  pinMode(SENSOR_PIN, INPUT);
  Serial.begin(SERIAL_BAUD);
}

void loop() {
  static String line;
  while (Serial.available() > 0) {
    const char ch = static_cast<char>(Serial.read());
    if (ch == '\r') continue;
    if (ch == '\n') {
      if (line.length() > 0 && line.length() <= MAX_LINE) {
        StaticJsonDocument<2048> request;
        StaticJsonDocument<2048> response;
        const DeserializationError error = deserializeJson(request, line);
        if (error) {
          response["ok"] = false;
          response["error"] = "invalid_json";
        } else {
          const char *op = request["op"] | "";
          JsonObject payload = request["payload"].as<JsonObject>();
          if (strcmp(op, "health") == 0) {
            response["ok"] = true;
            response["device"] = "arduino-serial-json";
            response["firmware"] = "1.0";
          } else if (strcmp(op, "capabilities") == 0) {
            response["ok"] = true;
            JsonArray operations = response.createNestedArray("operations");
            operations.add("health");
            operations.add("capabilities");
            operations.add("read");
            operations.add("command");
          } else if (strcmp(op, "read") == 0) {
            response["ok"] = true;
            response["analog_a0"] = analogRead(SENSOR_PIN);
            response["led_on"] = digitalRead(LED_PIN) == HIGH;
          } else if (strcmp(op, "command") == 0) {
            const char *command = payload["command"] | "";
            if (strcmp(command, "set_led") == 0 && payload["on"].is<bool>()) {
              const bool on = payload["on"].as<bool>();
              digitalWrite(LED_PIN, on ? HIGH : LOW);
              response["ok"] = true;
              response["led_on"] = on;
            } else {
              response["ok"] = false;
              response["error"] = "command_not_allowlisted";
            }
          } else {
            response["ok"] = false;
            response["error"] = "operation_not_supported";
          }
        }
        sendResponse(response);
      } else {
        StaticJsonDocument<128> response;
        response["ok"] = false;
        response["error"] = "line_too_large";
        sendResponse(response);
      }
      line = "";
    } else if (line.length() < MAX_LINE) {
      line += ch;
    } else {
      line = "";
    }
  }
}
