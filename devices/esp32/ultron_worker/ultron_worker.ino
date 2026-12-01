/*
 * ultron_worker — the relay board (SuperMini ESP32-S3).
 *
 * Self-contained on purpose: one file, one table, no shared library. It owns the
 * only copy of the command state and drives nine relay inputs. Two centrals
 * write the same ids over the Nordic UART Service:
 *
 *   phone app  ─┐
 *                ├─► state ─► relay table ─► GPIO
 *   XIAO voice ─┘
 *
 * Nothing here knows who sent a command: last writer wins, and every connected
 * peer is told the result.
 *
 * PINS: edit the table below. `pulse_ms` > 0 makes a channel momentary; `group`
 * > 0 makes channels exclusive with each other. All relays are OFF at boot.
 */

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// ─── the wiring: one line per relay ──────────────────────────────────────────
struct Relay {
  const char *id;
  int8_t pin;
  bool active_low;   // most relay boards close on LOW
  uint16_t pulse_ms; // 0 = latched, > 0 = momentary
  uint8_t group;     // 0 = independent, equal groups are exclusive
  uint16_t hold_ms;  // 0 = until cancelled, > 0 = auto-off (blinkers)
};

static const Relay RELAYS[] = {
    {"la", 4, true, 0, 1, 0},
    {"lb", 5, true, 0, 1, 0},
    {"lm", 6, true, 0, 1, 0},
    {"gi", 7, true, 0, 0, 45000},
    {"gd", 8, true, 0, 0, 45000},
    {"lpb", 9, true, 0, 2, 0},
    {"lpa", 10, true, 0, 2, 0},
    {"a", 11, true, 2000, 0, 0},
    {"cc", 12, true, 500, 0, 0},
};
static const int N = sizeof(RELAYS) / sizeof(RELAYS[0]);
static const int NO_INDEX = -1;

// ─── state ───────────────────────────────────────────────────────────────────
static uint32_t off_at[N]; // 0 = open, deadline otherwise
static char activeId[8] = "off";

static int findRelay(const char *id) {
  for (int i = 0; i < N; i++) {
    if (strcmp(RELAYS[i].id, id) == 0) return i;
  }
  return NO_INDEX;
}

static bool isOn(int i) { return off_at[i] != 0; }

static void openAll() {
  for (int i = 0; i < N; i++) off_at[i] = 0;
  strcpy(activeId, "off");
}

static bool anyOn() {
  for (int i = 0; i < N; i++) {
    if (off_at[i] != 0) return true;
  }
  return false;
}

static int gpioLevel(const Relay &r, bool closed) {
  return (closed != r.active_low) ? HIGH : LOW;
}

// ─── BLE: Nordic UART Service ───────────────────────────────────────────────
static const char *SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
static const char *RX_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";
static const char *TX_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E";

static BLECharacteristic *txChar = nullptr;
static BLEAdvertising *advertising = nullptr;
static QueueHandle_t rxQueue = nullptr;
static volatile int clients = 0;
static const int MAX_CLIENTS = 2;

static void updateAdvertising() {
  if (advertising == nullptr) return;
  if (clients >= MAX_CLIENTS) {
    advertising->stop();
  } else {
    advertising->start();
  }
}

class ServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *) override {
    clients++;
    updateAdvertising();
    Serial.print("DBG client connected: ");
    Serial.println(clients);
  }
  void onDisconnect(BLEServer *) override {
    if (clients > 0) clients--;
    updateAdvertising();
    Serial.print("DBG client gone: ");
    Serial.println(clients);
  }
};

class RxCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *c) override {
    String raw = c->getValue().c_str();
    int start = 0;
    for (int i = 0; i <= (int)raw.length(); i++) {
      const bool sep = (i == (int)raw.length()) || raw[i] == '\n' || raw[i] == '\r';
      if (!sep) continue;
      String piece = raw.substring(start, i);
      piece.trim();
      if (piece.length() > 0 && rxQueue != nullptr) {
        char item[8] = {0};
        piece.toCharArray(item, sizeof(item));
        xQueueSend(rxQueue, &item, 0);
      }
      start = i + 1;
    }
  }
};

