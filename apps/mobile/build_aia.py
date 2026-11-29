#!/usr/bin/env python3
"""Build herbie.aia from source.

The .aia is a ZIP of App Inventor's own project format, so the app is
generated here instead of being clicked together in the browser. That keeps
the app diffable and regenerable:

    uv run python apps/mobile/build_aia.py

Formats were taken from real projects in mit-cml/appinventor-sources and from
the official version constants (YaVersion.java, component descriptors), so the
numbers below are the ones App Inventor 240 / BLE extension 20240822 expect.

Output: apps/mobile/herbie.aia
"""
from __future__ import annotations

import json
import pathlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile

HERE = pathlib.Path(__file__).resolve().parent
OUT = HERE / "herbie.aia"
AIX_URL = "https://iot.appinventor.mit.edu/assets/resources/edu.mit.appinventor.ble.aix"

# --- versions ----------------------------------------------------------------
# Deliberately NOT from master: the production server lags master, and a
# YaVersion above the server's makes it warn "saved with a newer version".
# 232 / language 37 is from a real project saved by App Inventor (test fixture
# globalLocalVars in mit-cml/appinventor-sources), so the upgrader walks it
# forward normally instead of complaining.
YA_VERSION = 232
BLOCKS_LANGUAGE_VERSION = 37
V_FORM, V_BUTTON, V_LABEL = 31, 6, 4
V_HARR, V_VARR = 3, 3
V_CLOCK = 4
# External components are registered by their descriptor "name" (ComponentDatabase
# puts them under component.getName()), so $Type must be the simple class name.
BLE_TYPE = "BluetoothLE"
# Stored version 1 on purpose: the upgrader only throws when a file claims to be
# newer than the installed component, and it re-stamps the real version on load.
BLE_SCM_VERSION = "1"

# --- protocol, must match the ESP32 sketch ------------------------------------
SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"   # Nordic UART Service
RX = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"        # phone -> board (write)
TX = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"        # board -> phone (notify)
DEVICE = "Herbie"

# --- palette ------------------------------------------------------------------
BG = "&HFF0F1116"
SURFACE = "&HFF1A1E26"
TEXT = "&HFFE8ECF2"
MUTED = "&HFF8A93A5"
OK = "&HFF3DDC84"
DOT_OFF = "&HFF3A4150"

COMMANDS = [
    # id,   label on the button, Spanish name shown in the status line
    ("la", "LUZ ALTA", "Luz alta"),
    ("lb", "LUZ BAJA", "Luz baja"),
    ("lm", "LUZ MEDIA", "Luz media"),
    ("gi", "GUIÑADOR IZQ", "Guiñador izquierdo"),
    ("gd", "GUIÑADOR DER", "Guiñador derecho"),
    ("p", "PARQUEO", "Parqueo"),
    ("cp", "CANCELAR", "Cancelado"),
    ("lpb", "LIMPIA BAJA", "Limpia parabrisas bajo"),
    ("lpa", "LIMPIA ALTA", "Limpia parabrisas alto"),
    ("a", "ARRANQUE", "Arranque"),
    ("cc", "CIERRE", "Cierre centralizado"),
]

# =============================================================================
# Component tree (Screen1.scm is a #|$JSON ... |# blob, not XML)
# =============================================================================


_uuid = iter(range(1, 10000))


class Comp:
    def __init__(self, name: str, type_: str, version: int, uuid: int | None = None, **props):
        self.name, self.type, self.version = name, type_, str(version)
        # Every component needs a unique Uuid: the Designer keys the form tree by
        # it. Screen1 is always "0". Without this the project silently refuses
        # to open.
        self.uuid = next(_uuid) if uuid is None else uuid
        self.props = props
        self.children: list[Comp] = []

    def add(self, *kids: "Comp") -> "Comp":
        self.children.extend(kids)
        return self

    def as_json(self) -> dict:
        d = {"$Name": self.name, "$Type": self.type, "$Version": self.version,
             "Uuid": str(self.uuid)}
        for k, v in self.props.items():
            d[k] = str(v)
        if self.children:
            d["$Components"] = [c.as_json() for c in self.children]
        return d


