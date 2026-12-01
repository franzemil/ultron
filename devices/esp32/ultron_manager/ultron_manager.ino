/*
 * ultron_manager — the XIAO master: hears, and forwards.
 *
 *   idle (WAKE_LISTEN)
 *     → "hey ultron" accepted
 *     → play "Escuchando"
 *     → 5 s command window (luz alta / luz baja)
 *     → EVT CMD id=la → forwarded to the relay board over BLE
 *     → play "Ejecutado"
 *     → back to idle
 *
 * This board owns no state and drives no relay. The SuperMini relay slave owns
 * both, so a voice command and a phone tap land in the same place. If the link
 * is down the last command is kept and sent as soon as it comes up.
 *
 * The UltronVoice library owns capture, MFCC/logmel, TFLM and the wake/command
 * state machine. This sketch owns the audio clips and the BLE link.
 *
 * Speaker (hardware-validated 2026-11-20): MAX98357A on I2S1,
 * BCLK D2/GPIO3, LRC D3/GPIO4, DIN D4/GPIO5, amp VIN on 5 V VBUS.
 */

#include <Arduino.h>

#include <UltronVoice.h>

#include "ble_client.h"
#include "feedback.h"

UltronVoice voice;

namespace {

void appLog(const char *text) {
  if (Serial.availableForWrite() >= 48) Serial.println(text);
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

  if (!ultron::feedback_begin()) {
    Serial.println("EVT ERROR code=SPK_INIT_FAILED");
    while (true) delay(1000);  // no speaker = no schedule; fail loud
  }

  if (!ultron::blec::begin("Derbie")) {
    Serial.println("EVT ERROR code=BLE_INIT_FAILED");
  }
}

void loop() {
  UltronVoice::Event ev;
  if (!voice.poll(ev)) return;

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
        /* Queued, never blocking: the BLE task owns the radio. */
        ultron::blec::send(ev.id);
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
