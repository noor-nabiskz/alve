#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>

const char* ssid = "TOPNET_E9E0";
const char* password = "idqf5jm14z";

const char* mqtt_server = "thingsboard.cloud";
const char* token = "VdQL2pGMWtMIr7ZxF36V";

WiFiClient espClient;
PubSubClient client(espClient);

#define LED_PIN 2

void setup_wifi() {
  delay(10);

  Serial.println();
  Serial.print("Connexion WiFi ");

  WiFi.begin(ssid, password);

  while (WiFi.status() != WL_CONNECTED) {
    delay(500);
    Serial.print(".");
  }

  Serial.println("");
  Serial.println("WiFi connecté");
}

void callback(char* topic, byte* payload, unsigned int length) {

  String message;

  for (int i = 0; i < length; i++) {
    message += (char)payload[i];
  }

  Serial.print("Message reçu: ");
  Serial.println(message);

  StaticJsonDocument<256> doc;
  deserializeJson(doc, message);

  if (doc["method"] == "setValue") {

    bool state = doc["params"];

    digitalWrite(LED_PIN, state ? HIGH : LOW);

    Serial.println(state ? "LED ON" : "LED OFF");
  }
}

void reconnect() {

  while (!client.connected()) {

    Serial.print("Connexion ThingsBoard...");

    if (client.connect("ESP32_Client", token, NULL)) {

      Serial.println("OK");

      client.subscribe("v1/devices/me/rpc/request/+");

    } else {

      Serial.print("Erreur=");
      Serial.print(client.state());
      Serial.println(" Retry...");
      delay(2000);
    }
  }
}

void setup() {

  Serial.begin(115200);

  pinMode(LED_PIN, OUTPUT);
  digitalWrite(LED_PIN, LOW);

  setup_wifi();

  client.setServer(mqtt_server, 1883);
  client.setCallback(callback);
}

void loop() {

  if (!client.connected()) {
    reconnect();
  }

  client.loop();
}