def label(name, text, size, color=MUTED, bold=False, width=None, visible=None):
    p = {"Text": text, "FontSize": size, "TextColor": color}
    if bold:
        p["FontBold"] = "True"
    if width is not None:
        p["Width"] = width
    if visible is not None:
        p["Visible"] = visible
    return Comp(name, "Label", V_LABEL, **p)


def button(name, text, size, height=None, width=None, bold=True,
           bg=SURFACE, fg=TEXT):
    p = {"Text": text, "FontSize": size, "TextColor": fg, "BackgroundColor": bg,
         "Shape": "rounded"}
    if bold:
        p["FontBold"] = "True"
    if height is not None:
        p["Height"] = height
    if width is not None:
        p["Width"] = width
    return Comp(name, "Button", V_BUTTON, **p)


def harr(name, height=None):
    p = {"Width": -2, "AlignVertical": 2}
    if height is not None:
        p["Height"] = height
    return Comp(name, "HorizontalArrangement", V_HARR, **p)


def varr(name):
    return Comp(name, "VerticalArrangement", V_VARR, Width=-2, Height=-2)


screen = Comp("Screen1", "Form", V_FORM, uuid=0,
              AppName="Herbie", Title="Herbie", Sizing="Responsive",
              Theme="Classic", ScreenOrientation="sensorLandscape",
              ShowStatusBar="False", Scrollable="False", BackgroundColor=BG)

header = harr("ArrHeader", height=46)
header.add(
    label("LblMarca", "Herbie", 18, TEXT, bold=True),
    label("LblEstado", "Conectando…", 12, MUTED, width=-2),
    label("LblDotVerde", "●", 16, OK, visible="False"),
    label("LblDotGris", "●", 16, DOT_OFF, visible="True"),
    button("BtnApagar", "APAGAR", 12, height=32, bg=SURFACE, fg=MUTED),
    button("BtnConectar", "CONECTAR", 12, height=32, bg=TEXT, fg="&HFF0B1420"),
)

rows = varr("ArrFilas")

