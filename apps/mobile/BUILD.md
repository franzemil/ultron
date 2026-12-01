# Construir Derbie a mano en App Inventor

Ruta sin `.aia`, sin importar nada raro. ~20 minutos de clics.

## 1. Extensión

Descarga `edu.mit.appinventor.ble.aix` de `https://iot.appinventor.mit.edu/assets/resources/edu.mit.appinventor.ble.aix`.

En un proyecto nuevo: **Extensions → Import extension → subir el .aix**.
Después arrastra **BluetoothLE** desde el panel *Extension* a la pantalla.

## 2. Screen1

| Propiedad | Valor |
|---|---|
| AppName | `Derbie` |
| Title | `Derbie` |
| Sizing | Responsive |
| Theme | Classic |
| ScreenOrientation | Landscape |
| ShowStatusBar | desactivado |
| Scrollable | desactivado |
| BackgroundColor | `#0F1116` |
| AlignHorizontal | Center |

## 3. Componentes

Todo con `Shape = rounded` en los botones. `Fill` = Width/Height *Fill parent*.
App Inventor no tiene padding: los `Spacer…` son Labels vacíos con el color de
fondo, y son lo que da el margen de 12/14 px.

```
Screen1
└ ArrRoot              VerticalArrangement   W Fill  H Fill  #0F1116
  ├ SpacerTop          Label ""  W Fill  H 12
  ├ ArrShell           HorizontalArrangement W Fill  H Fill
  │ ├ SpacerIzq        Label ""  W 14  H Fill
  │ ├ ArrCol           VerticalArrangement   W Fill  H Fill
  │ │ ├ ArrHeader      HorizontalArrangement  W Fill  H 46  AlignVertical Center
  │ │ │ ├ LblMarca     Label    "Derbie"    18  bold  #E8ECF2
  │ │ │ ├ LblEstado    Label    "Conectando…"  12  #8A93A5  W Fill
  │ │ │ ├ LblDotVerde  Label    "●"          16  #3DDC84  Visible = no
  │ │ │ ├ LblDotGris   Label    "●"          16  #3A4150  Visible = sí
  │ │ │ ├ btnApagar    Button   "APAGAR"     12  H 32  bg #1A1E26  fg #8A93A5
  │ │ │ ├ btnConectar  Button   "CONECTAR"   12  H 32  bg #E8ECF2  fg #0B1420
  │ │ │ └ btnLog       Button   "LOG"        10  H 28  bg #1A1E26  fg #8A93A5
  │ │ ├ SpacerHead     Label ""  W Fill  H 8
  │ │ ├ ArrFilas        VerticalArrangement  W Fill  H Fill
  │ │ │ ├ Fila1        HorizontalArrangement  W Fill  H Fill
  │ │ │ │ ├ LblSec1    Label "LUCES"       10  W 84      #8A93A5
  │ │ │ │ ├ btnLA      Button "LUZ ALTA"   20  W Fill    bg #1A1E26  fg #E8ECF2
  │ │ │ │ ├ btnLB      Button "LUZ BAJA"   20  W Fill
  │ │ │ │ └ btnLM      Button "LUZ MEDIA"  20  W Fill
  │ │ │ ├ Fila2        HorizontalArrangement  W Fill  H Fill
  │ │ │ │ ├ LblSec2    Label "GUIÑADORES"  10  W 84
  │ │ │ │ ├ btnGI      Button "GUIÑADOR IZQ" 18 W Fill
  │ │ │ │ ├ btnGD      Button "GUIÑADOR DER" 18 W Fill
  │ │ │ │ ├ btnP       Button "PARQUEO"      18 W Fill
  │ │ │ │ └ btnCP      Button "CANCELAR"     18 W Fill
  │ │ │ └ Fila3        HorizontalArrangement  W Fill  H Fill
  │ │ │   ├ LblSec3    Label "MOTOR Y OTROS" 10 W 84
  │ │ │   ├ btnLPB     Button "LIMPIA BAJA" 18  W Fill
  │ │ │   ├ btnLPA     Button "LIMPIA ALTA" 18  W Fill
  │ │ │   ├ btnA       Button "ARRANQUE"    18  W Fill
  │ │ │   └ btnCC      Button "CIERRE"      18  W Fill
  │ │ └ ArrLog         VerticalArrangement  W Fill  H Fill  Visible = no
  │ │   ├ FilaLog      HorizontalArrangement  W Fill  H 30
  │ │   │ ├ LblLogTitulo  Label "REGISTRO"  10  W Fill  #8A93A5
  │ │   │ ├ btnLimpiar    Button "LIMPIAR"  10  H 28  bg #1A1E26  fg #8A93A5
  │ │   │ └ btnCerrar     Button "CERRAR"   10  H 28  bg #1A1E26  fg #8A93A5
  │ │   └ LblLog       Label ""  11  #E8ECF2  W Fill  H Fill
  │ └ SpacerDer        Label ""  W 14  H Fill
  └ SpacerBottom       Label ""  W Fill  H 12

BluetoothLE1 (no visible): NoLocationNeeded ✔  AutoReconnect ✔  NullTerminateStrings ✔
Clock1       (no visible): TimerInterval 5000   TimerEnabled ✔
```

