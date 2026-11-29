# Recording — batch capture (`ultron collect`)

v1 records **batches of fixed-length clips**, not single takes. Every clip is
**16 kHz / 16-bit / mono** and lands directly in the dataset:

```text
dataset/originals/<label>/{label}_{mic}_{nn}.wav     mic ∈ {local, dev}
```

The tree is the labeling, so no ingest or validate step is needed.

## Host microphone (default)

```bash
uv run ultron collect --label la --count 20
uv run ultron collect --label lb --count 20 --device 1 --seconds 2
```

For each take: a short countdown, a fixed-length recording, then a prompt:

- **accept** (Enter) — write the clip and continue
- **redo** (`r`) — discard and record the same take again
- **skip** (`s`) — discard it and stay on the same sequence number

`--yes` accepts every take without prompting (useful for a scripted session).
The command fails with the device name if 16 kHz capture is unavailable; it
never silently resamples.

## Device microphone (XIAO ESP32S3 Sense)

```bash
uv run ultron collect --label lb --count 20 --source device
uv run ultron collect --label lb --count 20 --source device --device /dev/cu.usbmodem2101
uv run ultron collect --label lb --count 20 --source device --flash   # auto-flash recorder
```

The host drives `devices/esp32/batch_recorder/batch_recorder.ino` over USB
serial (115200 nominal; native USB-CDC ignores the rate), receives raw PCM and
writes the WAVs itself. If the board is still running the voice sketch, the
command offers to flash the recorder and retries; answer up front with
`--flash` or `--no-flash`.

```text
host → device : BATCH <label> <count> <seconds>\n
device → host : READY\n
device → host : CLIP <n> <bytes>\n   + <bytes> int16 little-endian PCM
host → device : ACK\n                (or RETRY\n to discard and re-record)
device → host : DONE <n>\n
either        : ERR <code>\n
```

No SD card is involved. A short take or a device error aborts with the number
of clips already written.

## Labels

Valid labels are the registry ids in `model/registry.json` plus `wake` and
`noise`. v1 trains `wake`, `noise`, `la` and `lb`; recording another command is
allowed and ignored until it is added to `--labels`.

## Verification

Capture is verified on the host by the test suite (fake mic / fake serial):

```bash
uv run pytest tests/test_collect_host.py tests/test_device_record.py
```

On-device checks (real PDM capture, real relay-free sketch) are run manually
with the XIAO attached; see [firmware.md](firmware.md).
