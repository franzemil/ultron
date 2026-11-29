# XIAO firmware — UltronVoice library (v1)

Everything voice-related lives in the **UltronVoice** Arduino library; the
example sketch only prints events. v1 drives **no outputs** and plays **no
audio** — relays, lights and feedback are application code.

- Library: `devices/esp32/libraries/UltronVoice/`
- Example: `devices/esp32/ultron_voice/ultron_voice.ino`
- Batch capture: `devices/esp32/batch_recorder/batch_recorder.ino`
- Spec: `.ai/sdd/specs/007-simple-pipeline/`
- Hardware: Seeed XIAO ESP32S3 Sense (PDM mic GPIO40 clk / GPIO41 data)

## Pipeline

```text
PDM mic (GPIO40 clk / GPIO41 data, I2S0)
  └─► 2 s int16 ring @ 16 kHz, 500 ms hop
       └─► DC-offset correction (numpy-equivalent)
            └─► shared C MFCC (100 frames × 13 coefficients)
                 └─► int8 quantization
                      └─► TFLite-Micro (AllOpsResolver, static arena)
                           └─► WAKE_LISTEN / LISTENING
                                └─► EVT lines + DBG pred= lines
```

Static buffers only: ring, TFLM arena and feature scratch live in `.bss`;
nothing allocates on the inference path.

## Event contract

```text
EVT WAKE conf=<0.00..1.00> t_ms=<int>
EVT CMD id=<registry-id> conf=<0.00..1.00> t_ms=<int>
EVT TIMEOUT t_ms=<int>
EVT ERROR code=<TOKEN>
DBG pred=<class> conf=<0.00..1.00> state=<state> t_ms=<int> infer_ms=<int> win_ms=<int>
```

There is no `CONFIRMING` state in v1: a wake opens the command window
immediately. `EVT CMD` returns to wake-listening; an expired window emits
`EVT TIMEOUT`.

## Build and flash (arduino-cli)

The CLI does not flash. From the repo root:

```bash
arduino-cli compile \
  --libraries devices/esp32/libraries \
  --fqbn esp32:esp32:XIAO_ESP32S3 \
  devices/esp32/ultron_voice

arduino-cli upload \
  --fqbn esp32:esp32:XIAO_ESP32S3 \
  --port /dev/cu.usbmodem2101 \
  devices/esp32/ultron_voice
```

`ultron export` must have refreshed the library (`model_data.h`,
`ultron_config.h`, vendored `mfcc.c/h`) before compiling, otherwise the sketch
would embed stale artifacts.

## Batch recorder

`batch_recorder.ino` is capture-only: it streams 16 kHz PCM over USB serial to
`ultron collect --source device`. It links no model and no WAV writer; the host
owns framing and naming.

## Memory and timing budget

- int8 model ≤ 100 KB, TFLM arena ≤ 150 KB.
- One inference window ≤ 400 ms (measured in the `DBG pred=` line as `win_ms`).

## Host tests

The state machine and feature core are pure C/C++ with no Arduino dependency and
are compiled on the host:

```bash
uv run pytest tests/test_esp32_state_machine.py tests/test_esp32_features.py \
              tests/test_esp32_config.py tests/test_dsp_parity.py
```
