/*
 * ultron_voice — v1 offline schedule + the Herbie Bluetooth panel (spec 007).
 *
 *   idle (WAKE_LISTEN)
 *     → "hey ultron" accepted
 *     → play "Escuchando"
 *     → 5 s command window (luz alta / luz baja)
 *     → play "Ejecutado"
 *     → back to idle
 *
 * Two writers, one state: the voice pipeline emits EVT CMD, the phone writes an
 * id over the Nordic UART Service. Both go through ultron_cmdstate, so the
 * exclusivity rules and the panel's view of the car cannot diverge.
 *
 * The UltronVoice library owns capture, MFCC/logmel, TFLM and the wake/command
 * state machine. This sketch owns the audio clips, the command state, the BLE
 * transport and (later) the relay pins. It never touches the microphone or the
 * model.
 *
 * Speaker (hardware-validated 2026-11-20): MAX98357A on I2S1,
 * BCLK D2/GPIO3, LRC D3/GPIO4, DIN D4/GPIO5, amp VIN on 5 V VBUS.
 */

#include <Arduino.h>

#include <UltronVoice.h>

#include "ble_uart.h"
#include "feedback.h"
#include "ultron_cmdstate.h"

UltronVoice voice;

namespace {

/* Relay map — every channel unassigned until the harness is chosen. -1 means
 * "log only", so the state contract is complete and testable before any pin
 * exists. Fill these in and the actuation is live. */
struct PinMap {
  int8_t la, lb, lm, gd, gi, p, lpb, lpa;
};
constexpr PinMap kPins = {-1, -1, -1, -1, -1, -1, -1, -1};

ultron_cmdstate g_state;
uint32_t g_last_tick_ms = 0;
bool g_last_connected = false;

void appLog(const char *text) {
  if (Serial.availableForWrite() >= 48) Serial.println(text);
}

int8_t pin_for(ultron_channel ch) {
  switch (ch) {
    case ULTRON_CH_LA: return kPins.la;
    case ULTRON_CH_LB: return kPins.lb;
    case ULTRON_CH_LM: return kPins.lm;
    case ULTRON_CH_GD: return kPins.gd;
    case ULTRON_CH_GI: return kPins.gi;
    case ULTRON_CH_P: return kPins.p;
    case ULTRON_CH_LPB: return kPins.lpb;
    case ULTRON_CH_LPA: return kPins.lpa;
    default: return -1;
  }
}

/* One line, both for the console and for the phone. */
void publish() {
  char line[96];
  snprintf(line, sizeof(line),
           "DBG out la=%d lb=%d lm=%d gd=%d gi=%d p=%d lpb=%d lpa=%d active=%s",
           ultron_cmdstate_on(&g_state, ULTRON_CH_LA) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_LB) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_LM) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_GD) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_GI) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_P) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_LPB) ? 1 : 0,
           ultron_cmdstate_on(&g_state, ULTRON_CH_LPA) ? 1 : 0,
           ultron_cmdstate_active(&g_state));
  appLog(line);

  for (int ch = 0; ch < ULTRON_CH_COUNT; ch++) {
    const int8_t pin = pin_for((ultron_channel)ch);
    if (pin >= 0) {
      digitalWrite(pin, ultron_cmdstate_on(&g_state, (ultron_channel)ch) ? HIGH : LOW);
    }
  }

  ultron::ble::notify(ultron_cmdstate_active(&g_state));
}

void applyCommand(const char *id) {
  if (id == nullptr || id[0] == '\0') return;
  if (ultron_cmdstate_apply(&g_state, id, millis())) publish();
}

void playBlocking(ultron::FeedbackClip clip) {
  if (ultron::feedback_play(clip, millis()) == 0) return;
  while (ultron::feedback_playing()) {
    ultron::feedback_service(millis());
    delay(1);
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  const uint32_t t0 = millis();
  while (!Serial && (millis() - t0) < 2000) {
    delay(10);
  }

  voice.begin();
  ultron_cmdstate_init(&g_state);

  for (int ch = 0; ch < ULTRON_CH_COUNT; ch++) {
    const int8_t pin = pin_for((ultron_channel)ch);
    if (pin >= 0) {
      pinMode(pin, OUTPUT);
      digitalWrite(pin, LOW); /* NFR-009: all channels off at boot */
    }
  }

  if (!ultron::feedback_begin()) {
    Serial.println("EVT ERROR code=SPK_INIT_FAILED");
    while (true) delay(1000);  // no speaker = no schedule; fail loud
  }

  if (!ultron::ble::begin("Herbie")) {
    Serial.println("EVT ERROR code=BLE_INIT_FAILED");
  }
}

void loop() {
  /* 1. Voice events. Never return early: the panel must keep working while the
   *    model is between windows or a clip is playing. */
  UltronVoice::Event ev;
  if (voice.poll(ev)) {
    switch (ev.type) {
      case UltronVoice::Type::Wake:
        appLog("app: wake → escuchando");
        playBlocking(ultron::kFeedbackEscuchando);
        /* The device heard itself: drop that audio and give the command its full
         * 5 s window starting now. */
        voice.flushCapture();
        voice.restartListeningWindow();
        break;

      case UltronVoice::Type::Command:
        if (ev.id != nullptr) {
          if (Serial.availableForWrite() >= 48) {
            Serial.print("app: command ");
            Serial.println(ev.id);
          }
          applyCommand(ev.id);
        }
        playBlocking(ultron::kFeedbackEjecutado);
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

  /* 2. Phone commands, drained from the BLE queue (filled by the BLE task). */
  char id[8];
  while (ultron::ble::poll(id, sizeof(id))) {
    if (Serial.availableForWrite() >= 48) {
      Serial.print("app: ble ");
      Serial.println(id);
    }
    applyCommand(id);
  }

  /* 3. Deadlines: 45 s blinkers, pulses. */
  const uint32_t now = millis();
  if (now - g_last_tick_ms >= 100) {
    g_last_tick_ms = now;
    if (ultron_cmdstate_tick(&g_state, now)) publish();
  }

  /* 4. A fresh connection gets the current state, not a stale screen. */
  const bool link = ultron::ble::connected();
  if (link && !g_last_connected) publish();
  g_last_connected = link;
}
