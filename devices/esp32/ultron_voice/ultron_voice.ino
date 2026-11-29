/*
 * ultron_voice — minimal v1 example (spec 007).
 *
 * The UltronVoice library does all the voice work (PDM capture, MFCC,
 * TFLite-Micro, wake/command state machine). This sketch only prints events.
 * Relays, lights or anything else you want to drive belong here in your own
 * copy — the library never touches an output pin.
 *
 * Compile/flash with arduino-cli (see README):
 *   arduino-cli compile --libraries devices/esp32/libraries \
 *     --fqbn esp32:esp32:XIAO_ESP32S3 devices/esp32/ultron_voice
 */

#include <Arduino.h>

#include <UltronVoice.h>

UltronVoice voice;

void setup() {
  Serial.begin(115200);
  const uint32_t t0 = millis();
  while (!Serial && (millis() - t0) < 2000) {
    delay(10);
  }
  voice.begin();
}

void loop() {
  UltronVoice::Event ev;
  if (!voice.poll(ev)) return;

  switch (ev.type) {
    case UltronVoice::Type::Wake:
      Serial.println("app: wake");
      break;
    case UltronVoice::Type::Command:
      Serial.print("app: command ");
      Serial.println(ev.id != nullptr ? ev.id : "?");
      break;
    case UltronVoice::Type::Timeout:
      Serial.println("app: timeout");
      break;
    case UltronVoice::Type::Error:
      Serial.print("app: error ");
      Serial.println(ev.errorCode != nullptr ? ev.errorCode : "?");
      break;
  }
}
