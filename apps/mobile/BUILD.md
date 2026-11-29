# Construir Herbie a mano en App Inventor

Ruta sin `.aia`, sin importar nada raro. ~20 minutos de clics.

## 1. Extensión

Descarga `edu.mit.appinventor.ble.aix` de `https://iot.appinventor.mit.edu/assets/resources/edu.mit.appinventor.ble.aix`.

En un proyecto nuevo: **Extensions → Import extension → subir el .aix**.
Después arrastra **BluetoothLE** desde el panel *Extension* a la pantalla.

## 2. Screen1

| Propiedad | Valor |
|---|---|
| AppName | `Herbie` |
| Title | `Herbie` |
| Sizing | Responsive |
| Theme | Classic |
| ScreenOrientation | Landscape |
| ShowStatusBar | desactivado |
| Scrollable | desactivado |
| BackgroundColor | `#0F1116` |
| AlignHorizontal | Center |

## 3. Componentes

Todo con `Shape = rounded` en los botones. `Fill` = Width/Height *Fill parent*.

```
Screen1
├ ArrHeader           HorizontalArrangement  W Fill  H 46  AlignVertical Center
│  ├ LblMarca         Label    "Herbie"    18  bold  #E8ECF2
│  ├ LblEstado        Label    "Conectando…"  12  #8A93A5  W Fill
│  ├ LblDotVerde      Label    "●"          16  #3DDC84  Visible = no
│  ├ LblDotGris       Label    "●"          16  #3A4150  Visible = sí
│  ├ btnApagar        Button   "APAGAR"     12  H 32  bg #1A1E26  fg #8A93A5
│  └ btnConectar      Button   "CONECTAR"   12  H 32  bg #E8ECF2  fg #0B1420
└ ArrFilas           VerticalArrangement   W Fill  H Fill
   ├ Fila1           HorizontalArrangement  W Fill  H Fill
   │  ├ LblSec1      Label "LUCES"       10  W 84      #8A93A5
   │  ├ btnLA        Button "LUZ ALTA"   20  W Fill    bg #1A1E26  fg #E8ECF2
   │  ├ btnLB        Button "LUZ BAJA"   20  W Fill
   │  └ btnLM        Button "LUZ MEDIA"  20  W Fill
   ├ Fila2           HorizontalArrangement  W Fill  H Fill
   │  ├ LblSec2      Label "GUIÑADORES"  10  W 84
   │  ├ btnGI        Button "GUIÑADOR IZQ" 18 W Fill
   │  ├ btnGD        Button "GUIÑADOR DER" 18 W Fill
   │  ├ btnP         Button "PARQUEO"      18 W Fill
   │  └ btnCP        Button "CANCELAR"     18 W Fill
   └ Fila3           HorizontalArrangement  W Fill  H Fill
      ├ LblSec3      Label "MOTOR Y OTROS" 10 W 84
      ├ btnLPB       Button "LIMPIA BAJA" 18  W Fill
      ├ btnLPA       Button "LIMPIA ALTA" 18  W Fill
      ├ btnA         Button "ARRANQUE"    18  W Fill
      └ btnCC        Button "CIERRE"      18  W Fill

BluetoothLE1 (no visible): NoLocationNeeded ✔  AutoReconnect ✔  NullTerminateStrings ✔
Clock1       (no visible): TimerInterval 5000   TimerEnabled ✔
```

## 4. Bloques

Variable global: `conectado` (lógico, `false`).

**Constantes**
- SERVICIO = `6E400001-B5A3-F393-E0A9-E50E24DCCA9E`
- RX = `6E400002-B5A3-F393-E0A9-E50E24DCCA9E`
- TX = `6E400003-B5A3-F393-E0A9-E50E24DCCA9E`
- NOMBRE = `Herbie`

| Evento | Qué hace |
|---|---|
| `Screen1.Initialize` | `conectado=false`; verde oculto, gris visible, `btnConectar` visible, `LblEstado="Conectando…"`; llamar `BluetoothLE1.ConnectToDeviceWithServiceAndName(SERVICIO, NOMBRE)` |
| `Clock1.Timer` | si **no** `conectado`: `LblEstado="Reconectando…"` y llamar `ConnectToDeviceWithServiceAndName` |
| `BluetoothLE1.Connected` | `conectado=true`; verde visible, gris oculto, `btnConectar` oculto, `LblEstado="Conectado"`; llamar `RegisterForStrings(SERVICIO, TX, false)` |
| `BluetoothLE1.Disconnected` | `conectado=false`; gris visible, verde oculto, `btnConectar` visible, `LblEstado="Sin conexión"` |
| `BluetoothLE1.ConnectionFailed` | igual, con `LblEstado="No se pudo conectar"` |
| `btnConectar.Click` | `LblEstado="Conectando…"` + `ConnectToDeviceWithServiceAndName` |

**Los 11 botones**: `BtnXX.Click` → `BluetoothLE1.WriteStrings(SERVICIO, RX, false, make a list ("id"))`

| Botón | id | | Botón | id |
|---|---|---|---|---|
| btnLA | `la` | | btnCP | `cp` |
| btnLB | `lb` | | btnLPB | `lpb` |
| btnLM | `lm` | | btnLPA | `lpa` |
| btnGI | `gi` | | btnA | `a` |
| btnGD | `gd` | | btnCC | `cc` |
| btnP | `p` | | btnApagar | `off` |

**`BluetoothLE1.StringsReceived`**: `si` *select list item 1 of* `stringValues` `=` `"la"` → `LblEstado="Luz alta"`, *else if* … una rama por id, y `"off"` → `"Todo apagado"`.

## 5. Lo que falta del lado del tablero

La app se queda en `Reconectando…` hasta que el ESP32 anuncie el servicio NUS con el nombre `Herbie`, acepte escrituras en RX y notifique el id activo por TX.
