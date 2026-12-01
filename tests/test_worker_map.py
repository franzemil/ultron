"""El diagrama de relés del README tiene que decir la verdad.

`ultron_worker.ino` es la fuente de verdad del cableado: su tabla `RELAYS[]`
decide qué GPIO cierra cada comando. El diagrama de `docs/firmware.md` es la
copia que lee un humano antes de conectar la placa de relés. Si se separan, el
error aparece como "la luz alta enciende el limpiaparabrisas", así que esto lo
comprueba el build en vez de la cara del que cablea.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKETCH = ROOT / "devices/esp32/ultron_worker/ultron_worker.ino"
DOC = ROOT / "docs/firmware.md"

# {"la", 4, true, 0, 1, 0},
RELAY_RE = re.compile(r'\{"(\w+)",\s*(-?\d+),\s*(true|false),\s*(\d+),\s*(\d+),\s*(\d+)\}')


def _relays() -> list[tuple[str, int]]:
    found = RELAY_RE.findall(SKETCH.read_text())
    assert found, "no se pudo leer RELAYS[] del sketch del worker"
    return [(rid, int(pin)) for rid, pin, *_ in found]


def test_every_relay_has_a_line_in_the_diagram() -> None:
    doc = DOC.read_text()
    missing = []
    for rid, pin in _relays():
        if pin < 0:
            continue  # sin relé asignado: no hay GPIO que dibujar
        # GPIO 4  ── r1 (D4) ──►  LA
        pattern = re.compile(
            rf"GPIO\s+{pin}\s+──\s+[^\n]*──►\s+{rid.upper()}\b"
        )
        if not pattern.search(doc):
            missing.append(f"{rid} (GPIO {pin})")
    assert not missing, (
        "el diagrama de docs/firmware.md no coincide con RELAYS[]: " + ", ".join(missing)
    )


def test_diagram_has_no_relay_the_sketch_dropped() -> None:
    doc = DOC.read_text()
    pins_in_doc = {int(m) for m in re.findall(r"GPIO\s+(\d+)\s+──\s+IN\d+", doc)}
    pins_in_code = {pin for _, pin in _relays()}
    stale = pins_in_doc - pins_in_code
    assert not stale, f"el diagrama lista GPIO que ya no están en RELAYS[]: {sorted(stale)}"
