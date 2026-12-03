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
  │ │ ├ LblAviso      Label    ""            10  #FF6B6B  W Fill  Visible = no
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
                           ConnectionTimeout 8 (segundos)
Clock1       (no visible): TimerInterval 5000   TimerEnabled ✔  ← watchdog
Clock2       (no visible): TimerInterval 1000   TimerEnabled ✔  ← solo el diálogo
Notifier1    (no visible): solo para los diálogos (error y Bluetooth)
ActivityStarter1 (no visible): Action = android.settings.BLUETOOTH_SETTINGS
```

## 4. Bloques

Variables globales: `conectado` (lógico, `false`), `registro` (texto, `""`),
`logAbierto` (lógico, `false`), `buscando` (lógico, `false`), `espera`
(número, `0`), `avisar` (lógico, `false`), `avisoTitulo` (texto, `""`),
`avisoTexto` (texto, `""`).

**Constantes**
- SERVICIO = `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`
- RX = `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
- TX = `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`
- NOMBRE = `Derbie`

| Evento | Qué hace |
|---|---|
| `Screen1.Initialize` | `LblMarca="Derbie v1.4"`; `conectado=false`; **deshabilita los 12 botones de comando**; verde oculto, gris visible, `btnConectar` visible; log `app iniciada v1.4`; abrir ventana (`buscando=true`, `espera=0`, `LblEstado="Conectando…"`) + `ConnectToDeviceWithServiceAndName` |
| `Clock1.Timer` | si **no** `conectado` **y** `buscando`: `espera+1`; si `espera < 4` → `LblEstado="Conectando… (n/4)"` + `ConnectToDeviceWithServiceAndName`; si `espera >= 4` → cerrar ventana (`buscando=false`), `LblEstado="Sin respuesta"`, `btnConectar.Text="RECONECTAR"`, `LblAviso` visible con el motivo, log `tiempo agotado (20 s)` y **encolar aviso** (`avisar=true`, `avisoTitulo`, `avisoTexto`) |
| `Clock2.Timer` | si `avisar`: `avisar=false` y `Notifier1.ShowMessageDialog(avisoTexto, avisoTitulo, "ACEPTAR")`. Va aparte para que un bloque rojo de Notifier no tumbe el watchdog |
| `BluetoothLE1.Connected` | `buscando=false`, `espera=0`, `LblAviso` oculto; verde visible, gris oculto, `btnConectar` oculto (`CONECTAR`), `LblEstado="Conectado"`; log `enlace establecido`; llamar `RegisterForStrings(SERVICIO, TX, false)` |
| `BluetoothLE1.Disconnected` | gris visible, `LblEstado="Reconectando…"`; log `enlace caído`; reabrir ventana **sin** conectar (`buscando=true`, `espera=0`), el Timer reintenta en 5 s |
| `BluetoothLE1.ConnectionFailed` | `buscando=false`, `espera=0`; `LblEstado="Sin conexión"`, `btnConectar.Text="RECONECTAR"`, `LblAviso="Conexión fallida · pulsa RECONECTAR"`; log `conexión fallida`; diálogo |
| `btnConectar.Click` | log `reintento manual`; abrir ventana (`buscando=true`, `espera=0`, `CONECTAR`, `LblEstado="Conectando…"`) + `ConnectToDeviceWithServiceAndName` |
| `Screen1.ErrorOccurred` | si el mensaje **contiene** `not enabled` → `pedir_bluetooth()`; si no, aviso rojo `Error de conexión · mira el registro` + log `error: <mensaje>` |
| `Notifier1.AfterChoosing` | `choice = "ACTIVAR"` → `ActivityStarter1.StartActivity()` (ajustes de Bluetooth); cualquier otra → log `bluetooth: no activado` |
| `ActivityStarter1.AfterActivity` | al volver de los ajustes: abrir ventana (`ConnectToDeviceWithServiceAndName`) |
| `ActivityStarter1.ActivityCanceled` | igual que `AfterActivity` |
| `btnLog.Click` | si `logAbierto` → cerrar; si no → abrir |
| `btnCerrar.Click` | cerrar |
| `btnLimpiar.Click` | `registro=""` + `LblLog.Text=""` |

**Abrir / cerrar el registro** (el panel ocupa el lugar de la parrilla; la
cabecera no se toca):

| | |
|---|---|
| Abrir | `logAbierto=true`; `ArrFilas.Visible=false`; `ArrLog.Visible=true`; `btnLog.Text="CERRAR"` |
| Cerrar | `logAbierto=false`; `ArrFilas.Visible=true`; `ArrLog.Visible=false`; `btnLog.Text="LOG"` |

**Diálogos de error** (`Notifier1.ShowMessageDialog(mensaje, "Sin conexión", "ACEPTAR")`
desde `Clock2.Timer`; el botón del diálogo solo lo cierra, para reintentar se
usa `RECONECTAR`):

| Cuándo | Mensaje |
|---|---|
| `espera >= 4` | `Tiempo agotado (20 s): no se encontró el tablero «Derbie». Revisa que el Bluetooth esté encendido, que el tablero esté encendido y cerca, y que la app tenga el permiso de Dispositivos cercanos. Pulsa RECONECTAR para volver a intentarlo.` |
| `ConnectionFailed` | `El tablero «Derbie» no respondió a la conexión (8 s). Puede estar apagado, fuera de rango o conectado a otro teléfono (o a «ultron listen»). Pulsa RECONECTAR para volver a intentarlo.` |

**Bluetooth apagado** (`pedir_bluetooth`, desde `Screen1.ErrorOccurred` cuando el
mensaje contiene `not enabled`): `buscando=false`, `avisar=false`, los 12 botones
de comando a `Enabled=false`, `LblEstado="Bluetooth apagado"`,
`btnConectar="RECONECTAR"`, `LblAviso` visible con
`Bluetooth apagado · actívalo para continuar`, y
`Notifier1.ShowChooseDialog("Bluetooth está apagado. Actívalo para conectar con Derbie.",
"Bluetooth", "ACTIVAR", "AHORA NO", false)`.

**Habilitado de comandos**: `link_ui(connected, …)` pone `Enabled=connected` en
los 11 botones y en `APAGAR`; se habilitan **solo** con `Connected` y se vuelven
a bloquear al caer el enlace, al fallar o al apagarse el Bluetooth.

**Línea de log**: prepend a `registro`
`join(Clock1.FormatTime(Clock1.Now), "  ", mensaje, "\n", registro)`;
si `length(registro) > 1200` → `registro = segment(registro, 1, 1200)`; luego
`LblLog.Text = registro`.

**Los 11 botones**: `BtnXX.Click` → escriben el id con
`BluetoothLE1.WriteStrings(SERVICIO, RX, false, make a list ("id"))` + log
`→ id enviado`. Solo están `Enabled` cuando `conectado=true`; el guard de
`conectado` queda como segunda defensa (log `→ id NO enviado (sin enlace)`).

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
