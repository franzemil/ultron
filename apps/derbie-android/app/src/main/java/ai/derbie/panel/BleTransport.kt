package ai.derbie.panel

import android.annotation.SuppressLint
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothDevice
import android.bluetooth.BluetoothGatt
import android.bluetooth.BluetoothGattCallback
import android.bluetooth.BluetoothGattCharacteristic
import android.bluetooth.BluetoothGattDescriptor
import android.bluetooth.BluetoothManager
import android.bluetooth.BluetoothProfile
import android.bluetooth.le.ScanCallback
import android.bluetooth.le.ScanResult
import android.bluetooth.le.ScanSettings
import android.content.Context
import android.os.Handler
import android.os.Looper
import java.util.UUID

/**
 * Real link to the XIAO ESP32S3: Nordic UART Service, device name "Derbie".
 * Same protocol as the App Inventor panel: commands go to RX as `id\n`, the
 * board notifies ids on TX.
 */
@SuppressLint("MissingPermission")
class BleTransport(context: Context) : Transport {

    override var listener: Transport.Listener? = null

    private val appContext = context.applicationContext
    private val handler = Handler(Looper.getMainLooper())
    private val adapter: BluetoothAdapter? by lazy {
        (appContext.getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager)?.adapter
    }

    private var scanner: android.bluetooth.le.BluetoothLeScanner? = null
    private var gatt: BluetoothGatt? = null
    private var rx: BluetoothGattCharacteristic? = null
    private var tx: BluetoothGattCharacteristic? = null
    private var wasConnected = false
    private val seenAddresses = mutableSetOf<String>()

    override fun startScan() {
        // Keep one scan running for the whole 20 s window instead of starting a
        // new one every 5 s: Android throttles repeated scans (5 per 30 s) and
        // an ongoing scan catches boards that advertise intermittently.
        if (scanner != null) return
        cancel()
        val bluetooth = adapter ?: return fail("Bluetooth no disponible")
        if (!bluetooth.isEnabled) return fail("Bluetooth apagado")
        val leScanner = bluetooth.bluetoothLeScanner ?: return fail("BLE no soportado")
        scanner = leScanner
        // No filter: the board's advertising data is 29 of 31 bytes, and a
        // device that is out of space for the service UUID would be invisible
        // to a filtered scan. We match by advertised name OR service below.
        val settings = ScanSettings.Builder()
            .setScanMode(ScanSettings.SCAN_MODE_LOW_LATENCY)
            .build()
        try {
            leScanner.startScan(null, settings, scanCallback)
        } catch (e: SecurityException) {
            fail("permiso de Bluetooth denegado")
            return
        }
        listener?.onLog("escaneando…")
    }

    private fun stopScan() {
        val current = scanner ?: return
        scanner = null
        try {
            current.stopScan(scanCallback)
        } catch (_: Exception) {
        }
    }

    private val scanCallback = object : ScanCallback() {
        override fun onScanResult(callbackType: Int, result: ScanResult) {
            handler.post { handleScanResult(result) }
        }

        override fun onScanFailed(errorCode: Int) {
            handler.post { fail("el escaneo falló (código $errorCode)") }
        }
    }

    private fun handleScanResult(result: ScanResult) {
        val record = result.scanRecord
        val name = try {
            record?.deviceName ?: result.device.name
        } catch (_: SecurityException) {
            null
        }
        val hasService = record?.serviceUuids?.any { it.uuid == NUS_SERVICE } == true
        val address = result.device.address

        if (name == DEVICE || hasService) {
            listener?.onLog("visto: ${name ?: "(sin nombre)"} $address")
            stopScan()
            connect(result.device)
            return
        }

        // First few other devices: proof that scanning itself works.
        if (seenAddresses.add(address) && seenAddresses.size <= 6) {
            listener?.onLog("scan: ${name ?: "(sin nombre)"} $address")
        }
    }

    private fun connect(device: BluetoothDevice) {
        handler.removeCallbacksAndMessages(null)
        listener?.onLog("conectando a ${device.address}")
        val newGatt = try {
            device.connectGatt(appContext, false, gattCallback, BluetoothDevice.TRANSPORT_LE)
        } catch (e: SecurityException) {
            fail("permiso de Bluetooth denegado")
            return
        }
        if (newGatt == null) {
            fail("no se pudo iniciar la conexión")
            return
        }
        gatt = newGatt
    }

