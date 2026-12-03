# Derbie — panel remoto por Bluetooth

App Android para mandar los comandos del registro a la XIAO ESP32S3 cuando no
quieres hablarle al coche. Es un **override manual**: la voz y el panel escriben
el mismo estado, y el tablero es la fuente de verdad.

Lo que hay aquí:

| Archivo | Qué es |
|---|---|
| `mockup.html` | El diseño, clickeable. Sirve de referencia y de banco de pruebas |
| `derbie.aia` | El proyecto App Inventor, listo para importar (trae la extensión BLE dentro) |
| `build_aia.py` | Genera `derbie.aia`. El `.aia` es un ZIP: esto lo hace reproducible y diffable |

> El `.aia` no se edita a mano. Se cambia `build_aia.py`, se regenera y se
> reimporta. El proyecto dentro de App Inventor es la copia de trabajo, no la
> fuente.

## Importar

1. `ai2.appinventor.mit.edu` → *Projects → Import project (.aia)*.
2. Elegir `derbie.aia`. La extensión **BluetoothLE 20240822** viene incluida: no
   hay que instalar nada aparte.
3. *Connect → AI2 Companion* y escanear el QR con el teléfono.
4. Al abrir, la app pide permiso de **Dispositivos cercanos** (Android 12+).
   Sin eso no hay BLE; es el único diálogo que verá el usuario final.
5. *Build → Android App (.apk)* para el APK. Guarda el keystore: si cambia, hay
   que desinstalar antes de instalar la versión nueva.

## Qué hace

- **Auto-conexión** al abrir: busca el dispositivo que anuncia el servicio NUS
  con el nombre `Derbie`. No hay pantalla de escaneo.
- **Ventana de 20 s**: reintenta cada 5 s; si no hay enlace, avisa con el motivo
  y deja el botón `RECONECTAR` (`Clock1.Timer` + `Notifier1`).
- **Punto verde** siempre visible; pasa a gris al caer el enlace. El botón
  `CONECTAR` solo existe cuando no hay conexión.
- **11 botones** del registro (`model/registry.json`) + `APAGAR`, **bloqueados
  hasta que haya enlace** (`Enabled=false`): no se puede mandar nada sin
  conexión.
- **Padding global** de 12/14 px (`mockup.html`), hecho con Labels espaciadores:
  App Inventor no tiene propiedad de padding.
- La cabecera muestra el comando activo según lo que **notifica el tablero**, no
  lo que la app supone.
- **Botón LOG** pequeño en la cabecera: abre el registro de envíos, respuestas y
  eventos de enlace.

## Registro (LOG)

El botón **LOG** cambia la parrilla por el registro (la cabecera se queda, así
que el mismo botón pasa a `CERRAR`); `LIMPIAR` lo vacía. Cada línea lleva la
hora `HH:mm:ss` y lo más nuevo va arriba:

| Línea | Cuándo |
|---|---|
| `20:41:02  → la enviado` | botón pulsado **con** enlace: la escritura salió |
| `20:41:05  → lb NO enviado (sin enlace)` | botón pulsado **sin** enlace: no se escribió nada |
| `20:41:05  ← la (Luz alta)` | id notificado por el tablero |
| `20:41:05  ← xx (desconocido)` | el tablero notificó algo fuera del registro |
| `enlace establecido` / `enlace caído` / `conexión fallida` / `tiempo agotado (20 s)` | eventos del enlace y del timeout |
| `app iniciada` | abrir la app |

El registro vive en memoria: se borra al cerrar la app (no usa TinyDB) y
descarta lo viejo pasados ~1200 caracteres para no crecer sin límite.

Como los botones ahora consultan el estado del enlace, pulsar sin conexión ya no
escribe en el vacío: la línea `NO enviado` es la prueba.

## Si no conecta

La app no se queda en `Conectando…` para siempre. Hay dos capas:

| Capa | Cuándo | Qué pasa |
|---|---|---|
| `ConnectionTimeout = 8 s` (extensión BLE) | el tablero aparece pero no completa el enlace | evento `ConnectionFailed` → aviso |
| Ventana de 20 s (4 ticks de 5 s) | el tablero ni siquiera aparece en el escaneo | `espera` llega a 4 → aviso |

En los dos casos se abre un diálogo con el motivo, la cabecera queda en
`Sin respuesta` o `Sin conexión`, y el botón de la cabecera pasa a
**RECONECTAR** (abre una ventana nueva). El bucle deja de intentar solo: no
martilla la radio hasta que tú lo pidas.

