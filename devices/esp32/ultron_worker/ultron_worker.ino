/*
 * ultron_worker — el tablero de relés (ESP32-C3, placa tipo SuperMini).
 *
 * Autosuficiente a propósito: un archivo, una tabla, ninguna librería compartida.
 * Es el único dueño del estado del coche y maneja los nueve relés. Dos centrales
 * le escriben los mismos ids por el Nordic UART Service:
 *
 *   app del teléfono ─┐
 *                      ├─► estado ─► tabla de relés ─► GPIO
 *   XIAO (voz) ───────┘
 *
 * Aquí nadie sabe quién mandó el comando: gana el último y el resultado se
 * notifica a todos los conectados.
 *
 * PINES: cableado real del arnés. Placa típica del C3 SuperMini:
 *   D4=GPIO4  D5=GPIO5  D6=GPIO21  D7=GPIO20  D8=GPIO8  D9=GPIO9  D10=GPIO10
 * Ojo: D8 es el LED de la placa y D9 el botón BOOT; ambos valen como salida,
 * pero el LED parpadea con r4 y pulsar BOOT con r5 activo hace corto.
 * En el C3 siguen prohibidos GPIO 11 (VDD_SPI), 12-17 (flash) y 18/19 (USB).
 *
 * `pulse_ms` > 0 hace el canal momentáneo;
 * `group` > 0 hace que los canales del mismo grupo se excluyan; `hold_ms` > 0
 * lo apaga solo tras ese tiempo. Todos los relés quedan APAGADOS al arrancar.
 *
 * Convención del repo: identificadores y trazas en inglés, comentarios en
 * español. Las líneas "DBG ..." no se traducen porque las lee la herramienta de
 * consola.
 */

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

// =============================================================================
// CABLEADO — una línea por relé
// =============================================================================
struct Relay {
  const char *id;     // id del registro (model/registry.json)
  int8_t pin;         // GPIO del SuperMini; -1 = sin cablear
  bool active_low;    // la mayoría de placas de relé cierran con LOW
  uint16_t pulse_ms;  // 0 = enclavado, > 0 = momentáneo
  uint8_t group;      // 0 = independiente; igual grupo = excluyentes
  uint16_t hold_ms;   // 0 = hasta cancelar, > 0 = se apaga solo
};

static const Relay RELAYS[] = {
    // id     pin  low   pulso grupo hold
    {"la", 4, true, 0, 1, 0},        // r1  D4  (GPIO4)   luz alta
    {"lb", 5, true, 0, 1, 0},        // r3  D5  (GPIO5)   luz baja
    {"lm", 8, true, 0, 1, 0},        // r4  D8  (GPIO8)   luz media  [LED de placa]
    {"gi", 9, true, 0, 0, 45000},    // r5  D9  (GPIO9)   guiñador izq [BOOT]
    {"gd", 10, true, 0, 0, 45000},   // r6  D10 (GPIO10)  guiñador der
    {"lpb", 20, true, 0, 2, 0},      // r7  D7  (GPIO20)  limpia bajo
    {"lpa", 21, true, 0, 2, 0},      // r8  D6  (GPIO21)  limpia alto
    {"a", -1, true, 2000, 0, 0},     // sin relé: r2 llegó con D4 duplicado
    {"cc", -1, true, 500, 0, 0},     // sin relé: no quedan canales libres
};
static const int N = sizeof(RELAYS) / sizeof(RELAYS[0]);

// =============================================================================
// ESTADO — el único del coche
// =============================================================================
static uint32_t off_at[N];          // 0 = abierto; si no, instante de apertura
static char activeId[8] = "off";    // último id aplicado, para notificar

static int findRelay(const char *id) {
  for (int i = 0; i < N; i++) {
    if (strcmp(RELAYS[i].id, id) == 0) return i;
  }
  return -1;
}

static bool isOn(int i) { return off_at[i] != 0; }

static bool anyOn() {
  for (int i = 0; i < N; i++) {
    if (off_at[i] != 0) return true;
  }
  return false;
}

static void openAll() {
  for (int i = 0; i < N; i++) off_at[i] = 0;
  strcpy(activeId, "off");
}

// Nivel lógico frente a nivel de GPIO: la placa de relés invierte.
static int gpioLevel(const Relay &r, bool closed) {
  return (closed != r.active_low) ? HIGH : LOW;
}

