# Derbie — panel remoto nativo (Android)

App Android nativa, misma pantalla y mismo protocolo que el panel de App
Inventor (`apps/mobile/`), pero compilable y testeable desde el repo. Existe
porque el proyecto `.aia` depende de App Inventor y no se puede verificar
automáticamente.

- Una sola pantalla en landscape, tema oscuro, padding 12/14 px.
- Cabecera: `Derbie`, estado, punto verde/gris, `APAGAR`, `CONECTAR` /
  `RECONECTAR`, `LOG`.
- Tres filas (`LUCES`, `GUIÑADORES`, `MOTOR Y OTROS`) con los 11 comandos del
  registro + `off`.
- Panel `LOG` que reemplaza la parrilla: envíos, respuestas y eventos del
  enlace, con hora y lo más nuevo arriba.
- Conexión: escanea el servicio NUS y el nombre `Derbie`, reintenta cada 5 s
  dentro de una ventana de 20 s, y si no hay enlace avisa con el motivo y deja
  `RECONECTAR`. Un fallo de conexión se informa al momento.
- Bluetooth apagado: pide activarlo (`ACTION_REQUEST_ENABLE`), y si no, bloquea
  los 12 botones y deja el aviso rojo hasta reconectar.
- Los comandos solo se habilitan con el enlace arriba (`Connected`).

## Compilar

```bash
cd apps/derbie-android
./gradlew :app:assembleDebug          # APK real (BLE)
./gradlew :app:testDebugUnitTest      # máquina de estados, sin dispositivo
```

APK: `app/build/outputs/apk/debug/app-debug.apk`.

Requisitos: JDK 17 y Android SDK 36 (`local.properties` con `sdk.dir`, no se
versiona).

## Emulador (sin Bluetooth)

**El emulador de Android no tiene Bluetooth.** Para probar la UI y toda la
lógica ahí, compilá el build simulado:

```bash
./gradlew :app:assembleDebug -PfakeTransport=true
adb -s emulator-5554 install -r app/build/outputs/apk/debug/app-debug.apk
adb -s emulator-5554 shell am start -n ai.derbie.panel/.MainActivity
adb -s emulator-5554 exec-out screencap -p > /tmp/derbie.png
```

El build simulado muestra un botón `SIM` en la cabecera. Cada toque cambia el
escenario y reinicia la conexión:

| SIM | Qué prueba |
|---|---|
| `SIM: OK` | conecta en ~1 s y responde a cada comando (`← la (Luz alta)`) |
| `SIM: SIN TABLERO` | nunca responde → countdown `(1/4)…` → aviso a los 20 s |
| `SIM: FALLA` | la conexión se rechaza → aviso inmediato con el motivo |

## Teléfono real (BLE)

```bash
./gradlew :app:assembleDebug
adb install -r app/build/outputs/apk/debug/app-debug.apk
```

Al abrir pide el permiso de **Dispositivos cercanos** (Android 12+). El tablero
debe anunciar el servicio NUS; si el firmware tiene los dos huecos de cliente
ocupados deja de anunciarse, y por eso la app avisa en vez de quedarse
esperando.

| | UUID |
|---|---|
| Servicio | `6E400001-B5A3-F393-E0A9-E50E24DCCA9E` |
| RX (teléfono → tablero) | `6E400002-B5A3-F393-E0A9-E50E24DCCA9E` |
| TX (tablero → teléfono) | `6E400003-B5A3-F393-E0A9-E50E24DCCA9E` |

Escritura `id\n`; el tablero notifica el id activo (o `off`). Nombre
anunciado: `Derbie`.

## No aparece el tablero

El LOG del panel ahora es un diagnóstico: abre `LOG` y lee las primeras líneas.

| Lo que ves | Significa | Qué revisar |
|---|---|---|
| no aparece `escaneando…` | el escaneo ni siquiera arrancó | permiso **Dispositivos cercanos**, Bluetooth encendido; en Android 11 o menor la **ubicación** también debe estar activa |
| aparece `scan: …` con otros equipos, pero nunca `visto: Derbie` | la radio escanea bien, el tablero no se anuncia | firmware distinto/apagado, o el tablero ya tiene **dos clientes** conectados |
| `visto: Derbie …` y luego `gatt estado=0 status=133` | lo encontró, pero no puede conectar | otro cliente ocupa el hueco, o el firmware no expone NUS |
| `servicios: N` pero no aparece el enlace | el servicio NUS no está en el tablero | flashear `ultron_worker` |
| `enlace establecido · Derbie` | conectado | — |

Causas frecuentes, en orden:

1. **El tablero ya tiene dos clientes.** El firmware deja de anunciarse con
   `clients >= 2`. El XIAO manager ocupa uno; si la app de App Inventor sigue
   abierta en el teléfono (o en otro), ocupa el segundo. Fuerza la parada de esa
   app y **reinicia el tablero**, luego abre este panel.
2. **Firmware equivocado**: el worker debe anunciar `Derbie` + el servicio NUS.
   El monitor serie imprime `DBG ble ready name=Derbie`.
3. **Permiso/ubicación**: Android 12+ solo pide Dispositivos cercanos; Android
   11 o menor necesita ubicación activa además de permiso.
4. Errores de GATT se muestran en el LOG con `gatt estado=… status=…`.

El escaneo no usa filtro de servicio (el anuncio del tablero ocupa 29 de 31
bytes y un filtro puede ocultarlo): acepta el primer equipo que anuncie el
nombre `Derbie` **o** el UUID NUS, y escanea de forma continua durante la
ventana de 20 s.

## Estructura

```text
app/src/main/java/ai/derbie/panel/
  MainActivity.kt      permisos, Bluetooth, ciclo de vida, diálogos
  PanelView.kt         toda la UI (views clásicas, sin AndroidX)
  ConnectionMachine.kt máquina de estados pura (testeable en JVM)
  Transport.kt         interfaz del enlace
  BleTransport.kt      BLE real: scan, GATT, NUS
  FakeTransport.kt     tablero simulado para el emulador
  HandlerScheduler.kt  temporizadores en el hilo principal
app/src/test/java/…    ConnectionMachineTest (JUnit)
```

Sin dependencias de terceros: `android.*` y Kotlin stdlib. `targetSdk 34`
(evita el edge-to-edge obligatorio de 35 para esta app local).
