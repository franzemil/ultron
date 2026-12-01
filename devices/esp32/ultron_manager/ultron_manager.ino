/*
 * ultron_manager — la placa de voz (XIAO ESP32S3 Sense).
 *
 * Escucha "hey ultron", abre la ventana de comando, clasifica el comando y
 * MANDA el id por Bluetooth al tablero de relés. No toca ningún relé y no
 * guarda estado: el worker es el único dueño del estado del coche.
 *
 *   reposo (WAKE_LISTEN)
 *     └─► "hey ultron" aceptado  → suena "Escuchando"
 *           └─► ventana de 5 s   → EVT CMD id=la
 *                 └─► se envía "la" al worker  → suena "Ejecutado"
 *
 * Este archivo es autosuficiente a propósito (un archivo por placa). Solo queda
 * fuera clips.h, que lo genera scripts/gen_feedback_clips.py a partir de los WAV
 * de assets/ y no se edita a mano.
 *
 * Hardware validado 2026-11-20:
 *   micrófono PDM  → I2S0, CLK GPIO42 / DATA GPIO41 (lo lleva la librería)
 *   amplificador   → I2S1, BCLK GPIO3 / LRC GPIO4 / DIN GPIO5, VIN 5 V
 *   MAX98357A, GAIN y SD al aire (9 dB), altavoz 4-8 Ω 3 W.
 *
 * Convención del repo: identificadores y trazas en inglés, comentarios en
 * español. Las líneas "DBG ..." no se traducen porque las parsea `ultron listen`.
 */

#include <Arduino.h>
#include <BLEDevice.h>
#include <BLEClient.h>
#include <BLERemoteCharacteristic.h>
#include <BLERemoteService.h>
#include <BLEScan.h>
#include <UltronVoice.h>

#include <string.h>

#include "driver/i2s_std.h"

#include "clips.h"

UltronVoice voice;

// =============================================================================
// AUDIO — clips fijos por I2S1 (MAX98357A)
// =============================================================================
//
// No hay síntesis de voz ni reserva dinámica: los dos clips viven en flash
// (clips.h) y se envían al amplificador en trozos estáticos de 480 bytes.
//
// El reproductor tiene su propio canal TX de I2S en vez de usar I2SClass:
// UltronVoice::poll() hace una lectura de micrófono de 1600 muestras (~100 ms) y
// una clasificación cada 500 ms, así que al reproductor solo se le atiende entre
// polls. El DMA por defecto de I2SClass son 90 ms, menos que un poll: un clip de
// 441 ms se cortaría. Por eso la cola TX se dimensiona a 240 ms y se alimenta
// como mucho 180 ms por delante de lo audible.

