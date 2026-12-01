#!/usr/bin/env python3
"""Build derbie.aia from source.

The .aia is a ZIP of App Inventor's own project format, so the app is
generated here instead of being clicked together in the browser. That keeps
the app diffable and regenerable:

    uv run python apps/mobile/build_aia.py

Formats were taken from real projects in mit-cml/appinventor-sources and from
the official version constants (YaVersion.java, component descriptors), so the
numbers below are the ones App Inventor 240 / BLE extension 20240822 expect.

Output: apps/mobile/derbie.aia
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
OUT = HERE / "derbie.aia"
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
DEVICE = "Derbie"

# Oldest log lines fall off past this many characters: the panel shows the
# newest first, so clipping the tail only drops history nobody is looking at.
LOG_MAX = 1200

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


def label(name, text, size, color=MUTED, bold=False, width=None, height=None,
          visible=None):
    p = {"Text": text, "FontSize": size, "TextColor": color}
    if bold:
        p["FontBold"] = "True"
    if width is not None:
        p["Width"] = width
    if height is not None:
        p["Height"] = height
    if visible is not None:
        p["Visible"] = visible
    return Comp(name, "Label", V_LABEL, **p)


def spacer(name, width, height):
    """An empty fixed-size Label: App Inventor has no padding/margin property."""
    return Comp(name, "Label", V_LABEL, Text="", Width=width, Height=height,
                BackgroundColor=BG)


def button(name, text, size, height=None, width=None, bold=True,
           bg=SURFACE, fg=TEXT):
    # Shape is stored as the choice value, not the label: 0 default, 1 rounded,
    # 2 rectangular, 3 oval. "rounded" here silently kills the whole form.
    p = {"Text": text, "FontSize": size, "TextColor": fg, "BackgroundColor": bg,
         "Shape": "1"}
    if bold:
        p["FontBold"] = "True"
    if height is not None:
        p["Height"] = height
    if width is not None:
        p["Width"] = width
    return Comp(name, "Button", V_BUTTON, **p)


def harr(name, height=None):
    p = {"Width": -2, "AlignVertical": 2, "BackgroundColor": BG}
    if height is not None:
        p["Height"] = height
    return Comp(name, "HorizontalArrangement", V_HARR, **p)


def varr(name):
    return Comp(name, "VerticalArrangement", V_VARR, Width=-2, Height=-2,
                BackgroundColor=BG)


screen = Comp("Screen1", "Form", V_FORM, uuid=0,
              AppName="Derbie", Title="Derbie", Sizing="Responsive",
              Theme="AppTheme", ScreenOrientation="landscape",
              ShowStatusBar="False", Scrollable="False", BackgroundColor=BG,
              # Hidden Screen properties: without these the AppTheme ActionBar
              # (the indigo strip with the overflow menu) is drawn anyway.
              ActionBar="False", TitleVisible="False")

header = harr("ArrHeader", height=46)
header.add(
    label("LblMarca", "Derbie", 18, TEXT, bold=True),
    label("LblEstado", "Conectando…", 12, MUTED, width=-2),
    label("LblDotVerde", "●", 16, OK, visible="False"),
    label("LblDotGris", "●", 16, DOT_OFF, visible="True"),
    button("btnApagar", "APAGAR", 12, height=32, bg=SURFACE, fg=MUTED),
    button("btnConectar", "CONECTAR", 12, height=32, bg=TEXT, fg="&HFF0B1420"),
    button("btnLog", "LOG", 10, height=28, bg=SURFACE, fg=MUTED),
)

rows = varr("ArrFilas")

# Row 1: lights (3 big cards, exclusive on the board side)
row1 = harr("Fila1", height=-2)
row1.add(label("LblSec1", "LUCES", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[:3]:
    row1.add(button(f"btn{cid.upper()}", cap, 18, width=-2, height=-2))

# Row 2: guiñadores (4 cards)
row2 = harr("Fila2", height=-2)
row2.add(label("LblSec2", "GUIÑADORES", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[3:7]:
    row2.add(button(f"btn{cid.upper()}", cap, 13, width=-2, height=-2))

# Row 3: motor y otros (4 cards)
row3 = harr("Fila3", height=-2)
row3.add(label("LblSec3", "MOTOR Y OTROS", 10, MUTED, width=84))
for cid, cap, _ in COMMANDS[7:]:
    row3.add(button(f"btn{cid.upper()}", cap, 13, width=-2, height=-2))

rows.add(row1, row2, row3)

# Log panel. It replaces the grid while open: a Form stacks its children, so
# there is no real overlay — hiding ArrFilas is what makes room. The header
# (and therefore the LOG button) stays visible.
arr_log = Comp("ArrLog", "VerticalArrangement", V_VARR, Width=-2, Height=-2,
               BackgroundColor=BG, Visible="False")
fila_log = harr("FilaLog", height=30)
fila_log.add(
    label("LblLogTitulo", "REGISTRO", 10, MUTED, width=-2),
    button("btnLimpiar", "LIMPIAR", 10, height=28, bg=SURFACE, fg=MUTED),
    button("btnCerrar", "CERRAR", 10, height=28, bg=SURFACE, fg=MUTED),
)
arr_log.add(fila_log, label("LblLog", "", 11, TEXT, width=-2, height=-2))

# Global padding, matching mockup.html's .screen { padding: 12px 14px }. There
# is no padding property in App Inventor, so the inset is spacer Labels around
# one column that holds the header, the grid and the log.
col = varr("ArrCol")
col.add(header, spacer("SpacerHead", -2, 8), rows, arr_log)

shell = harr("ArrShell", height=-2)
shell.add(spacer("SpacerIzq", 14, -2), col, spacer("SpacerDer", 14, -2))

root = varr("ArrRoot")
root.add(spacer("SpacerTop", -2, 12), shell, spacer("SpacerBottom", -2, 12))
screen.add(root)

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


def join_(*parts):
    adds = "".join(f'<value name="ADD{i}">{b}</value>' for i, b in enumerate(parts))
    return block("text_join", f'<mutation {XMLNS} items="{len(parts)}"></mutation>{adds}')


def text_length(b):
    return block("text_length", f'<value name="VALUE">{b}</value>')


def text_segment(b, start, length):
    return block("text_segment",
                 f'<value name="TEXT">{b}</value>'
                 f'<value name="START">{start}</value>'
                 f'<value name="LENGTH">{length}</value>')


def gt(a, b):
    return block("math_compare",
                 f'<field name="OP">GT</field>'
                 f'<value name="A">{a}</value><value name="B">{b}</value>')


def not_(cond):
    return block("logic_negate", f'<value name="BOOL">{cond}</value>')


def set_prop(inst, ctype, prop, value):
    mut = (f'<mutation {XMLNS} component_type="{ctype}" set_or_get="set" '
           f'property_name="{prop}" is_generic="false" instance_name="{inst}"></mutation>')
    return block("component_set_get",
                 f'{mut}<field name="COMPONENT_SELECTOR">{inst}</field>'
                 f'<field name="PROP">{prop}</field>'
                 f'<value name="VALUE">{value}</value>')


def set_text(inst, value, ctype="Label"):
    return set_prop(inst, ctype, "Text", value)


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
        set_visible("btnConectar", bool_block(not connected), ctype="Button"),
        set_text("LblEstado", text_block(status)),
    )


# --- log panel ---------------------------------------------------------------

def now_text():
    return call("Clock1", "Clock", "FormatDateTime",
                call("Clock1", "Clock", "Now"), text_block("HH:mm:ss"))


def log_linea(msg_block):
    """Prepend a timestamped line to global registro and mirror it in the panel."""
    return seq(
        set_var("global registro",
                join_(now_text(), text_block("  "), msg_block,
                      text_block("\n"), get_var("global registro"))),
        if_chain([(gt(text_length(get_var("global registro")), num_block(LOG_MAX)),
                   set_var("global registro",
                           text_segment(get_var("global registro"),
                                        num_block(1), num_block(LOG_MAX))))]),
        set_text("LblLog", get_var("global registro")),
    )


def send_cmd(cid: str):
    """Write the command, but say so in the log instead of writing into the void."""
    return if_chain(
        [(get_var("global conectado"),
          seq(write_cmd(cid), log_linea(text_block(f"→ {cid} enviado"))))],
        else_do=log_linea(text_block(f"→ {cid} NO enviado (sin enlace)")),
    )


def open_log():
    return seq(
        set_var("global logAbierto", bool_block(True)),
        set_visible("ArrFilas", bool_block(False), ctype="VerticalArrangement"),
        set_visible("ArrLog", bool_block(True), ctype="VerticalArrangement"),
        set_text("btnLog", text_block("CERRAR"), ctype="Button"),
    )


def close_log():
    return seq(
        set_var("global logAbierto", bool_block(False)),
        set_visible("ArrFilas", bool_block(True), ctype="VerticalArrangement"),
        set_visible("ArrLog", bool_block(False), ctype="VerticalArrangement"),
        set_text("btnLog", text_block("LOG"), ctype="Button"),
    )


blocks = []

# App start: show the disconnected UI and try the first connection.
blocks.append(handler("Screen1", "Form", "Initialize", seq(
    set_var("global conectado", bool_block(False)),
    set_visible("LblDotVerde", bool_block(False)),
    set_visible("LblDotGris", bool_block(True)),
    set_visible("btnConectar", bool_block(True), ctype="Button"),
    set_text("LblEstado", text_block("Conectando…")),
    log_linea(text_block("app iniciada")),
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
    log_linea(text_block("enlace establecido")),
    call("BluetoothLE1", BLE_TYPE, "RegisterForStrings",
         text_block(SERVICE), text_block(TX), bool_block(False)),
)))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "Disconnected", seq(
    link_ui(False, "Sin conexión"),
    log_linea(text_block("enlace caído")),
)))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "ConnectionFailed", seq(
    link_ui(False, "No se pudo conectar"),
    log_linea(text_block("conexión fallida")),
)))

blocks.append(handler("btnConectar", "Button", "Click", seq(
    set_text("LblEstado", text_block("Conectando…")),
    connect_call(),
)))

# One handler per command button.
for cid, _, _ in COMMANDS:
    blocks.append(handler(f"btn{cid.upper()}", "Button", "Click", send_cmd(cid)))

# "Apagar" is a local action: the board has no such registry id.
blocks.append(handler("btnApagar", "Button", "Click", send_cmd("off")))

# Log panel controls.
blocks.append(handler("btnLog", "Button", "Click", if_chain(
    [(get_var("global logAbierto"), close_log())], else_do=open_log())))

blocks.append(handler("btnCerrar", "Button", "Click", close_log()))

blocks.append(handler("btnLimpiar", "Button", "Click", seq(
    set_var("global registro", text_block("")),
    set_text("LblLog", text_block("")),
)))

# The board pushes the active command; the header mirrors it.
# A fresh select-item block per branch: Blockly requires unique block ids.
def received():
    return select_item(get_var("stringValues"), num_block(1))


incoming_branches = [(text_eq(received(), text_block(cid)), seq(
    set_text("LblEstado", text_block(nam)),
    log_linea(join_(text_block("← "), text_block(cid), text_block(f" ({nam})"))),
)) for cid, _, nam in COMMANDS]
incoming_branches.append((text_eq(received(), text_block("off")), seq(
    set_text("LblEstado", text_block("Todo apagado")),
    log_linea(text_block("← off (todo apagado)")),
)))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "StringsReceived",
                      if_chain(incoming_branches, else_do=seq(
                          set_text("LblEstado", received()),
                          log_linea(join_(text_block("← "), received(),
                                          text_block(" (desconocido)"))),
                      ))))

decl = block("global_declaration",
             '<field name="NAME">conectado</field>'
             f'<value name="VALUE">{bool_block(False)}</value>',
             x=0, y=0)

decl_registro = block("global_declaration",
                      '<field name="NAME">registro</field>'
                      f'<value name="VALUE">{text_block("")}</value>',
                      x=0, y=120)

decl_log = block("global_declaration",
                 '<field name="NAME">logAbierto</field>'
                 f'<value name="VALUE">{bool_block(False)}</value>',
                 x=0, y=240)

BKY = (
    '<xml xmlns="https://developers.google.com/blockly/xml">'
    + decl + decl_registro + decl_log
    + "".join(blocks)
    + f'<yacodeblocks {XMLNS} ya-version="{YA_VERSION}" '
      f'language-version="{BLOCKS_LANGUAGE_VERSION}"></yacodeblocks>'
    + "</xml>"
)

# =============================================================================
# Package
# =============================================================================

PROPS = f"""main=appinventor.ai_derbie.Derbie.Screen1
name=Derbie
assets=../assets
source=../src
build=../build
versioncode=1
versionname=1.0
useslocation=False
aname=Derbie
sizing=Responsive
showlistsasjson=True
actionbar=False
theme=AppTheme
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


