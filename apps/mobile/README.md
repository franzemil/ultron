# Herbie — panel remoto por Bluetooth

App Android para mandar los comandos del registro a la XIAO ESP32S3 cuando no
quieres hablarle al coche. Es un **override manual**: la voz y el panel escriben
el mismo estado, y el tablero es la fuente de verdad.

Lo que hay aquí:

| Archivo | Qué es |
|---|---|
| `mockup.html` | El diseño, clickeable. Sirve de referencia y de banco de pruebas |
| `herbie.aia` | El proyecto App Inventor, listo para importar (trae la extensión BLE dentro) |
| `probe.aia` | Sonda de 1 KB: Screen + Label, sin extensión ni bloques. Solo para diagnóstico |
| `build_aia.py` | Genera `herbie.aia`. El `.aia` es un ZIP: esto lo hace reproducible y diffable |

> El `.aia` no se edita a mano. Se cambia `build_aia.py`, se regenera y se
> reimporta. El proyecto dentro de App Inventor es la copia de trabajo, no la
> fuente.

## Importar

1. `ai2.appinventor.mit.edu` → *Projects → Import project (.aia)*.
2. Elegir `herbie.aia`. La extensión **BluetoothLE 20240822** viene incluida: no
   hay que instalar nada aparte.
3. *Connect → AI2 Companion* y escanear el QR con el teléfono.
4. Al abrir, la app pide permiso de **Dispositivos cercanos** (Android 12+).
   Sin eso no hay BLE; es el único diálogo que verá el usuario final.
5. *Build → Android App (.apk)* para el APK. Guarda el keystore: si cambia, hay
   que desinstalar antes de instalar la versión nueva.

## Qué hace

- **Auto-conexión** al abrir: busca el dispositivo que anuncia el servicio NUS
  con el nombre `Herbie`. No hay pantalla de escaneo.
- **Reintento cada 5 s** mientras no haya enlace (`Clock1.Timer`).
- **Punto verde** siempre visible; pasa a gris al caer el enlace. El botón
  `CONECTAR` solo existe cuando no hay conexión.
- **11 botones** del registro (`model/registry.json`) + `APAGAR`.
- La cabecera muestra el comando activo según lo que **notifica el tablero**, no
  lo que la app supone.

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
- Nombre anunciado: `Herbie`.

## Lo que el firmware tiene que hacer

La app ya está; el otro lado no. El sketch del tablero debe:

1. Anunciar el nombre `Herbie` **y** el UUID de servicio NUS.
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
- **Landscape fijo** (`sensorLandscape`), una sola pantalla.
- **No probado en App Inventor**: el formato salió de proyectos reales del
  repo de MIT y de los descriptores oficiales, y se validó estructura, ids y
  aridad de llamadas — pero el import real no se puede ejecutar desde aquí. Si
  algo no carga, el bloque queda en rojo y se corrige en `build_aia.py`.
