/* ble_client — implementation. See ble_client.h. */

#include "ble_client.h"

#include <BLEDevice.h>
#include <BLEClient.h>
#include <BLERemoteCharacteristic.h>
#include <BLERemoteService.h>
#include <BLEScan.h>

namespace ultron {
namespace blec {
namespace {

const char *kService = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
const char *kRx = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";

constexpr size_t kQueueDepth = 1; /* xQueueOverwrite needs depth 1 */
constexpr size_t kIdLen = 8;
constexpr uint32_t kScanSeconds = 3;
constexpr uint32_t kRetryMs = 3000;

BLEClient *g_client = nullptr;
BLERemoteCharacteristic *g_rx = nullptr;
QueueHandle_t g_queue = nullptr;
volatile bool g_up = false;
char g_target[24] = {0};

bool matches(BLEAdvertisedDevice &dev) {
  const String advertised = dev.getName();
  if (advertised.length() > 0) {
    return advertised == g_target;
  }
  /* A scan response can arrive without the name; fall back to the service. */
  return dev.haveServiceUUID() && dev.isAdvertisingService(BLEUUID(kService));
}

bool connectOnce() {
  BLEScan *scan = BLEDevice::getScan();
  scan->setActiveScan(true);
  BLEScanResults *results = scan->start(kScanSeconds, false);
  if (results == nullptr) return false;

  bool ok = false;
  for (int i = 0; i < results->getCount() && !ok; i++) {
    BLEAdvertisedDevice dev = results->getDevice(i);
    if (!matches(dev)) continue;

    if (g_client == nullptr) g_client = BLEDevice::createClient();
    if (g_client == nullptr) return false;

    if (!g_client->connect(&dev)) continue;

    BLERemoteService *svc = g_client->getService(BLEUUID(kService));
    if (svc == nullptr) {
      g_client->disconnect();
      continue;
    }
    g_rx = svc->getCharacteristic(BLEUUID(kRx));
    if (g_rx == nullptr) {
      g_client->disconnect();
      continue;
    }
    ok = true;
  }
  scan->clearResults();
  return ok;
}

void task(void *) {
  for (;;) {
    if (!g_up) {
      if (connectOnce()) {
        g_up = true;
        if (Serial.availableForWrite() >= 32) Serial.println("DBG ble link up");
      } else {
        vTaskDelay(pdMS_TO_TICKS(kRetryMs));
      }
      continue;
    }

    if (g_client == nullptr || !g_client->isConnected()) {
      g_up = false;
      g_rx = nullptr;
      if (Serial.availableForWrite() >= 32) Serial.println("DBG ble link lost");
      continue;
    }

    char id[kIdLen] = {0};
    if (xQueueReceive(g_queue, &id, pdMS_TO_TICKS(100)) != pdTRUE) continue;

    size_t len = strlen(id);
    id[len] = '\n';
    /* With response: the write is the acknowledgement that the relay board
     * heard us, and it keeps one command from silently outrunning another. */
    const bool wrote = g_rx->writeValue((uint8_t *)id, len + 1, true);
    if (!wrote) {
      g_up = false;
      g_rx = nullptr;
      if (Serial.availableForWrite() >= 48) Serial.println("DBG ble write failed");
    }
  }
}

}  // namespace

bool begin(const char *target_name) {
  if (g_queue == nullptr) {
    g_queue = xQueueCreate(kQueueDepth, kIdLen);
    if (g_queue == nullptr) return false;
  }
  strncpy(g_target, target_name != nullptr ? target_name : "SuperMini", sizeof(g_target) - 1);

  BLEDevice::init("DerbieManager"); /* cosmetic: nothing connects to us */
  BaseType_t ok = xTaskCreate(task, "ble_client", 4096, nullptr, 1, nullptr);
  return ok == pdPASS;
}

bool connected() { return g_up; }

void send(const char *id) {
  if (g_queue == nullptr || id == nullptr || id[0] == '\0') return;
  char item[kIdLen] = {0};
  strncpy(item, id, kIdLen - 1);
  /* Overwrite an unsent command rather than queueing behind it. */
  xQueueOverwrite(g_queue, &item);
}

}  // namespace blec
}  // namespace ultron
