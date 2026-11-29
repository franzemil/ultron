# Phase 3 device capture protocol

Source: T15 worker spec, verified against `relay_gpio.h` (OutputTicker) and the selftest timeline.
Board: XIAO ESP32S3 Sense, `/dev/cu.usbmodem2101`, MAC 98:a3:16:f8:24:e0.

## Order of operations (one session, one build)

The final merged build is **T14's tip** (T12 → T15 → T14). One session covers #38, #40, #41.

1. **Banner first, before any deploy** — use `~/ultron-banner-reset.py` (T12). It opens the port
   before resetting so the ROM line and the whole `DBG boot …` / `DBG mem …` banner is captured.
   A reader attaching after `arduino-cli`'s hard reset misses the first ~6 lines (measured: 2 ms
   later → starts at `DBG mem`), i.e. `arena_used` / `inference_ram` / `heap_free`.
2. **Selftest deploy** (covers T15's out= lines + tick):
   ```
   uv run ultron esp32 deploy --lock --selftest --listen 45
   ```
3. **Production deploy** (covers T14's silence run + T12's production banner):
   ```
   uv run ultron esp32 deploy --lock --listen 45
   ```
4. **Fault build** (covers T14's `SPK_INIT_FAILED` boot line):
   `-DULTRON_FAULT_NO_SPK=1` build → expect `EVT ERROR code=SPK_INIT_FAILED` at boot.

## T15 — relay evidence (`--selftest --listen 45`)

Grep: `DBG tick_ms`
```
DBG tick_ms n=<ticks> min=<ms> max=<ms> avg=<ms> last=<ms> on=0x<mask> t_ms=<now>
```
- prints **min, max and avg** gap; `last` is the timestamp of the most recent tick, **not** a gap
- `on=` is the live channel mask: `on=0x03` after `lb`, `on=0x07` after `la`

**Cumulative from boot** — `OutputTicker::begin()` starts the timer in `setup()`; there is no reset
path. The sketch only gates how often it prints (every ≥20 000 ms of loop time → first line ~20 s
after the banner, then ~one per 20 s).

Consequence: the first line contains boot transients (2 s ring fill + first inference). A clean
steady-state number needs either a reboot immediately before the measured window, or the **last**
line of a longer run (`avg` converges as `n` grows).

No 45 s blink needed: the timer ticks 50 ms from boot regardless of commands. ~25 s yields the `la`
`CMD` plus one tick line; ~45 s yields two.

Scripted timeline: `WAKE win2`, `CMD lb win5`, `WAKE win8`, `TIMEOUT ~win18`, `WAKE win20`,
`CMD la win23`, `DBG selftest=done windows=24`. Window *k* lands at ≈ `2.0 + k*0.5` s, so `CMD la`
appears ≈ 13.5 s in.

Lines to capture:
- `DBG out_pins`
- `DBG out_registry commands=2 trained=2`
- boot `DBG out=lm state=off` / `DBG out=lb state=off` — **must precede every `EVT CMD`** (NFR-009)
- `DBG outcmd id=lb … on=0x03` with `DBG out=lm state=on` + `DBG out=lb state=on`
- `DBG outcmd id=la … on=0x07` with `DBG out=la state=unwired want=on`
- at least one `DBG tick_ms` line

## T12 — core evidence

From the banner (#38): `lib=`, `arena_used`, `inference_ram`, `heap_free`, plus the model line
`input=[1,13,100] ncw int8 scale=… zp=…` and `DBG ready=1 listening=1`.
From the selftest build: `EVT WAKE` / `EVT CMD id=…` / `EVT TIMEOUT` with surrounding `DBG pred=`
(`win_ms` 180–212, `infer_ms` 9 expected).

**Version marker:** numbers captured pre-#42 carry `lib=0.1.1`; the merged tip prints `lib=0.1.3`.
Every figure in #38/#40/#41 must come from the merged-tip session.

## T14 — feedback evidence

- `EVT WAKE` → `DBG play=escuchando state=start` within ≤ 200 ms; `state=end` → duration ≈ 441 ms
- `EVT CMD` → `DBG play=comando` ≤ 200 ms; duration ≈ 256 ms
- 5 s window origin = `playback_end_ms` (`DBG window=cmd … start_ms=… len_ms=5000`)
- below-threshold silence: production build, no `DBG play=` line
- `SPK_INIT_FAILED`: fault build, `EVT ERROR code=SPK_INIT_FAILED` at boot

## Verified/proven accounting

| Item | Source |
|---|---|
| `win_ms` 180–212, `infer_ms` 9 | measured on pre-#42 build; **re-capture** |
| `arena_used` 5 660 B, `inference_ram` 186 096 B, `heap_free` 153 048 B | pre-#42; **re-capture** |
| EVT WAKE/CMD/TIMEOUT sequence | pre-#42 selftest; **re-capture** |
| `DBG out=` relay lines, tick cadence | never captured; blocked |
| `DBG play=` timings, `SPK_INIT_FAILED` | never captured; blocked |
| US-001 AC1 (real speech → command) | **cannot pass** — placeholder model |