def components(node: dict):
    """Walk the Screen1 JSON tree, including non-visible components."""
    yield node
    for child in node.get("$Components", []):
        yield from components(child)


def validate(scm: dict, bky: str) -> None:
    """Catch what App Inventor would only show as a red or missing block.

    The project cannot be imported from here, so the cheap invariants are
    checked at build time instead: unique ids, existing components, matching
    component types.
    """
    import xml.etree.ElementTree as ET

    tree = ET.fromstring(bky)

    def local(el):
        return el.tag.rsplit("}", 1)[-1]

    blocks_el = [el for el in tree.iter() if local(el) == "block"]
    ids = [b.get("id") for b in blocks_el]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise SystemExit(f"ids de bloque repetidos: {dupes[:5]}")

    nodes = list(components(scm["Properties"]))
    comps = {n["$Name"]: n["$Type"] for n in nodes}
    uuids = [n["Uuid"] for n in nodes]
    dupes = sorted({u for u in uuids if uuids.count(u) > 1})
    if dupes:
        raise SystemExit(f"Uuid repetidos: {dupes}")

    bad = []
    for mut in (el for el in tree.iter() if local(el) == "mutation"):
        inst, ctype = mut.get("instance_name"), mut.get("component_type")
        if not inst:
            continue                       # mutators of text_join/lists_*
        if inst not in comps:
            bad.append(f"{inst} no existe")
        elif comps[inst] != ctype:
            bad.append(f"{inst} es {comps[inst]}, el bloque dice {ctype}")
    for field in (el for el in tree.iter() if local(el) == "field"):
        if field.get("name") == "COMPONENT_SELECTOR":
            if field.text not in comps:
                bad.append(f"{field.text} no existe")
    if bad:
        raise SystemExit("bloques inválidos: " + "; ".join(sorted(set(bad))))

    print(f"check: {len(ids)} bloques, {len(comps)} componentes, ids únicos")


def main() -> int:
    aix = fetch_aix()
    scm = "#|\n$JSON\n" + json.dumps(SCM_JSON, ensure_ascii=False, separators=(",", ":")) + "\n|#"
    root = "src/appinventor/ai_derbie/Derbie"
    validate(SCM_JSON, BKY)

    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("youngandroidproject/project.properties", PROPS)
        z.writestr(f"{root}/Screen1.scm", scm)
        z.writestr(f"{root}/Screen1.bky", BKY)
        # Extension, expanded exactly like App Inventor stores it.
        add_extension(z, aix)

    print(f"{OUT.name}: {OUT.stat().st_size // 1024} KB, "
          f"{len(blocks)} handlers, {len(COMMANDS)} comandos")
    return 0


if __name__ == "__main__":
    sys.exit(main())