# Row 1: lights (3 big cards, exclusive on the board side)
row1 = harr("Fila1", height=-2)
row1.add(label("LblSec1", "LUCES", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[:3]:
    row1.add(button(f"Btn{cid.upper()}", cap, 20, width=-2))

# Row 2: guiñadores (4 cards)
row2 = harr("Fila2", height=-2)
row2.add(label("LblSec2", "GUIÑADORES", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[3:7]:
    row2.add(button(f"Btn{cid.upper()}", cap, 18, width=-2))

# Row 3: motor y otros (4 cards)
row3 = harr("Fila3", height=-2)
row3.add(label("LblSec3", "MOTOR Y OTROS", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[7:]:
    row3.add(button(f"Btn{cid.upper()}", cap, 18, width=-2))

rows.add(row1, row2, row3)
screen.add(header, rows)

# Non-visible components
# Extension components are stored with the simple class name and the version
# from their descriptor (see assets/external_comps/<pkg>/component.json).
ble = Comp("BluetoothLE1", BLE_TYPE, BLE_SCM_VERSION,
           NoLocationNeeded="True", AutoReconnect="True",
           NullTerminateStrings="True")
clock = Comp("Clock1", "Clock", V_CLOCK, TimerInterval=5000, TimerEnabled="True")
screen.add(ble, clock)

SCM_JSON = {
    "authURL": ["*UNKNOWN*", "localhost"],
    "YaVersion": str(YA_VERSION),
    "Source": "Form",
    "Properties": {**screen.as_json()},
}

# =============================================================================
# Blocks (Screen1.bky is Blockly XML)
# =============================================================================

_ids = iter(range(1, 100000))
XMLNS = 'xmlns="http://www.w3.org/1999/xhtml"'


def nid() -> str:
    return f"b{next(_ids)}"


def block(type_, inner="", **attrs):
    a = "".join(f' {k.replace("_", "-")}="{v}"' for k, v in attrs.items())
    return f'<block type="{type_}" id="{nid()}"{a}>{inner}</block>'


def text_block(s: str):
    return block("text", f'<field name="TEXT">{s}</field>')


def bool_block(v: bool):
    return block("logic_boolean", f'<field name="BOOL">{"TRUE" if v else "FALSE"}</field>')


def num_block(n: int):
    return block("math_number", f'<field name="NUM">{n}</field>')


def make_list(*blocks_):
    adds = "".join(f'<value name="ADD{i}">{b}</value>' for i, b in enumerate(blocks_))
    return block("lists_create_with", f'<mutation {XMLNS} items="{len(blocks_)}"></mutation>{adds}')


def select_item(list_block, index_block):
    return block("lists_select_item",
                 f'<value name="LIST">{list_block}</value>'
                 f'<value name="NUM">{index_block}</value>')


def text_eq(a, b):
    return block("text_compare",
                 f'<field name="OP">EQUAL</field>'
                 f'<value name="TEXT1">{a}</value><value name="TEXT2">{b}</value>')


def not_(cond):
    return block("logic_negate", f'<value name="BOOL">{cond}</value>')


def set_prop(inst, ctype, prop, value):
    mut = (f'<mutation {XMLNS} component_type="{ctype}" set_or_get="set" '
           f'property_name="{prop}" is_generic="false" instance_name="{inst}"></mutation>')
    return block("component_set_get",
                 f'{mut}<field name="COMPONENT_SELECTOR">{inst}</field>'
                 f'<field name="PROP">{prop}</field>'
                 f'<value name="VALUE">{value}</value>')


def set_text(inst, value):
    return set_prop(inst, "Label", "Text", value)


def set_visible(inst, value, ctype="Label"):
    return set_prop(inst, ctype, "Visible", value)


def call(inst, ctype, method, *args):
    mut = (f'<mutation {XMLNS} component_type="{ctype}" method_name="{method}" '
           f'is_generic="false" instance_name="{inst}"></mutation>')
    vals = "".join(f'<value name="ARG{i}">{a}</value>' for i, a in enumerate(args))
    return block("component_method",
                 f'{mut}<field name="COMPONENT_SELECTOR">{inst}</field>{vals}')


def seq(*blocks_):
    """Chain statement blocks with <next>."""
    if not blocks_:
        return ""
    head, rest = blocks_[0], blocks_[1:]
    if not rest:
        return head
    # insert <next> just before the closing tag of the head block
    tail = seq(*rest)
    return head[: -len("</block>")] + f"<next>{tail}</next></block>"


def if_chain(branches, else_do=None):
    """branches: [(cond_xml, do_xml), ...]."""
    mut = f'<mutation {XMLNS} elseif="{len(branches) - 1}" else="{1 if else_do else 0}"></mutation>'
    body = mut
    for i, (cond, do) in enumerate(branches):
        body += f'<value name="IF{i}">{cond}</value><statement name="DO{i}">{do}</statement>'
    if else_do:
        body += f'<statement name="ELSE">{else_do}</statement>'
    return block("controls_if", body)


def handler(inst, ctype, event, do):
    mut = (f'<mutation {XMLNS} component_type="{ctype}" is_generic="false" '
           f'instance_name="{inst}" event_name="{event}"></mutation>')
    return block("component_event",
                 f'{mut}<field name="COMPONENT_SELECTOR">{inst}</field>'
                 f'<statement name="DO">{do}</statement>')


def get_var(name):
    return block("lexical_variable_get", f'<field name="VAR">{name}</field>')


def set_var(name, value):
    return block("lexical_variable_set",
                 f'<field name="VAR">{name}</field><value name="VALUE">{value}</value>')


def write_cmd(cmd: str):
    return call("BluetoothLE1", BLE_TYPE, "WriteStrings",
                text_block(SERVICE), text_block(RX), bool_block(False),
                make_list(text_block(cmd)))


def connect_call():
    return call("BluetoothLE1", BLE_TYPE,
                "ConnectToDeviceWithServiceAndName",
                text_block(SERVICE), text_block(DEVICE))


def link_ui(connected: bool, status: str):
    return seq(
        set_var("global conectado", bool_block(connected)),
        set_visible("LblDotVerde", bool_block(connected)),
        set_visible("LblDotGris", bool_block(not connected)),
        set_visible("BtnConectar", bool_block(not connected), ctype="Button"),
        set_text("LblEstado", text_block(status)),
    )


blocks = []

# App start: show the disconnected UI and try the first connection.
blocks.append(handler("Screen1", "Form", "Initialize", seq(
    set_var("global conectado", bool_block(False)),
    set_visible("LblDotVerde", bool_block(False)),
    set_visible("LblDotGris", bool_block(True)),
    set_visible("BtnConectar", bool_block(True), ctype="Button"),
    set_text("LblEstado", text_block("Conectando…")),
    connect_call(),
)))

# Retry every 5 s while the link is down.
blocks.append(handler("Clock1", "Clock", "Timer", if_chain([
    (not_(get_var("global conectado")), seq(
        set_text("LblEstado", text_block("Reconectando…")),
        connect_call(),
    )),
])))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "Connected", seq(
    link_ui(True, "Conectado"),
    call("BluetoothLE1", BLE_TYPE, "RegisterForStrings",
         text_block(SERVICE), text_block(TX), bool_block(False)),
)))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "Disconnected",
                      link_ui(False, "Sin conexión")))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "ConnectionFailed",
                      link_ui(False, "No se pudo conectar")))