// =============================================================================
// BLE — periférico con dos clientes (teléfono y XIAO)
// =============================================================================
static const char *SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
static const char *RX_UUID = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";
static const char *TX_UUID = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E";

static BLECharacteristic *txChar = nullptr;
static BLEAdvertising *advertising = nullptr;
static QueueHandle_t rxQueue = nullptr;
static volatile int clients = 0;
static const int MAX_CLIENTS = 2;

// Solo se anuncia mientras quede hueco: con los dos clientes dentro, el
// periférico deja de ser visible y vuelve a anunciarse al caer uno.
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
    // Un paquete puede traer varios comandos ("la\nlb\n").
    int start = 0;
    for (int i = 0; i <= (int)raw.length(); i++) {
      const bool sep = (i == (int)raw.length()) || raw[i] == '\n' || raw[i] == '\r';
      if (!sep) continue;
      String piece = raw.substring(start, i);
      piece.trim();
      if (piece.length() > 0 && rxQueue != nullptr) {
        char item[8] = {0};
        piece.toCharArray(item, sizeof(item));
        // Nunca bloquear la tarea BLE: si la cola está llena se pierde la
        // pulsación, que es preferible a parar el stack.
        xQueueSend(rxQueue, &item, 0);
      }
      start = i + 1;
    }
  }
};

static void bleBegin() {
  rxQueue = xQueueCreate(8, 8);
  BLEDevice::init("Derbie");  // nombre que buscan el teléfono y el XIAO
  BLEServer *server = BLEDevice::createServer();
  server->setCallbacks(new ServerCallbacks());

  BLEService *service = server->createService(SERVICE);
  BLECharacteristic *rx = service->createCharacteristic(
      RX_UUID, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  rx->setCallbacks(new RxCallbacks());

  txChar = service->createCharacteristic(TX_UUID, BLECharacteristic::PROPERTY_NOTIFY);
  txChar->addDescriptor(new BLE2902());  // Android necesita el CCCD para suscribirse
  service->start();

  advertising = BLEDevice::getAdvertising();
  advertising->addServiceUUID(SERVICE);  // la app filtra por servicio, no por nombre
  advertising->setScanResponse(true);
  advertising->start();
  Serial.println("DBG ble ready name=Derbie");
}

// =============================================================================
// COMANDOS
// =============================================================================

// Escribe los GPIO y notifica el estado. Es idempotente: llamarlo de más no
// mueve ningún relé.
static void publish() {
  for (int i = 0; i < N; i++) {
    if (RELAYS[i].pin < 0) continue;
    digitalWrite(RELAYS[i].pin, gpioLevel(RELAYS[i], isOn(i)));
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
    txChar->notify();  // difunde a todos los suscriptores
  }
}

static void applyCommand(const char *id) {
  const uint32_t now = millis();

  if (strcmp(id, "off") == 0) {
    openAll();
    publish();
    return;
  }

  // cp cancela el parqueo: apaga los guiñadores y nada más.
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
  if (i < 0) return;  // id desconocido: ignorar, nunca reventar

  const Relay &r = RELAYS[i];

  // Momentáneo: cierra un tiempo fijo y nunca queda enclavado.
  if (r.pulse_ms > 0) {
    off_at[i] = now + r.pulse_ms;
    strcpy(activeId, r.id);
    publish();
    return;
  }

  // Tocar el canal activo lo apaga (la tarjeta de la app hace lo mismo).
  if (isOn(i)) {
    off_at[i] = 0;
    if (strcmp(activeId, r.id) == 0) strcpy(activeId, "off");
    publish();
    return;
  }

  // Exclusividad: apaga los demás canales del mismo grupo.
  if (r.group != 0) {
    for (int j = 0; j < N; j++) {
      if (j != i && RELAYS[j].group == r.group) off_at[j] = 0;
    }
  }

  off_at[i] = (r.hold_ms > 0) ? (now + r.hold_ms) : UINT32_MAX;
  strcpy(activeId, r.id);
  publish();
}

// =============================================================================
// PROGRAMA
// =============================================================================

void setup() {
  Serial.begin(115200);
  delay(300);

  // NFR-009: primero el nivel inactivo, después OUTPUT. Al revés, el relé
  // cerraría un instante en cada reset.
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

  // Vencimientos: guiñadores de 45 s y pulsos se abren solos.
  const uint32_t now = millis();
  bool expired = false;
  for (int i = 0; i < N; i++) {
    // La resta con signo sobrevive al wrap de millis() a los 49 días.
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