static void bleBegin() {
  rxQueue = xQueueCreate(8, 8);
  BLEDevice::init("Derbie");
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());

  BLEService *service = server->createService(SERVICE);
  BLECharacteristic *rx = service->createCharacteristic(
      RX_UUID, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  rx->setCallbacks(new RxCallbacks());

  txChar = service->createCharacteristic(TX_UUID, BLECharacteristic::PROPERTY_NOTIFY);
  txChar->addDescriptor(new BLE2902()); // Android needs the CCCD to subscribe
  service->start();

  advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(SERVICE);
  advertising->setScanResponse(true);
  advertising->start();
  Serial.println("DBG ble ready name=Derbie");
}

// ─── applying commands ───────────────────────────────────────────────────────
static void publish();

static void applyCommand(const char *id) {
  const uint32_t now = millis();

  if (strcmp(id, "off") == 0) {
    openAll();
    publish();
    return;
  }

  // cp cancels parqueo: it clears the blinkers and nothing else.
  if (strcmp(id, "cp") == 0) {
    const int gi = findRelay("gi");
    const int gd = findRelay("gd");
    if (gi >= 0) off_at[gi] = 0;
    if (gd >= 0) off_at[gd] = 0;
    strcpy(activeId, "off");
    publish();
    return;
  }

  const int i = findRelay(id);
  if (i < 0) return; // unknown id: ignore, never crash

  const Relay &r = RELAYS[i];

  if (r.pulse_ms > 0) {
    // Momentary: close for a fixed time, never latch.
    off_at[i] = now + r.pulse_ms;
    strcpy(activeId, r.id);
    publish();
    return;
  }

  // Tapping the active channel opens it again (the app's card behaves this way).
  if (isOn(i)) {
    off_at[i] = 0;
    if (strcmp(activeId, r.id) == 0) strcpy(activeId, "off");
    publish();
    return;
  }

  // Exclusivity: close the other channels of the same group.
  if (r.group != 0) {
    for (int j = 0; j < N; j++) {
      if (j != i && RELAYS[j].group == r.group) off_at[j] = 0;
    }
  }

  off_at[i] = (r.hold_ms > 0) ? (now + r.hold_ms) : UINT32_MAX;
  strcpy(activeId, r.id);
  publish();
}

static void publish() {
  bool changed = false;
  for (int i = 0; i < N; i++) {
    if (RELAYS[i].pin < 0) continue;
    const bool closed = isOn(i);
    // Cheap idempotent write: the relay only moves when the state moves.
    digitalWrite(RELAYS[i].pin, gpioLevel(RELAYS[i], closed));
  }

  if (Serial.availableForWrite() >= 64) {
    Serial.print("DBG relays");
    for (int i = 0; i < N; i++) {
      Serial.print(' ');
      Serial.print(RELAYS[i].id);
      Serial.print('=');
      Serial.print(isOn(i) ? 1 : 0);
    }
    Serial.print(" active=");
    Serial.println(activeId);
  }

  if (txChar != nullptr && clients > 0) {
    txChar->setValue(activeId);
    txChar->notify(); // broadcasts to every subscribed peer
  }
  (void)changed;
}

void setup() {
  Serial.begin(115200);
  delay(300);

  for (int i = 0; i < N; i++) {
    if (RELAYS[i].pin < 0) continue;
    digitalWrite(RELAYS[i].pin, gpioLevel(RELAYS[i], false));
    pinMode(RELAYS[i].pin, OUTPUT);
    digitalWrite(RELAYS[i].pin, gpioLevel(RELAYS[i], false));
  }
  openAll();

  bleBegin();
  Serial.print("DBG worker ready relays=");
  Serial.println(N);
}

void loop() {
  char id[8] = {0};
  if (rxQueue != nullptr && xQueueReceive(rxQueue, &id, 0) == pdTRUE) {
    Serial.print("app: cmd ");
    Serial.println(id);
    applyCommand(id);
  }

  // Deadlines: blinkers and pulses open themselves.
  const uint32_t now = millis();
  bool expired = false;
  for (int i = 0; i < N; i++) {
    if (off_at[i] != 0 && off_at[i] != UINT32_MAX &&
        (int32_t)(now - off_at[i]) >= 0) {
      off_at[i] = 0;
      expired = true;
    }
  }
  if (expired) {
    if (!anyOn()) strcpy(activeId, "off");
    publish();
  }

  delay(5);
}
