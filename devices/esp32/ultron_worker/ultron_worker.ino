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
 * PINES: los relés van al lado izquierdo de la placa, de arriba abajo, y en
 * ESTE módulo esa columna es GPIO 5,6,7,8,9,10,20,21 — no 2..9 y tampoco las
 * etiquetas D. Se comprobó dos veces: GPIO5 mueve r1 y GPIO8 mueve r4.
 * Ojo: GPIO 8 es el LED de la placa y GPIO 9 el botón BOOT; valen como salida,
 * pero el LED parpadea con r7 y pulsar BOOT con r8 activo hace corto.
 * Prohibidos en el C3: GPIO 11 (VDD_SPI), 12-17 (flash) y 18/19 (USB).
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
    {"la", 5, true, 0, 1, 0},        // r1  GPIO5    luz alta
    {"lb", 6, true, 0, 1, 0},        // r2  GPIO6    luz baja
    {"lm", 7, true, 0, 1, 0},        // r3  GPIO7    luz media
    {"gi", 8, true, 0, 0, 45000},    // r4  GPIO8    guiñador izq  [LED de placa]
    {"gd", 9, true, 0, 0, 45000},    // r5  GPIO9    guiñador der  [BOOT]
    {"lpb", 10, true, 0, 2, 0},      // r6  GPIO10   limpia bajo
    {"lpa", 20, true, 0, 2, 0},      // r7  GPIO20   limpia alto
    {"a", 21, true, 2000, 0, 0},     // r8  GPIO21   arranque, pulso 2 s
    {"cc", -1, true, 500, 0, 0},     // sin relé: solo hay 8 canales
};
static const int N = sizeof(RELAYS) / sizeof(RELAYS[0]);

// Índices con nombre: si alguien reordena la tabla, esto lo delata al compilar.
enum Idx { LA = 0, LB, LM, GI, GD, LPB, LPA, A, CC };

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

// Recalcula qué id se anuncia. Sin esto, cuando vence un temporizador el board
// seguía notificando el id viejo ("gd" 45 s después de mandarlo).
static void refreshActive() {
  const int a = findRelay(activeId);
  if (a >= 0 && isOn(a)) return;  // el anunciado sigue encendido
  for (int i = 0; i < N; i++) {
    if (isOn(i)) {
      strcpy(activeId, RELAYS[i].id);
      return;
    }
  }
  strcpy(activeId, "off");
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

// ── familias ────────────────────────────────────────────────────────────────
// Luces y motor enclavan y se excluyen dentro del grupo; los guiñadores
// enclavan con vencimiento; arranque y cierre son pulsos. Una función por
// comando para que el despacho no esconda la semántica del registro.

// Enclavado con exclusividad por grupo; volver a tocar el mismo lo apaga.
static void toggleLatch(int idx) {
  if (isOn(idx)) {
    off_at[idx] = 0;
    refreshActive();            // se apagó: anunciar lo que siga encendido
  } else {
    const uint8_t g = RELAYS[idx].group;
    if (g != 0) {
      for (int i = 0; i < N; i++) {
        if (i != idx && RELAYS[i].group == g) off_at[i] = 0;
      }
    }
    off_at[idx] = UINT32_MAX;   // enclavado: no vence
    strcpy(activeId, RELAYS[idx].id);  // el último comando es el que se anuncia
  }
  publish();
}

// Guiñador: enclava y se apaga solo tras hold_ms (45 s en la tabla).
static void toggleBlinker(int idx) {
  if (isOn(idx)) {
    off_at[idx] = 0;
    refreshActive();
  } else {
    off_at[idx] = millis() + RELAYS[idx].hold_ms;
    strcpy(activeId, RELAYS[idx].id);
  }
  publish();
}

// Pulso: cierra un rato y abre solo. Se anuncia, pero nunca queda enclavado.
static void pulseChannel(int idx) {
  off_at[idx] = millis() + RELAYS[idx].pulse_ms;
  strcpy(activeId, RELAYS[idx].id);
  publish();
}

static void all_off() {
  openAll();
  publish();
}

// ── un comando, una función ─────────────────────────────────────────────────
static void toggle_la()  { toggleLatch(LA); }   // r1 GPIO2
static void toggle_lb()  { toggleLatch(LB); }   // r2 GPIO3
static void toggle_lm()  { toggleLatch(LM); }   // r3 GPIO4
static void toggle_gi()  { toggleBlinker(GI); } // r4 GPIO5, 45 s
static void toggle_gd()  { toggleBlinker(GD); } // r5 GPIO6, 45 s
static void toggle_lpb() { toggleLatch(LPB); }  // r6 GPIO7
static void toggle_lpa() { toggleLatch(LPA); }  // r7 GPIO8
static void pulse_a()    { pulseChannel(A); }   // r8 GPIO9, 2 s
static void pulse_cc()   { pulseChannel(CC); }  // sin relé asignado

// cp cancela el parqueo: apaga los guiñadores y nada más. Las luces siguen,
// así que se recalcula lo anunciado en vez de forzar "off".
static void cancel_cp() {
  off_at[GI] = 0;
  off_at[GD] = 0;
  refreshActive();
  publish();
}

// ── despacho ────────────────────────────────────────────────────────────────
static void applyCommand(const char *id) {
  if (strcmp(id, "la") == 0)  { toggle_la();  return; }
  if (strcmp(id, "lb") == 0)  { toggle_lb();  return; }
  if (strcmp(id, "lm") == 0)  { toggle_lm();  return; }
  if (strcmp(id, "gi") == 0)  { toggle_gi();  return; }
  if (strcmp(id, "gd") == 0)  { toggle_gd();  return; }
  if (strcmp(id, "lpb") == 0) { toggle_lpb(); return; }
  if (strcmp(id, "lpa") == 0) { toggle_lpa(); return; }
  if (strcmp(id, "a") == 0)   { pulse_a();    return; }
  if (strcmp(id, "cc") == 0)  { pulse_cc();   return; }
  if (strcmp(id, "cp") == 0)  { cancel_cp();  return; }
  if (strcmp(id, "off") == 0) { all_off();    return; }
  // id desconocido: ignorar, nunca reventar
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
    refreshActive();
    publish();
  }

  delay(5);
}