namespace {

constexpr gpio_num_t kPinBclk = GPIO_NUM_3;  // D2 → MAX98357A BCLK
constexpr gpio_num_t kPinLrc = GPIO_NUM_4;   // D3 → MAX98357A LRC
constexpr gpio_num_t kPinDin = GPIO_NUM_5;   // D4 → MAX98357A DIN

constexpr uint32_t kDmaFrameNum = 240;  // 240 tramas = 15 ms a 16 kHz
constexpr uint32_t kDmaDescNum = 16;    // 16 × 15 ms = 240 ms de cola TX
constexpr uint32_t kFeedLeadMs = 180;   // adelanto de alimentación (< cola)
constexpr uint32_t kWriteTimeoutMs = 100;

constexpr uint32_t kSamplesPerMs = ULTRON_CLIP_SAMPLE_RATE / 1000u;
constexpr uint32_t kMaxElapsedMs = 5000;  // cordura ante el wrap de millis()

// Los dos clips fijos: "Escuchando" al despertar, "Ejecutado" al aceptar.
enum FeedbackClip : uint8_t { kFeedbackEscuchando = 0, kFeedbackEjecutado = 1 };

struct ClipInfo {
  const char *name;         // DBG play=<name>
  const int16_t *pcm;       // PCM mono 16 kHz en flash
  uint32_t samples;
  uint32_t duration_ms;
};

const ClipInfo kClips[2] = {
    {"escuchando", ULTRON_CLIP_ESCUCHANDO, ULTRON_CLIP_ESCUCHANDO_SAMPLES,
     ULTRON_CLIP_ESCUCHANDO_MS},
    {"ejecutado", ULTRON_CLIP_EJECUTADO, ULTRON_CLIP_EJECUTADO_SAMPLES,
     ULTRON_CLIP_EJECUTADO_MS},
};

// Presupuesto de duración como contrato de compilación: si alguien regenera un
// WAV más largo, el sketch no compila.
static_assert(ULTRON_CLIP_ESCUCHANDO_SAMPLES / kSamplesPerMs <= 500u,
              "escuchando.wav pasa de 500 ms");
static_assert(ULTRON_CLIP_EJECUTADO_SAMPLES / kSamplesPerMs <= 600u,
              "ejecutado.wav pasa de 600 ms");

i2s_chan_handle_t s_tx = nullptr;  // I2S1: el micrófono PDM es dueño de I2S0

void feedbackService(uint32_t now_ms);  // se define más abajo

int16_t s_chunk[kDmaFrameNum];  // estático: la pila de loop() es pequeña

struct PlayerState {
  bool ready;              // I2S1 inicializado
  bool playing;            // primer byte encolado, cola sin drenar
  const ClipInfo *clip;
  uint32_t start_ms;       // millis() del primer byte
  uint32_t cursor;         // muestras mono entregadas al driver
  uint32_t last_write_ms;  // millis() de la última muestra encolada
};

PlayerState s_player = {};

void logPlay(const char *state, uint32_t now_ms) {
  char buf[64];
  snprintf(buf, sizeof(buf), "DBG play=%s state=%s t_ms=%lu",
           s_player.clip != nullptr ? s_player.clip->name : "?", state,
           (unsigned long)now_ms);
  // Sin Serial.flush(): puede girar 100 ms dentro del bucle de reproducción.
  // Si nadie lee, se descarta la línea en vez de bloquear el anillo TX.
  if (Serial.availableForWrite() >= 64) Serial.println(buf);
}

const ClipInfo *clipInfo(FeedbackClip clip) {
  const uint8_t index = static_cast<uint8_t>(clip);
  if (index >= sizeof(kClips) / sizeof(kClips[0])) return &kClips[0];
  return &kClips[index];
}

bool feedbackBegin() {
  if (s_player.ready) return true;

  i2s_chan_config_t chan_cfg = I2S_CHANNEL_DEFAULT_CONFIG(I2S_NUM_1, I2S_ROLE_MASTER);
  chan_cfg.dma_desc_num = kDmaDescNum;
  chan_cfg.dma_frame_num = kDmaFrameNum;
  chan_cfg.auto_clear_after_cb = true;  // un underrun saca silencio, no un bucle

  if (i2s_new_channel(&chan_cfg, &s_tx, nullptr) != ESP_OK) {
    s_tx = nullptr;
    return false;
  }

  i2s_std_config_t std_cfg = {
      .clk_cfg = I2S_STD_CLK_DEFAULT_CONFIG(ULTRON_CLIP_SAMPLE_RATE),
      // Mono: el S3 manda la misma muestra en los dos slots (tx_mono +
      // tx_chan_equal), así el amplificador en (L+R)/2 suena a nivel completo.
      .slot_cfg =
          I2S_STD_PHILIPS_SLOT_DEFAULT_CONFIG(I2S_DATA_BIT_WIDTH_16BIT, I2S_SLOT_MODE_MONO),
      .gpio_cfg =
          {
              .mclk = I2S_GPIO_UNUSED,
              .bclk = kPinBclk,
              .ws = kPinLrc,
              .dout = kPinDin,
              .din = I2S_GPIO_UNUSED,
              .invert_flags = {.mclk_inv = false, .bclk_inv = false, .ws_inv = false},
          },
  };

  if (i2s_channel_init_std_mode(s_tx, &std_cfg) != ESP_OK) {
    i2s_del_channel(s_tx);
    s_tx = nullptr;
    return false;
  }
  if (i2s_channel_enable(s_tx) != ESP_OK) {
    i2s_channel_disable(s_tx);
    i2s_del_channel(s_tx);
    s_tx = nullptr;
    return false;
  }
  s_player.ready = true;
  return true;
}

void feedbackEnd() {
  if (!s_player.ready || s_tx == nullptr) return;
  s_player.playing = false;
  i2s_channel_disable(s_tx);
  i2s_del_channel(s_tx);
  s_tx = nullptr;
  s_player.ready = false;
}

uint32_t feedbackPlay(FeedbackClip clip, uint32_t now_ms) {
  if (!s_player.ready || s_tx == nullptr) return 0;
  const ClipInfo *info = clipInfo(clip);
  if (info->samples == 0) return 0;

  s_player.playing = true;
  s_player.clip = info;
  s_player.start_ms = now_ms;
  s_player.cursor = 0;
  s_player.last_write_ms = now_ms;
  logPlay("start", now_ms);

  // Primer trozo inmediato: suena en menos de un descriptor de DMA (15 ms).
  feedbackService(now_ms);
  return info->duration_ms;
}

void feedbackService(uint32_t now_ms) {
  if (!s_player.playing || s_player.clip == nullptr || s_tx == nullptr) return;

  // Posición audible + adelanto, recortada a la longitud del clip: al driver
  // nunca se le dan más de kFeedLeadMs de audio, así la última muestra suena en
  // start + duration y el bucle no espera al clip entero.
  uint32_t elapsed = now_ms - s_player.start_ms;
  if (elapsed > kMaxElapsedMs) elapsed = kMaxElapsedMs;
  uint32_t target = elapsed * kSamplesPerMs + kFeedLeadMs * kSamplesPerMs;
  const uint32_t total = s_player.clip->samples;
  if (target > total) target = total;

  while (s_player.cursor < target) {
    uint32_t frames = total - s_player.cursor;
    if (frames > kDmaFrameNum) frames = kDmaFrameNum;
    memcpy(s_chunk, s_player.clip->pcm + s_player.cursor, frames * sizeof(int16_t));
    const size_t want = frames * sizeof(int16_t);
    size_t written = 0;
    const esp_err_t err = i2s_channel_write(s_tx, s_chunk, want, &written, kWriteTimeoutMs);
    if (written == 0) {
      // Timeout del driver sin avanzar: parar limpio (el arranque ya probó el
      // dispositivo, si no habría fallado con SPK_INIT_FAILED).
      logPlay("abort", now_ms);
      s_player.playing = false;
      return;
    }
    s_player.cursor += written / sizeof(int16_t);
    s_player.last_write_ms = now_ms;
    if (err != ESP_OK) break;  // escritura parcial: el cursor reanuda después
  }

  // La última muestra se encoló hace kFeedLeadMs → ya sonó el final.
  if (s_player.cursor >= total &&
      (uint32_t)(now_ms - s_player.last_write_ms) >= kFeedLeadMs) {
    logPlay("end", now_ms);
    s_player.playing = false;
  }
}

bool feedbackPlaying() { return s_player.playing; }

// -----------------------------------------------------------------------------
// BLE — central: busca el worker y le manda los ids
// -----------------------------------------------------------------------------
//
// Esta placa NO anuncia nada: es cliente. Escanea, se conecta al "Derbie" y
// escribe los mismos bytes que escribe el teléfono. Todo corre en su propia
// tarea, porque un escaneo bloqueante dentro del bucle de inferencia costaría
// la palabra de activación.

const char *kService = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E";
const char *kRx = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E";

constexpr size_t kQueueDepth = 1;  // xQueueOverwrite exige profundidad 1
constexpr size_t kIdLen = 8;
constexpr uint32_t kScanSeconds = 3;
constexpr uint32_t kRetryMs = 3000;

BLEClient *g_client = nullptr;
BLERemoteCharacteristic *g_rx = nullptr;
QueueHandle_t g_queue = nullptr;
volatile bool g_up = false;
char g_target[24] = {0};

bool matchesTarget(BLEAdvertisedDevice &dev) {
  const String advertised = dev.getName();
  if (advertised.length() > 0) return advertised == g_target;
  // La respuesta de escaneo puede llegar sin nombre: nos apoyamos en el servicio.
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
    if (!matchesTarget(dev)) continue;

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

void bleTask(void *) {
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
    if (len >= kIdLen - 1) len = kIdLen - 2;  // nunca desbordar el buffer
    id[len] = '\n';
    // Con respuesta: la escritura es el acuse de que el worker lo recibió, y
    // evita que un comando adelante silenciosamente al anterior.
    const bool wrote = g_rx->writeValue((uint8_t *)id, len + 1, true);
    if (!wrote) {
      g_up = false;
      g_rx = nullptr;
      if (Serial.availableForWrite() >= 48) Serial.println("DBG ble write failed");
    }
  }
}

bool bleBegin(const char *target_name) {
  if (g_queue == nullptr) {
    g_queue = xQueueCreate(kQueueDepth, kIdLen);
    if (g_queue == nullptr) return false;
  }
  strncpy(g_target, target_name != nullptr ? target_name : "Derbie", sizeof(g_target) - 1);

  BLEDevice::init("DerbieManager");  // cosmético: nadie se conecta a esta placa
  BaseType_t ok = xTaskCreate(bleTask, "ble_client", 4096, nullptr, 1, nullptr);
  return ok == pdPASS;
}

// Encola un id. Se queda solo el último: si el enlace está caído, al recuperarlo
// interesa el comando más reciente, no la cola de pulsaciones viejas.
void bleSend(const char *id) {
  if (g_queue == nullptr || id == nullptr || id[0] == '\0') return;
  char item[kIdLen] = {0};
  strncpy(item, id, kIdLen - 1);
  xQueueOverwrite(g_queue, &item);
}

void appLog(const char *text) {
  if (Serial.availableForWrite() >= 48) Serial.println(text);
}

// Reproduce un clip y espera a que termine. Durante la espera se sigue
// alimentando el driver y se respeta el ritmo del estado de la librería.
void playBlocking(FeedbackClip clip) {
  if (feedbackPlay(clip, millis()) == 0) return;
  while (feedbackPlaying()) {
    feedbackService(millis());
    delay(1);
  }
}

}  // namespace

