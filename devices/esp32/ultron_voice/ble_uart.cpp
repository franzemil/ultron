/* ble_uart — implementation. See ble_uart.h. */

#include "ble_uart.h"

#include <BLEDevice.h>
#include <BLEServer.h>
#include <BLEUtils.h>
#include <BLE2902.h>

namespace ultron {
namespace ble {
namespace {

const char *kService = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
const char *kRx = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";
const char *kTx = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E";

constexpr size_t kQueueDepth = 8;
constexpr size_t kIdLen = 8;

BLECharacteristic *g_tx = nullptr;
QueueHandle_t g_queue = nullptr;
volatile bool g_connected = false;

void enqueue(const char *id) {
  if (g_queue == nullptr || id == nullptr) return;
  char item[kIdLen] = {0};
  strncpy(item, id, kIdLen - 1);
  /* Never block the BLE task: a lost press is better than a stalled stack. */
  (void)xQueueSend(g_queue, &item, 0);
}

class ServerCallbacks : public BLEServerCallbacks {
  void onConnect(BLEServer *) override { g_connected = true; }
  void onDisconnect(BLEServer *server) override {
    g_connected = false;
    server->startAdvertising(); /* be findable again immediately */
  }
};

class RxCallbacks : public BLECharacteristicCallbacks {
  void onWrite(BLECharacteristic *c) override {
    String raw = c->getValue().c_str();
    /* A packet can carry several commands ("la\nlb\n"). */
    int start = 0;
    for (int i = 0; i <= (int)raw.length(); i++) {
      const bool sep = (i == (int)raw.length()) || raw[i] == '\n' || raw[i] == '\r';
      if (!sep) continue;
      String piece = raw.substring(start, i);
      piece.trim();
      if (piece.length() > 0) enqueue(piece.c_str());
      start = i + 1;
    }
  }
};

}  // namespace

bool begin(const char *name) {
  if (g_queue == nullptr) {
    g_queue = xQueueCreate(kQueueDepth, kIdLen);
    if (g_queue == nullptr) return false;
  }

  BLEDevice::init(name != nullptr ? name : "Herbie");
  BLEServer *server = BLEDevice::createServer();
  if (server == nullptr) return false;
  server->setCallbacks(new ServerCallbacks());

  BLEService *service = server->createService(kService);
  if (service == nullptr) return false;

  BLECharacteristic *rx = service->createCharacteristic(
      kRx, BLECharacteristic::PROPERTY_WRITE | BLECharacteristic::PROPERTY_WRITE_NR);
  rx->setCallbacks(new RxCallbacks());

  g_tx = service->createCharacteristic(kTx, BLECharacteristic::PROPERTY_NOTIFY);
  g_tx->addDescriptor(new BLE2902()); /* Android needs the CCCD to subscribe */

  service->start();

  BLEAdvertising *adv = BLEDevice::getAdvertising();
  adv->addServiceUUID(kService); /* the app filters on the service, not the name */
  adv->setScanResponse(true);
  adv->start();
  return true;
}

bool connected() { return g_connected; }

bool poll(char *out, size_t out_len) {
  if (g_queue == nullptr || out == nullptr || out_len == 0) return false;
  char item[kIdLen] = {0};
  if (xQueueReceive(g_queue, &item, 0) != pdTRUE) return false;
  strncpy(out, item, out_len - 1);
  out[out_len - 1] = '\0';
  return true;
}

void notify(const char *id) {
  if (g_tx == nullptr || !g_connected || id == nullptr) return;
  g_tx->setValue(id);
  g_tx->notify();
}

}  // namespace ble
}  // namespace ultron
