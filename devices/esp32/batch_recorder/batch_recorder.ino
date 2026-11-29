/*
 * batch_recorder — device half of `ultron collect --source device` (spec 007).
 *
 * Records fixed-length takes with the XIAO ESP32S3 Sense PDM microphone and
 * streams them over USB serial; the host owns WAV framing, naming and
 * validation. No SD card, no file system.
 *
 * Uses the UltronVoice library's shared PDM capture (I2S0), so device capture
 * and inference see the same microphone path. Compile with the library:
 *
 *   arduino-cli compile --libraries devices/esp32/libraries \
 *     --fqbn esp32:esp32:XIAO_ESP32S3 devices/esp32/batch_recorder
 *
 * Protocol (ASCII lines, then raw int16 little-endian PCM @ 16 kHz):
 *
 *   host → device : BATCH <label> <count> <seconds>\n
 *   device → host : READY\n
 *   device → host : CLIP <n> <bytes>\n   followed by <bytes> bytes of PCM
 *   host → device : ACK\n                (or RETRY\n to discard and re-record n)
 *   device → host : DONE <n>\n
 *   either        : ERR <code>\n
 */

#include <Arduino.h>
#include <pdm_capture.h>

namespace {

constexpr uint32_t kSampleRate = 16000;
constexpr uint32_t kMaxSeconds = 4;
constexpr size_t kChunkSamples = 1600;  // 100 ms
constexpr size_t kMaxSamples = kSampleRate * kMaxSeconds;

ultron::PdmCapture mic;
int16_t take[kMaxSamples];

bool readLine(String &out, uint32_t timeoutMs = 5000) {
  static String buffer;
  const uint32_t start = millis();
  while (millis() - start < timeoutMs) {
    while (Serial.available() > 0) {
      const char c = static_cast<char>(Serial.read());
      if (c == '\n') {
        out = buffer;
        out.trim();
        buffer = "";
        return true;
      }
      if (c != '\r') buffer += c;
    }
    delay(1);
  }
  return false;
}

void sendError(const char *code) {
  Serial.print("ERR ");
  Serial.println(code);
}

bool recordTake(uint32_t seconds, size_t &samplesOut) {
  const size_t need = static_cast<size_t>(kSampleRate) * seconds;
  if (need > kMaxSamples) return false;

  size_t got = 0;
  const uint32_t deadline = millis() + seconds * 1000 + 1000;
  while (got < need && millis() < deadline) {
    const size_t want = (need - got) < kChunkSamples ? (need - got) : kChunkSamples;
    const size_t n = mic.read(take + got, want);
    if (n == 0) return false;  // silent mic = hardware fault, never a fake take
    got += n;
  }
  samplesOut = got;
  return got == need;
}

}  // namespace

void setup() {
  Serial.begin(115200);
  const uint32_t t0 = millis();
  while (!Serial && (millis() - t0) < 2000) delay(10);
  ultron::PdmCaptureConfig cfg;
  cfg.sample_rate = kSampleRate;
  if (!mic.begin(cfg)) {
    sendError("MIC_INIT");
    while (true) delay(1000);
  }
}

void loop() {
  String line;
  if (!readLine(line, 100)) return;

  if (!line.startsWith("BATCH ")) {
    sendError("CMD");
    return;
  }

  const int firstSpace = line.indexOf(' ');
  const int secondSpace = line.indexOf(' ', firstSpace + 1);
  const int thirdSpace = line.indexOf(' ', secondSpace + 1);
  if (secondSpace < 0 || thirdSpace < 0) {
    sendError("ARGS");
    return;
  }

  // BATCH <label> <count> <seconds>
  const int count = line.substring(secondSpace + 1, thirdSpace).toInt();
  const long seconds = line.substring(thirdSpace + 1).toInt();
  if (count < 1 || seconds < 1 || static_cast<uint32_t>(seconds) > kMaxSeconds) {
    sendError("ARGS");
    return;
  }

  Serial.println("READY");

  for (int n = 1; n <= count; n++) {
    bool accepted = false;
    while (!accepted) {
      size_t samples = 0;
      if (!recordTake(static_cast<uint32_t>(seconds), samples)) {
        sendError("MIC_READ");
        return;
      }
      const size_t bytes = samples * sizeof(int16_t);
      Serial.print("CLIP ");
      Serial.print(n);
      Serial.print(' ');
      Serial.println(bytes);
      Serial.write(reinterpret_cast<const uint8_t *>(take), bytes);
      Serial.flush();

      String reply;
      if (!readLine(reply, 10000)) {
        sendError("ACK_TIMEOUT");
        return;
      }
      if (reply == "ACK") {
        accepted = true;
      } else if (reply == "RETRY") {
        accepted = false;
      } else {
        sendError("ACK");
        return;
      }
    }
  }

  Serial.print("DONE ");
  Serial.println(count);
}