// =============================================================================
// PROGRAMA
// =============================================================================

void setup() {
  Serial.begin(115200);
  const uint32_t t0 = millis();
  while (!Serial && (millis() - t0) < 2000) {
    delay(10);
  }

  voice.begin();

  if (!feedbackBegin()) {
    Serial.println("EVT ERROR code=SPK_INIT_FAILED");
    while (true) delay(1000);  // sin altavoz no hay guion: fallar fuerte
  }

  if (!bleBegin("Derbie")) {
    Serial.println("EVT ERROR code=BLE_INIT_FAILED");
  }
}

void loop() {
  UltronVoice::Event ev;
  if (!voice.poll(ev)) return;

  switch (ev.type) {
    case UltronVoice::Type::Wake:
      appLog("app: wake → escuchando");
      playBlocking(kFeedbackEscuchando);
      // El equipo se oyó a sí mismo: descartar ese audio y darle al comando su
      // ventana completa de 5 s a partir de ahora.
      voice.flushCapture();
      voice.restartListeningWindow();
      break;

    case UltronVoice::Type::Command:
      if (ev.id != nullptr) {
        if (Serial.availableForWrite() >= 48) {
          Serial.print("app: command ");
          Serial.println(ev.id);
        }
        bleSend(ev.id);  // encola, nunca bloquea: la radio la lleva su tarea
      }
      playBlocking(kFeedbackEjecutado);
      voice.flushCapture();
      break;

    case UltronVoice::Type::Timeout:
      appLog("app: timeout → idle");
      break;

    case UltronVoice::Type::Error:
      if (Serial.availableForWrite() >= 48) {
        Serial.print("app: error ");
        Serial.println(ev.errorCode != nullptr ? ev.errorCode : "?");
      }
      break;
  }
}