## 4. Bloques

Variables globales: `conectado` (lógico, `false`), `registro` (texto, `""`),
`logAbierto` (lógico, `false`).

**Constantes**
- SERVICIO = `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`
- RX = `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
- TX = `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`
- NOMBRE = `Derbie`

| Evento | Qué hace |
|---|---|
| `Screen1.Initialize` | `conectado=false`; verde oculto, gris visible, `btnConectar` visible, `LblEstado="Conectando…"`; log `app iniciada`; llamar `BluetoothLE1.ConnectToDeviceWithServiceAndName(SERVICIO, NOMBRE)` |
| `Clock1.Timer` | si **no** `conectado`: `LblEstado="Reconectando…"` y llamar `ConnectToDeviceWithServiceAndName` |
| `BluetoothLE1.Connected` | `conectado=true`; verde visible, gris oculto, `btnConectar` oculto, `LblEstado="Conectado"`; log `enlace establecido`; llamar `RegisterForStrings(SERVICIO, TX, false)` |
| `BluetoothLE1.Disconnected` | `conectado=false`; gris visible, verde oculto, `btnConectar` visible, `LblEstado="Sin conexión"`; log `enlace caído` |
| `BluetoothLE1.ConnectionFailed` | igual, con `LblEstado="No se pudo conectar"`; log `conexión fallida` |
| `btnConectar.Click` | `LblEstado="Conectando…"` + `ConnectToDeviceWithServiceAndName` |
| `btnLog.Click` | si `logAbierto` → cerrar; si no → abrir |
| `btnCerrar.Click` | cerrar |
| `btnLimpiar.Click` | `registro=""` + `LblLog.Text=""` |

**Abrir / cerrar el registro** (el panel ocupa el lugar de la parrilla; la
cabecera no se toca):

| | |
|---|---|
| Abrir | `logAbierto=true`; `ArrFilas.Visible=false`; `ArrLog.Visible=true`; `btnLog.Text="CERRAR"` |
| Cerrar | `logAbierto=false`; `ArrFilas.Visible=true`; `ArrLog.Visible=false`; `btnLog.Text="LOG"` |

**Línea de log**: prepend a `registro`
`join(Clock1.FormatDateTime(Clock1.Now, "HH:mm:ss"), "  ", mensaje, "\n", registro)`;
si `length(registro) > 1200` → `registro = segment(registro, 1, 1200)`; luego
`LblLog.Text = registro`.

**Los 11 botones**: `BtnXX.Click` → si `conectado` entonces
`BluetoothLE1.WriteStrings(SERVICIO, RX, false, make a list ("id"))` + log `→ id enviado`;
si no, log `→ id NO enviado (sin enlace)`.

| Botón | id | | Botón | id |
|---|---|---|---|---|
| btnLA | `la` | | btnCP | `cp` |
| btnLB | `lb` | | btnLPB | `lpb` |
| btnLM | `lm` | | btnLPA | `lpa` |
| btnGI | `gi` | | btnA | `a` |
| btnGD | `gd` | | btnCC | `cc` |
| btnP | `p` | | btnApagar | `off` |

**`BluetoothLE1.StringsReceived`**: `si` *select list item 1 of* `stringValues` `=` `"la"` → `LblEstado="Luz alta"` + log `← la (Luz alta)`, *else if* … una rama por id, y `"off"` → `"Todo apagado"` + log `← off (todo apagado)`; si no coincide ninguna, `LblEstado` = el texto recibido y log `← <texto> (desconocido)`.

## 5. Lo que falta del lado del tablero

La app se queda en `Reconectando…` hasta que el ESP32 anuncie el servicio NUS con el nombre `Derbie`, acepte escrituras en RX y notifique el id activo por TX.
