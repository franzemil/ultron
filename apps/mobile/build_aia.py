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
V_CLOCK, V_NOTIFIER, V_ACTIVITYSTARTER = 4, 6, 3
# ^ ActivityStarter must be >= 3: its upgrader key 3 is "ai1CantDoUpgrade",
#   and Blockly.Versioning.applyUpgrader THROWS on that string. A stored
#   version below a key makes the blocks editor refuse to load the screen.
#   Same trap: Button key 2, Label key 2, Notifier key 2.
# External components are registered by their descriptor "name" (ComponentDatabase
# puts them under component.getName()), so $Type must be the simple class name.
BLE_TYPE = "BluetoothLE"
NOTIFIER_TYPE = "Notifier"
ACTIVITYSTARTER_TYPE = "ActivityStarter"
# Stored version 1 on purpose: the upgrader only throws when a file claims to be
# newer than the installed component, and it re-stamps the real version on load.
BLE_SCM_VERSION = "1"

# --- protocol, must match the ESP32 sketch ------------------------------------
SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"   # Nordic UART Service
RX = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"        # phone -> board (write)
TX = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"        # board -> phone (notify)
DEVICE = "Derbie"

# Shown in the log on startup and used as the APK version name, so it is
# obvious which build is running on the phone.
APP_VERSION = "1.4"

# Oldest log lines fall off past this many characters: the panel shows the
# newest first, so clipping the tail only drops history nobody is looking at.
LOG_MAX = 1200

# ConnectToDeviceWithServiceAndName scans before it connects, and the BLE
# extension only times out the connect half (ConnectionTimeout). Four 5 s
# ticks is the app-side watchdog over the whole attempt.
TICK_MS = 5000
ESPERA_TICKS = 4
ESPERA_SEG = TICK_MS * ESPERA_TICKS // 1000
# The BLE extension's own timeout for the connect half, in seconds.
CONNECT_TIMEOUT = 8

# The extension has no ErrorOccurred/permission event (`ConnectionFailed`
# carries no reason), so the dialog reason is composed here. Plain single-line
# text on purpose: no dependency on the multiline text block.
MSJ_TIMEOUT = (
    f"Tiempo agotado ({ESPERA_SEG} s): no se encontró el tablero «Derbie». "
    "Revisa que el Bluetooth esté encendido, que el tablero esté encendido y "
    "cerca, y que la app tenga el permiso de Dispositivos cercanos. "
    "Pulsa RECONECTAR para volver a intentarlo."
)
MSJ_RECHAZADA = (
    f"El tablero «Derbie» no respondió a la conexión ({CONNECT_TIMEOUT} s). "
    "Puede estar apagado, fuera de rango o conectado a otro teléfono "
    "(o a «ultron listen»). Pulsa RECONECTAR para volver a intentarlo."
)

# --- palette ------------------------------------------------------------------
BG = "&HFF0F1116"
SURFACE = "&HFF1A1E26"
TEXT = "&HFFE8ECF2"
MUTED = "&HFF8A93A5"
OK = "&HFF3DDC84"
ERR = "&HFFFF6B6B"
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
col.add(header, label("LblAviso", "", 10, ERR, width=-2, visible="False"),
        spacer("SpacerHead", -2, 8), rows, arr_log)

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
           NullTerminateStrings="True", ConnectionTimeout=CONNECT_TIMEOUT)
clock = Comp("Clock1", "Clock", V_CLOCK, TimerInterval=TICK_MS,
             TimerEnabled="True")
# Second clock only shows the queued dialog. Kept apart from Clock1 so a bad
# Notifier block cannot take the watchdog down with it.
aviso = Comp("Clock2", "Clock", V_CLOCK, TimerInterval=1000, TimerEnabled="True")
notifier = Comp("Notifier1", NOTIFIER_TYPE, V_NOTIFIER)
# Only used to open the system Bluetooth settings when the adapter is off.
starter = Comp("ActivityStarter1", ACTIVITYSTARTER_TYPE, V_ACTIVITYSTARTER,
               Action="android.settings.BLUETOOTH_SETTINGS")
screen.add(ble, clock, aviso, notifier, starter)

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


def text_contains(text, piece):
    return block("text_contains",
                 f'<mutation {XMLNS} mode="CONTAINS"></mutation>'
                 f'<value name="TEXT">{text}</value>'
                 f'<value name="PIECE">{piece}</value>')