blocks.append(handler("BtnConectar", "Button", "Click", seq(
    set_text("LblEstado", text_block("Conectando…")),
    connect_call(),
)))

# One handler per command button.
for cid, _, _ in COMMANDS:
    blocks.append(handler(f"Btn{cid.upper()}", "Button", "Click", write_cmd(cid)))

# "Apagar" is a local action: the board has no such registry id.
blocks.append(handler("BtnApagar", "Button", "Click", write_cmd("off")))

# The board pushes the active command; the header mirrors it.
# A fresh select-item block per branch: Blockly requires unique block ids.
def received():
    return select_item(get_var("stringValues"), num_block(1))


incoming_branches = [(text_eq(received(), text_block(cid)), set_text("LblEstado", text_block(nam)))
                     for cid, _, nam in COMMANDS]
incoming_branches.append((text_eq(received(), text_block("off")),
                          set_text("LblEstado", text_block("Todo apagado"))))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "StringsReceived",
                      if_chain(incoming_branches,
                               else_do=set_text("LblEstado", received()))))

decl = block("global_declaration",
             '<field name="NAME">conectado</field>'
             f'<value name="VALUE">{bool_block(False)}</value>',
             x=0, y=0)

BKY = (
    '<xml xmlns="https://developers.google.com/blockly/xml">'
    + decl
    + "".join(blocks)
    + f'<yacodeblocks {XMLNS} ya-version="{YA_VERSION}" '
      f'language-version="{BLOCKS_LANGUAGE_VERSION}"></yacodeblocks>'
    + "</xml>"
)

# =============================================================================
# Package
# =============================================================================

PROPS = f"""main=appinventor.ai_herbie.Herbie.Screen1
name=Herbie
assets=../assets
source=../src
build=../build
versioncode=1
versionname=1.0
useslocation=False
aname=Herbie
sizing=Responsive
showlistsasjson=True
actionbar=False
theme=Classic
color.primary={BG}
color.primary.dark={SURFACE}
color.accent={OK}
"""