Además del diálogo queda un **aviso rojo** debajo de la cabecera
(`Sin respuesta en 20 s · pulsa RECONECTAR`), y mientras corre la ventana el
estado cuenta `Conectando… (1/4)`, `(2/4)`… Ese aviso es independiente de
`Notifier1`: si el diálogo fallara, el motivo y el botón siguen a la vista.

| Motivo | Texto del diálogo |
|---|---|
| Tiempo agotado | no se encontró `Derbie`: revisa que el **Bluetooth** esté encendido, la distancia y el permiso de **Dispositivos cercanos** |
| Conexión fallida | el tablero no respondió en 8 s: puede estar apagado, fuera de rango o conectado a otro teléfono (o a `ultron listen`) |

Ambos quedan también en el registro (`tiempo agotado (20 s)`,
`conexión fallida`, `reintento manual`), así que se pueden revisar después de
cerrar el diálogo.

Si el aviso de tiempo agotado sale siempre, el problema está del lado del
tablero: el sketch debe anunciar **el nombre y el UUID del servicio NUS**
(`docs/firmware.md`), no solo el nombre. `ConnectToDeviceWithServiceAndName`
busca por ambos.

## Bluetooth apagado

La app **no se queda intentando** si el teléfono tiene el Bluetooth apagado.
La extensión BLE informa el caso por `Screen1.ErrorOccurred` (mensaje
`BluetoothLE is not enabled!`) y además lanza el diálogo del sistema para
activarlo. La app lo intercepta:

- Deja de reintentar (`buscando=false`), **deshabilita los 11 comandos y
  APAGAR** (`Enabled=false`), pone la cabecera en `Bluetooth apagado` y el aviso
  rojo `Bluetooth apagado · actívalo para continuar`.
- Pregunta con dos botones:
  - **ACTIVAR** → abre los **ajustes de Bluetooth** del teléfono
    (`ActivityStarter1`, `android.settings.BLUETOOTH_SETTINGS`). Al volver se
    reintenta la conexión automáticamente.
  - **AHORA NO** → la app se queda bloqueada. Solo `RECONECTAR` (que vuelve a
    preguntar) la reanuda.

Los comandos se habilitan **solo** con `Connected`; cualquier caída o fallo los
vuelve a bloquear. Así un toque accidental no manda nada mientras no hay enlace
ni Bluetooth.

## Protocolo

Nordic UART Service, para que cualquier terminal BLE (nRF Connect, BLE Serial)
sirva como herramienta de depuración.

| | UUID |
|---|---|
| Servicio | `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` |
| RX (teléfono → tablero, escritura) | `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` |
| TX (tablero → teléfono, notify) | `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` |

- Teléfono → tablero: `la\n`, `lb\n`, …, `off\n` (ids del registro, uno por
  escritura).
- Tablero → teléfono: `la\0`, `lb\0`, …, `off\0` (un id, terminado en nulo;
  la app tiene `NullTerminateStrings` activo).
- Nombre anunciado: `Derbie`.

## Lo que el firmware tiene que hacer

La app ya está; el otro lado no. El sketch del tablero debe:

1. Anunciar el nombre `Derbie` **y** el UUID de servicio NUS.
2. Aceptar escrituras en RX y parsear el id.
3. Aplicar la exclusividad por grupo: `la`/`lb`/`lm` se apagan entre sí,
   `lpb`/`lpa` también; `gi`, `gd` y `p` son independientes.
4. Notificar el id activo por TX después de cada cambio, y `off` cuando no quede
   nada encendido.
5. Tratar `cp` como acción (cancela parqueo y guiñadores) y `a`/`cc` como pulsos.

## Regenerar

```bash
uv run python apps/mobile/build_aia.py
```

Descarga la extensión oficial (`edu.mit.appinventor.ble.aix`) desde MIT la
primera vez y la embebe. Requiere red solo en ese paso.

## Límites conocidos

- **Sin resaltado por tarjeta**: el comando activo se muestra en la cabecera. El
  resaltado necesita cambiar `BackgroundColor`/`TextColor` por botón (~66 bloques
  más); quedó para la v2 a propósito.
- **Seguridad Just Works**: cualquier teléfono cerca puede mandar comandos. No
  hay PIN. Para un coche es una decisión pendiente, no un olvido.
- **Sin servicio en segundo plano**: la conexión vive mientras la app está
  abierta. Para este uso (tocar y que pase) alcanza.
- **El registro no se guarda**: es para depurar en el momento, no un historial.
- **Landscape fijo** (`sensorLandscape`), una sola pantalla.
- **No probado en App Inventor**: el formato salió de proyectos reales del
  repo de MIT y de los descriptores oficiales, y se validó estructura, ids y
  aridad de llamadas — pero el import real no se puede ejecutar desde aquí. Si
  algo no carga, el bloque queda en rojo y se corrige en `build_aia.py`.