def gt(a, b):
    return block("math_compare",
                 f'<field name="OP">GT</field>'
                 f'<value name="A">{a}</value><value name="B">{b}</value>')


def gte(a, b):
    return block("math_compare",
                 f'<field name="OP">GTE</field>'
                 f'<value name="A">{a}</value><value name="B">{b}</value>')


def math_add(a, b):
    # AI2 has no "arithmetic" block: math_add is variadic (mutator + NUM0..).
    return block("math_add",
                 f'<mutation {XMLNS} items="2"></mutation>'
                 f'<value name="NUM0">{a}</value><value name="NUM1">{b}</value>')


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


def set_enabled(inst, value):
    return set_prop(inst, "Button", "Enabled", bool_block(value))


def set_comandos(enabled: bool):
    """Enable/disable the 11 command buttons plus APAGAR (blocked until linked)."""
    return seq(*[set_enabled(f"btn{cid.upper()}", enabled) for cid, _, _ in COMMANDS],
               set_enabled("btnApagar", enabled))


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


def event_param(name):
    """Event argument getter: the eventparam mutation is required by AI2."""
    return block("lexical_variable_get",
                 f'<mutation {XMLNS}><eventparam name="{name}"></eventparam></mutation>'
                 f'<field name="VAR">{name}</field>')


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
        set_comandos(connected),
        set_var("global conectado", bool_block(connected)),
        set_visible("LblDotVerde", bool_block(connected)),
        set_visible("LblDotGris", bool_block(not connected)),
        set_visible("btnConectar", bool_block(not connected), ctype="Button"),
        set_text("LblEstado", text_block(status)),
    )


# --- log panel ---------------------------------------------------------------

def now_text():
    # FormatTime is the oldest, simplest Clock formatter (no pattern parsing).
    return call("Clock1", "Clock", "FormatTime",
                call("Clock1", "Clock", "Now"))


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


# --- connection window -------------------------------------------------------

def encolar_aviso(title: str, message: str):
    """Queue the dialog for Clock2; Clock1 never touches the Notifier."""
    return seq(
        set_var("global avisoTexto", text_block(message)),
        set_var("global avisoTitulo", text_block(title)),
        set_var("global avisar", bool_block(True)),
    )


def abrir_ventana(status: str, conectar=True):
    """Start a bounded attempt window: watchdog ticks are counted from here."""
    body = seq(
        set_var("global buscando", bool_block(True)),
        set_var("global espera", num_block(0)),
        set_var("global avisar", bool_block(False)),
        set_visible("LblAviso", bool_block(False)),
        set_text("btnConectar", text_block("CONECTAR"), ctype="Button"),
        set_text("LblEstado", text_block(status)),
    )
    return seq(body, connect_call()) if conectar else body


# --- Bluetooth gate ----------------------------------------------------------

def pedir_bluetooth():
    """Block the panel and ask to turn Bluetooth on (then open system settings)."""
    return seq(
        set_var("global buscando", bool_block(False)),
        set_var("global avisar", bool_block(False)),
        link_ui(False, "Bluetooth apagado"),
        set_text("btnConectar", text_block("RECONECTAR"), ctype="Button"),
        set_visible("LblAviso", bool_block(True)),
        set_text("LblAviso",
                 text_block("Bluetooth apagado · actívalo para continuar")),
        call("Notifier1", NOTIFIER_TYPE, "ShowChooseDialog",
             text_block("Bluetooth está apagado. Actívalo para conectar con Derbie."),
             text_block("Bluetooth"),
             text_block("ACTIVAR"), text_block("AHORA NO"), bool_block(False)),
        log_linea(text_block("bluetooth apagado")),
    )


blocks = []

# App start: show the disconnected UI and try the first connection.
# LblMarca carries the version on purpose: if the brand does not read
# "Derbie v1.4", this event (or the whole build) is stale.
blocks.append(handler("Screen1", "Form", "Initialize", seq(
    set_text("LblMarca", text_block(f"Derbie v{APP_VERSION}")),
    set_var("global conectado", bool_block(False)),
    set_comandos(False),
    set_visible("LblDotVerde", bool_block(False)),
    set_visible("LblDotGris", bool_block(True)),
    set_visible("btnConectar", bool_block(True), ctype="Button"),
    # State first: if anything below fails, the watchdog is already armed.
    abrir_ventana("Conectando…"),
    # Toast on every launch while we chase this bug: it proves events run.
    call("Notifier1", NOTIFIER_TYPE, "ShowAlert",
         text_block(f"Derbie v{APP_VERSION}")),
    log_linea(text_block(f"app iniciada v{APP_VERSION}")),
)))