def fetch_aix() -> pathlib.Path:
    cache = pathlib.Path(tempfile.gettempdir()) / "edu.mit.appinventor.ble.aix"
    if not cache.exists():
        print(f"descargando {AIX_URL}")
        urllib.request.urlretrieve(AIX_URL, cache)
    return cache


def add_extension(z: zipfile.ZipFile, aix: pathlib.Path) -> None:
    """Expand the .aix exactly like App Inventor stores it in a project."""
    with zipfile.ZipFile(aix) as ext:
        for item in ext.namelist():
            if item.endswith("/"):
                continue
            z.writestr("assets/external_comps/" + item, ext.read(item))


def build_probe(out: pathlib.Path, with_ble: bool = False) -> None:
    """Minimal project: one Screen, one Label (and optionally one BluetoothLE).

    Diagnostic only. Probe A (no extension) proves the container. Probe B adds
    the bundled extension and the component, which is the only remaining
    difference from the real app when A already opens.
    """
    comps = [{
        "$Name": "Label1", "$Type": "Label", "$Version": str(V_LABEL),
        "Text": "Si ves esto, el formato del .aia está bien", "Uuid": "1",
    }]
    if with_ble:
        comps.append({
            "$Name": "BluetoothLE1", "$Type": BLE_TYPE, "$Version": BLE_SCM_VERSION,
            "Uuid": "2",
        })

    probe_json = {
        "authURL": ["*UNKNOWN*", "localhost"],
        "YaVersion": str(YA_VERSION),
        "Source": "Form",
        "Properties": {
            "$Name": "Screen1", "$Type": "Form", "$Version": str(V_FORM),
            "AppName": "Sonda", "Title": "Sonda", "Uuid": "0",
            "$Components": comps,
        },
    }
    scm = "#|\n$JSON\n" + json.dumps(probe_json, ensure_ascii=False, separators=(",", ":")) + "\n|#"
    bky = ('<xml xmlns="https://developers.google.com/blockly/xml">'
           f'<yacodeblocks {XMLNS} ya-version="{YA_VERSION}" '
           f'language-version="{BLOCKS_LANGUAGE_VERSION}"></yacodeblocks></xml>')
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("youngandroidproject/project.properties",
                   PROPS.replace("Herbie", "Sonda"))
        z.writestr("src/appinventor/ai_herbie/Sonda/Screen1.scm", scm)
        z.writestr("src/appinventor/ai_herbie/Sonda/Screen1.bky", bky)
        if with_ble:
            add_extension(z, fetch_aix())
    print(f"{out.name}: sonda {'con extensión BLE' if with_ble else 'sin extensión'}, "
          f"{out.stat().st_size // 1024} KB")



KEEP_PROPS = {"Text", "TextColor", "BackgroundColor", "FontSize", "FontBold", "Width"}


def stripped(props: dict) -> dict:
    """Same tree, only properties the probes already proved harmless."""
    out = {}
    for k, v in props.items():
        if k == "$Components":
            out[k] = [stripped(c) for c in v]
        elif k.startswith("$") or k == "Uuid":
            out[k] = v
        elif k in KEEP_PROPS:
            out[k] = v
    return out


def package(out: pathlib.Path, scm: dict, bky: str, name: str, ext: bool,
            root: str = "Herbie") -> None:
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("youngandroidproject/project.properties",
                   PROPS.replace("Herbie", name))
        z.writestr(f"src/appinventor/ai_herbie/{root}/Screen1.scm",
                   "#|\n$JSON\n" + json.dumps(scm, ensure_ascii=False,
                                               separators=(",", ":")) + "\n|#")
        z.writestr(f"src/appinventor/ai_herbie/{root}/Screen1.bky", bky)
        if ext:
            add_extension(z, fetch_aix())
    print(f"{out.name}: {out.stat().st_size // 1024} KB")


