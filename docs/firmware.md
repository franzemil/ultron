# XIAO firmware — UltronVoice library (v1)

Two boards, one library, one protocol.

| Board | Sketch | Role |
|---|---|---|
| XIAO ESP32S3 Sense | `ultron_manager/` | hears the wake word + command, plays the clips, **sends the id over BLE** |
| ESP32-S3 SuperMini | `ultron_worker/` | owns the command state, drives the 9 relay inputs, **notifies the phone** |

The phone (App Inventor panel) is a second BLE central on the worker, so a voice
command and a tap land in the same state. Both connections speak the Nordic
UART Service and the ids in `model/registry.json`; nothing on the wire is
board-specific.

- Library: `devices/esp32/libraries/UltronVoice/` — voice stack only
- Relays: `devices/esp32/ultron_worker/ultron_worker.ino` — one table, one file
- Batch capture: `devices/esp32/batch_recorder/`
- Hardware: XIAO ESP32S3 Sense (PDM mic GPIO42 clk / GPIO41 data), MAX98357A on
  I2S1, SuperMini with a relay board

## Pipeline

```text
PDM mic (GPIO42 clk / GPIO41 data, I2S0)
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
  devices/esp32/ultron_manager

arduino-cli upload \
  --fqbn esp32:esp32:XIAO_ESP32S3 \
  --port /dev/cu.usbmodem2101 \
  devices/esp32/ultron_manager

# the relay board — ESP32-C3, console over USB (no library needed)
arduino-cli compile --fqbn "esp32:esp32:esp32c3:CDCOnBoot=cdc" \
  devices/esp32/ultron_worker
arduino-cli upload  --fqbn "esp32:esp32:esp32c3:CDCOnBoot=cdc" \
  --port <worker-port> devices/esp32/ultron_worker
```

Both boards advertise/scan the BLE name **`Derbie`**; the worker is the only
peripheral.

`ultron export` must have refreshed the library (`model_data.h`,
`ultron_config.h`, vendored `mfcc.c/h`) before compiling, otherwise the sketch
would embed stale artifacts.

## Review the console

```bash
uv run ultron listen --seconds 120                 # DBG pred= + EVT lines
uv run ultron listen --seconds 120 --evt-only      # only accepted events
uv run ultron listen --seconds 120 --id la         # wake + la only
uv run ultron listen --seconds 120 --log /tmp/wake.log
```

The port defaults to the first USB serial device; pass `--port` to pin it. A
silent port exits non-zero (hung/absent board, not an empty room).

## Device schedule and feedback

The example sketch implements the offline interaction:

```text
idle → "hey ultron" → play "Escuchando" → 5 s command window
     → command accepted → play "Ejecutado" → idle
     → 5 s elapsed      → timeout        → idle
```

- Clips: `assets/escuchando.wav` (441 ms) / `assets/ejecutado.wav` (468 ms), embedded in
  `devices/esp32/ultron_manager/clips.h`.
- Amp: MAX98357A on I2S1 — BCLK D2/GPIO3, LRC D3/GPIO4, DIN D4/GPIO5, VIN 5 V.
- The sketch plays the clip, then `voice.flushCapture()` + `voice.restartListeningWindow()` so
  the device never hears itself and the 5 s window starts after playback.
- `DBG play=<clip> state=start|end` lines confirm playback.
- Wake guards: 2 consecutive gate windows (500 ms apart) and a ~-44 dBFS RMS silence gate;
  a sub-threshold wake never refreshes the command timer.
- Console logging never blocks the loop: every `DBG`/`EVT` write is guarded by
  `availableForWrite()`, so a connected-but-unread USB port cannot stall inference. Output is
  simply dropped when nobody is draining it.

## Batch recorder

`batch_recorder.ino` is capture-only: it streams 16 kHz PCM over USB serial to
`ultron collect --source device`. It links no model and no WAV writer; the host
owns framing and naming.

## Mapa de relés (ESP32-C3)

Cableado del `ultron_worker`. Los GPIO son marcadores: se editan en la tabla
`RELAYS[]` del sketch y este diagrama tiene que seguirlos (`tests/test_worker_map.py`
falla si se separan).

En el ESP32-C3 quedan prohibidos GPIO 11 (VDD_SPI), 12-17 (flash) y 18/19 (USB).
La tabla usa pines seguros y asume `USB CDC On Boot: Enabled`.

```text
        SuperMini ESP32-S3            placa de relés (9 canales)
        ─────────────────────────────────────────────────────────
         GPIO 4  ── r1 (D4)  ──►  LA    luz alta
         GPIO 5  ── r3 (D5)  ──►  LB    luz baja
         GPIO 8  ── r4 (D8)  ──►  LM    luz media   [LED de placa]
         GPIO 9  ── r5 (D9)  ──►  GI    guiñador izq [BOOT]
         GPIO 10 ── r6 (D10) ──►  GD    guiñador der
         GPIO 20 ── r7 (D7)  ──►  LPB   limpia bajo
         GPIO 21 ── r8 (D6)  ──►  LPA   limpia alto
         r2  ── D4 repetido: sin asignar
         —   ── sin relé    ──►  A / CC  (pulsos, sin canal libre)
         GND     ── GND    común con la placa
         5 V     ── VCC    bobinas; no desde el 3V3
```

Comportamiento por comando (`model/registry.json`):

| id | GPIO | Grupo | Comportamiento |
|---|---|---|---|
| `la` | 4 | luces | enclavado, exclusivo del grupo |
| `lb` | 5 | luces | enclavado, exclusivo del grupo |
| `lm` | 8 | luces | enclavado, exclusivo del grupo |
| `gi` | 9 | — | enclavado, se apaga solo a los 45 s |
| `gd` | 10 | — | enclavado, se apaga solo a los 45 s |
| `lpb` | 20 | motor | enclavado, exclusivo del grupo |
| `lpa` | 21 | motor | enclavado, exclusivo del grupo |
| `a` | — | — | pulso de 2 s, sin relé asignado |
| `cc` | — | — | pulso de 0,5 s, sin relé asignado |
| `p` / `cp` | — | — | sin relé propio: `cp` apaga `gi` + `gd` |

Notas de cableado: `active_low` es por canal (casi todas las placas cierran con
LOW); las bobinas van a 5 V con masa común; un relé enclavado mantiene la bobina
energizada, así que nueve a la vez necesitan una fuente que aguante.

## Memory and timing budget

- int8 model ≤ 100 KB, TFLM arena ≤ 150 KB.
- One inference window ≤ 400 ms (measured in the `DBG pred=` line as `win_ms`).

## Host tests

The state machine and feature core are pure C/C++ with no Arduino dependency and
are compiled on the host:

```bash
uv run pytest tests/test_esp32_state_machine.py tests/test_esp32_features.py \
              tests/test_esp32_config.py tests/test_dsp_parity.py \
              tests/test_worker_map.py
```
