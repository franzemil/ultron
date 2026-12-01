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
- **Reintento cada 5 s** mientras no haya enlace (`Clock1.Timer`).
- **Punto verde** siempre visible; pasa a gris al caer el enlace. El botón
  `CONECTAR` solo existe cuando no hay conexión.
- **11 botones** del registro (`model/registry.json`) + `APAGAR`.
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
| `enlace establecido` / `enlace caído` / `conexión fallida` | eventos del enlace |
| `app iniciada` | abrir la app |

El registro vive en memoria: se borra al cerrar la app (no usa TinyDB) y
descarta lo viejo pasados ~1200 caracteres para no crecer sin límite.

Como los botones ahora consultan el estado del enlace, pulsar sin conexión ya no
escribe en el vacío: la línea `NO enviado` es la prueba.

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