def build_bisect() -> None:
    """Two probes: full UI without blocks, and full UI with only safe props."""
    empty_bky = ('<xml xmlns="https://developers.google.com/blockly/xml">'
                 f'<yacodeblocks {XMLNS} ya-version="{YA_VERSION}" '
                 f'language-version="{BLOCKS_LANGUAGE_VERSION}"></yacodeblocks></xml>')

    # P1: identical to herbie.aia except the blocks file is empty.
    package(HERE / "p1-ui.aia", SCM_JSON, empty_bky, "Herbie", True)

    # P2: same UI, children reduced to the properties probe-bt already loaded.
    p2 = json.loads(json.dumps(SCM_JSON))
    p2["Properties"] = stripped(p2["Properties"])
    package(HERE / "p2-ui-safe.aia", p2, empty_bky, "Herbie", True)

    # P3: only add a Clock to the working probe -> is it the Clock?
    p3 = {
        "authURL": ["*UNKNOWN*", "localhost"], "YaVersion": str(YA_VERSION),
        "Source": "Form",
        "Properties": {
            "$Name": "Screen1", "$Type": "Form", "$Version": str(V_FORM),
            "AppName": "P3", "Title": "P3", "Uuid": "0",
            "$Components": [
                {"$Name": "Label1", "$Type": "Label", "$Version": str(V_LABEL),
                 "Text": "P3", "Uuid": "1"},
                {"$Name": "BluetoothLE1", "$Type": BLE_TYPE,
                 "$Version": BLE_SCM_VERSION, "Uuid": "2"},
                {"$Name": "Clock1", "$Type": "Clock", "$Version": str(V_CLOCK),
                 "TimerInterval": "5000", "TimerEnabled": "True", "Uuid": "3"},
            ],
        },
    }
    package(HERE / "p3-clock.aia", p3, empty_bky, "P3", True)

    # P4: only add one arrangement holding one Button -> is it that nesting?
    p4 = {
        "authURL": ["*UNKNOWN*", "localhost"], "YaVersion": str(YA_VERSION),
        "Source": "Form",
        "Properties": {
            "$Name": "Screen1", "$Type": "Form", "$Version": str(V_FORM),
            "AppName": "P4", "Title": "P4", "Uuid": "0",
            "$Components": [
                {"$Name": "BluetoothLE1", "$Type": BLE_TYPE,
                 "$Version": BLE_SCM_VERSION, "Uuid": "2"},
                {"$Name": "Fila1", "$Type": "HorizontalArrangement",
                 "$Version": str(V_HARR), "Width": "-2", "Uuid": "3",
                 "$Components": [
                     {"$Name": "BtnLA", "$Type": "Button", "$Version": str(V_BUTTON),
                      "Text": "LUZ ALTA", "Width": "-2", "Uuid": "4"},
                 ]},
            ],
        },
    }
    package(HERE / "p4-arrangement.aia", p4, empty_bky, "P4", True)


def main() -> int:
    aix = fetch_aix()
    scm = "#|\n$JSON\n" + json.dumps(SCM_JSON, ensure_ascii=False, separators=(",", ":")) + "\n|#"
    root = "src/appinventor/ai_herbie/Herbie"

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("youngandroidproject/project.properties", PROPS)
        z.writestr(f"{root}/Screen1.scm", scm)
        z.writestr(f"{root}/Screen1.bky", BKY)
        # Extension, expanded exactly like App Inventor stores it.
        add_extension(z, aix)

    print(f"{OUT.name}: {OUT.stat().st_size // 1024} KB, "
          f"{len(blocks)} handlers, {len(COMMANDS)} comandos")
    build_probe(OUT.with_name("probe.aia"))
    build_probe(OUT.with_name("probe-bt.aia"), with_ble=True)
    build_bisect()
    return 0


if __name__ == "__main__":
    sys.exit(main())