    private val gattCallback = object : BluetoothGattCallback() {
        override fun onConnectionStateChange(g: BluetoothGatt, status: Int, newState: Int) {
            handler.post { handleConnectionState(g, status, newState) }
        }

        override fun onServicesDiscovered(g: BluetoothGatt, status: Int) {
            handler.post { handleServices(g, status) }
        }

        @Deprecated("Deprecated in API 33")
        override fun onCharacteristicChanged(
            g: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
        ) {
            if (characteristic.uuid != UUID.fromString(TX)) return
            val value = characteristic.value ?: return
            handler.post { emit(value) }
        }

        override fun onCharacteristicChanged(
            g: BluetoothGatt,
            characteristic: BluetoothGattCharacteristic,
            value: ByteArray,
        ) {
            if (characteristic.uuid != UUID.fromString(TX)) return
            handler.post { emit(value) }
        }
    }

    private fun handleConnectionState(g: BluetoothGatt, status: Int, newState: Int) {
        listener?.onLog("gatt estado=$newState status=$status")
        if (newState == BluetoothProfile.STATE_CONNECTED) {
            g.discoverServices()
        } else if (newState == BluetoothProfile.STATE_DISCONNECTED) {
            val was = wasConnected
            wasConnected = false
            closeGatt()
            if (was) listener?.onDisconnected() else listener?.onConnectFailed("conexión cerrada (status $status)")
        }
    }

    private fun handleServices(g: BluetoothGatt, status: Int) {
        if (status != BluetoothGatt.GATT_SUCCESS) {
            fail("el tablero no expuso sus servicios (status $status)")
            return
        }
        listener?.onLog(
            "servicios (${g.services.size}): " +
                g.services.joinToString(" ") { it.uuid.toString().take(8) },
        )
        val service = g.getService(NUS_SERVICE) ?: run {
            fail("servicio NUS no encontrado")
            return
        }
        val writeChar = service.getCharacteristic(UUID.fromString(RX))
        val notifyChar = service.getCharacteristic(UUID.fromString(TX))
        if (writeChar == null || notifyChar == null) {
            fail("características NUS incompletas")
            return
        }
        rx = writeChar
        tx = notifyChar
        g.setCharacteristicNotification(notifyChar, true)
        val cccd = notifyChar.getDescriptor(CCCD_UUID)
        if (cccd != null) {
            cccd.value = BluetoothGattDescriptor.ENABLE_NOTIFICATION_VALUE
            g.writeDescriptor(cccd)
        }
        wasConnected = true
        listener?.onConnected(g.device?.name ?: DEVICE)
    }

    private fun emit(bytes: ByteArray) {
        val text = bytes.toString(Charsets.UTF_8).trim('\u0000', ' ', '\n', '\r')
        if (text.isNotEmpty()) listener?.onNotify(text)
    }

    override fun write(text: String) {
        val g = gatt ?: return
        val characteristic = rx ?: return
        try {
            characteristic.value = (text + "\n").toByteArray(Charsets.UTF_8)
            characteristic.writeType = BluetoothGattCharacteristic.WRITE_TYPE_DEFAULT
            g.writeCharacteristic(characteristic)
        } catch (_: SecurityException) {
        }
    }

    override fun cancel() {
        handler.removeCallbacksAndMessages(null)
        stopScan()
        closeGatt()
    }

    override fun close() {
        cancel()
        wasConnected = false
    }

    private fun closeGatt() {
        try {
            gatt?.close()
        } catch (_: Exception) {
        }
        gatt = null
        rx = null
        tx = null
    }

    private fun fail(reason: String) {
        handler.removeCallbacksAndMessages(null)
        stopScan()
        closeGatt()
        listener?.onConnectFailed(reason)
    }

    companion object {
        private const val DEVICE = "Derbie"
        private const val SERVICE = "6E400001-B5A3-F393-E0A9-E50E24DCCA9E"
        private const val RX = "6E400002-B5A3-F393-E0A9-E50E24DCCA9E"
        private const val TX = "6E400003-B5A3-F393-E0A9-E50E24DCCA9E"
        private val CCCD_UUID: UUID = UUID.fromString("00002902-0000-1000-8000-00805F9B34FB")
        private val NUS_SERVICE: UUID = UUID.fromString(SERVICE)
    }
}