# Watchdog. ConnectToDeviceWithServiceAndName scans first and the extension
# only times out the connect half, so a missing board would hang "Conectando…"
# forever: four ticks without a link end the window and tell the user.
blocks.append(handler("Clock1", "Clock", "Timer", if_chain([
    (not_(get_var("global conectado")), if_chain([
        (get_var("global buscando"), seq(
            set_var("global espera",
                    math_add(get_var("global espera"), num_block(1))),
            if_chain(
                [(gte(get_var("global espera"), num_block(ESPERA_TICKS)), seq(
                    set_var("global buscando", bool_block(False)),
                    set_text("LblEstado", text_block("Sin respuesta")),
                    set_text("btnConectar", text_block("RECONECTAR"),
                             ctype="Button"),
                    set_visible("LblAviso", bool_block(True)),
                    set_text("LblAviso", text_block(
                        f"Sin respuesta en {ESPERA_SEG} s · pulsa RECONECTAR")),
                    set_comandos(False),
                    encolar_aviso("Sin conexión", MSJ_TIMEOUT),
                    log_linea(text_block(f"tiempo agotado ({ESPERA_SEG} s)")),
                ))],
                else_do=seq(
                    set_text("LblEstado", join_(
                        text_block("Conectando… ("), get_var("global espera"),
                        text_block(f"/{ESPERA_TICKS})"))),
                    connect_call(),
                ),
            ),
        )),
    ])),
])))

# Dialog pump. Isolated on its own clock: if Notifier1 is broken, only this
# handler dies — the watchdog, countdown and red banner still work.
blocks.append(handler("Clock2", "Clock", "Timer", if_chain([
    (get_var("global avisar"), seq(
        set_var("global avisar", bool_block(False)),
        call("Notifier1", NOTIFIER_TYPE, "ShowMessageDialog",
             get_var("global avisoTexto"), get_var("global avisoTitulo"),
             text_block("ACEPTAR")),
    )),
])))

# Bluetooth off: the extension dispatches ERROR_BLUETOOTH_LE_NOT_ENABLED with
# "BluetoothLE is not enabled!" (it already tried the system enable prompt).
# No timer involved, so this works even if the Clock watchdog is misbehaving.
blocks.append(handler("Screen1", "Form", "ErrorOccurred", if_chain([
    (text_contains(event_param("message"), text_block("not enabled")),
     pedir_bluetooth()),
], else_do=seq(
    set_visible("LblAviso", bool_block(True)),
    set_text("LblAviso", text_block("Error de conexión · mira el registro")),
    log_linea(join_(text_block("error: "), event_param("message"))),
))))

# ACTIVAR opens the system Bluetooth screen; ANY other answer leaves the app
# blocked until RECONECTAR.
blocks.append(handler("Notifier1", NOTIFIER_TYPE, "AfterChoosing", if_chain([
    (text_eq(event_param("choice"), text_block("ACTIVAR")), seq(
        log_linea(text_block("bluetooth: abriendo ajustes")),
        call("ActivityStarter1", ACTIVITYSTARTER_TYPE, "StartActivity"),
    )),
], else_do=log_linea(text_block("bluetooth: no activado")))))

blocks.append(handler("ActivityStarter1", ACTIVITYSTARTER_TYPE, "AfterActivity",
                      abrir_ventana("Conectando…")))

blocks.append(handler("ActivityStarter1", ACTIVITYSTARTER_TYPE, "ActivityCanceled",
                      abrir_ventana("Conectando…")))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "Connected", seq(
    set_var("global buscando", bool_block(False)),
    set_var("global espera", num_block(0)),
    set_visible("LblAviso", bool_block(False)),
    link_ui(True, "Conectado"),
    set_text("btnConectar", text_block("CONECTAR"), ctype="Button"),
    call("BluetoothLE1", BLE_TYPE, "RegisterForStrings",
         text_block(SERVICE), text_block(TX), bool_block(False)),
    log_linea(text_block("enlace establecido")),
)))

blocks.append(handler("BluetoothLE1", BLE_TYPE, "Disconnected", seq(
    link_ui(False, "Reconectando…"),
    abrir_ventana("Reconectando…", conectar=False),
    log_linea(text_block("enlace caído")),
)))

# ConnectionTimeout (8 s) turns a found-but-deaf board into this event, which
# is a different reason than "never found": say so.
blocks.append(handler("BluetoothLE1", BLE_TYPE, "ConnectionFailed", seq(
    set_var("global buscando", bool_block(False)),
    set_var("global espera", num_block(0)),
    link_ui(False, "Sin conexión"),
    set_text("btnConectar", text_block("RECONECTAR"), ctype="Button"),
    set_visible("LblAviso", bool_block(True)),
    set_text("LblAviso", text_block("Conexión fallida · pulsa RECONECTAR")),
    encolar_aviso("Sin conexión", MSJ_RECHAZADA),
    log_linea(text_block("conexión fallida")),
)))

blocks.append(handler("btnConectar", "Button", "Click", seq(
    abrir_ventana("Conectando…"),
    log_linea(text_block("reintento manual")),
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

decl_buscando = block("global_declaration",
                      '<field name="NAME">buscando</field>'
                      f'<value name="VALUE">{bool_block(False)}</value>',
                      x=0, y=360)

decl_espera = block("global_declaration",
                    '<field name="NAME">espera</field>'
                    f'<value name="VALUE">{num_block(0)}</value>',
                    x=0, y=480)

decl_avisar = block("global_declaration",
                    '<field name="NAME">avisar</field>'
                    f'<value name="VALUE">{bool_block(False)}</value>',
                    x=0, y=600)

decl_aviso_titulo = block("global_declaration",
                          '<field name="NAME">avisoTitulo</field>'
                          f'<value name="VALUE">{text_block("")}</value>',
                          x=0, y=720)

decl_aviso_texto = block("global_declaration",
                         '<field name="NAME">avisoTexto</field>'
                         f'<value name="VALUE">{text_block("")}</value>',
                         x=0, y=840)

BKY = (
    '<xml xmlns="https://developers.google.com/blockly/xml">'
    + decl + decl_registro + decl_log + decl_buscando + decl_espera
    + decl_avisar + decl_aviso_titulo + decl_aviso_texto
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
versioncode=5
versionname={APP_VERSION}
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


# Every block type the generator is allowed to emit. validate() rejects
# anything else, which is how a typo in a Blockly type name gets caught
# instead of shipping a red block into the project.
BLOCK_TYPES = {
    "global_declaration",
    "lexical_variable_get", "lexical_variable_set",
    "text", "text_join", "text_length", "text_segment",
    "text_compare", "text_contains",
    "math_number", "math_compare", "math_add",
    "logic_boolean", "logic_negate", "controls_if",
    "component_event", "component_method", "component_set_get",
    "lists_create_with", "lists_select_item",
}


# Stored component versions below these keys make Blockly.Versioning throw on
# the "ai1CantDoUpgrade" entry, which shows up as
# "The blocks area did not load properly" and refuses to save.
AI1_TRAP_MIN = {"ActivityStarter": 3, "Button": 2, "Label": 2, "Notifier": 2}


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

    unknown = sorted({b.get("type") for b in blocks_el} - BLOCK_TYPES)
    if unknown:
        raise SystemExit(f"tipos de bloque desconocidos: {unknown}")

    nodes = list(components(scm["Properties"]))
    names = [n["$Name"] for n in nodes]
    dupes = sorted({n for n in names if names.count(n) > 1})
    if dupes:
        raise SystemExit(f"nombres de componente repetidos: {dupes}")
    comps = {n["$Name"]: n["$Type"] for n in nodes}
    for n in nodes:
        floor = AI1_TRAP_MIN.get(n["$Type"])
        if floor is not None and int(n["$Version"]) < floor:
            raise SystemExit(
                f"{n['$Name']} ({n['$Type']}) v{n['$Version']} < {floor}: el "
                "upgrader ai1CantDoUpgrade impide cargar los bloques")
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
