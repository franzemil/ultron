package ai.derbie.panel

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.drawable.ColorDrawable
import android.location.LocationManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.WindowManager

class MainActivity : Activity(), ConnectionMachine.Listener {

    private lateinit var panel: PanelView
    private lateinit var machine: ConnectionMachine
    private lateinit var transport: Transport

    private var fake: FakeTransport? = null
    private var adapter: BluetoothAdapter? = null
    private var systemBlocked = false
    private var btDialog: AlertDialog? = null

    private val stateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context?, intent: Intent?) {
            if (intent?.action != BluetoothAdapter.ACTION_STATE_CHANGED) return
            when (intent.getIntExtra(BluetoothAdapter.EXTRA_STATE, BluetoothAdapter.ERROR)) {
                BluetoothAdapter.STATE_ON -> ensureReady()
                BluetoothAdapter.STATE_OFF -> {
                    systemBlocked = true
                    blockUi("Bluetooth apagado")
                    promptBluetooth()
                }
            }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        window.statusBarColor = Palette.BG
        window.navigationBarColor = Palette.BG
        window.setBackgroundDrawable(ColorDrawable(Palette.BG))
        // Same as the App Inventor panel (ShowStatusBar=False): the grid gets
        // the whole landscape height.
        window.addFlags(WindowManager.LayoutParams.FLAG_FULLSCREEN)

        adapter = (getSystemService(Context.BLUETOOTH_SERVICE) as? BluetoothManager)?.adapter

        if (BuildConfig.FAKE_TRANSPORT) {
            fake = FakeTransport()
            transport = fake!!
        } else {
            transport = BleTransport(this)
        }
        machine = ConnectionMachine(transport, HandlerScheduler(), this)

        panel = PanelView(
            this,
            onCommand = { command -> machine.send(command.id) },
            onApagar = { machine.send("off") },
            onConectar = { ensureReady() },
        )
        setContentView(panel)
        panel.setConnected(false)
        panel.setStatus("Conectando…")
        panel.appendLog("app iniciada v1.0")

        if (BuildConfig.FAKE_TRANSPORT) {
            panel.addSimButton { cycleSim() }
            panel.setSimLabel("SIM: ${fake?.scenario?.label}")
            panel.appendLog("modo SIM (el emulador no tiene Bluetooth)")
        }

        registerReceiverCompat()
        ensureReady()
    }

    override fun onDestroy() {
        try {
            unregisterReceiver(stateReceiver)
        } catch (_: IllegalArgumentException) {
        }
        btDialog?.dismiss()
        machine.shutdown()
        super.onDestroy()
    }

    override fun onResume() {
        super.onResume()
        if (!BuildConfig.FAKE_TRANSPORT &&
            systemBlocked &&
            adapter?.isEnabled == true &&
            hasPermissions() &&
            locationReady()
        ) {
            ensureReady()
        }
    }

    // ----------------------------------------------------------- readiness

    private fun ensureReady() {
        if (BuildConfig.FAKE_TRANSPORT) {
            systemBlocked = false
            panel.hideBanner()
            machine.restart()
            return
        }
        if (!hasPermissions()) {
            requestPermissions(requiredPermissions(), REQ_PERMISSIONS)
            return
        }
        if (!locationReady()) {
            systemBlocked = true
            blockUi("Activa la ubicación para buscar el tablero")
            return
        }
        val bluetooth = adapter
        if (bluetooth == null) {
            systemBlocked = true
            blockUi("Bluetooth no disponible")
            return
        }
        if (!bluetooth.isEnabled) {
            systemBlocked = true
            blockUi("Bluetooth apagado")
            promptBluetooth()
            return
        }
        systemBlocked = false
        btDialog?.dismiss()
        panel.hideBanner()
        panel.setConnectLabel("CONECTAR")
        machine.restart()
    }

    private fun blockUi(status: String) {
        machine.stop()
        panel.setConnected(false)
        panel.setStatus(status)
        panel.setConnectLabel("RECONECTAR")
        panel.showBanner("$status · pulsa RECONECTAR")
        panel.appendLog(status.lowercase())
    }    private fun promptBluetooth() {
        if (isFinishing || btDialog?.isShowing == true) return
        btDialog = AlertDialog.Builder(this)
            .setTitle("Bluetooth")
            .setMessage("Bluetooth está apagado. Actívalo para conectar con Derbie.")
            .setPositiveButton("ACTIVAR") { _, _ -> requestEnable() }
            .setNegativeButton("AHORA NO") { _, _ -> panel.appendLog("bluetooth: no activado") }
            .setCancelable(false)
            .show()
    }

    private fun requestEnable() {
        try {
            startActivityForResult(Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), RC_ENABLE)
        } catch (_: Exception) {
            openBluetoothSettings()
        }
    }

    private fun openBluetoothSettings() {
        try {
            startActivity(Intent(Settings.ACTION_BLUETOOTH_SETTINGS))
        } catch (_: Exception) {
            panel.appendLog("no se pudieron abrir los ajustes de Bluetooth")
        }
    }

    private fun openAppSettings() {
        val intent = Intent(
            Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
            Uri.parse("package:$packageName"),
        )
        startActivity(intent)
    }

    @Deprecated("Deprecated in API 30")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == RC_ENABLE) {
            if (adapter?.isEnabled == true) {
                ensureReady()
            } else {
                systemBlocked = true
                blockUi("Bluetooth apagado")
            }
        }
    }

    // ---------------------------------------------------------- permissions

    private fun requiredPermissions(): Array<String> =
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            arrayOf(Manifest.permission.BLUETOOTH_SCAN, Manifest.permission.BLUETOOTH_CONNECT)
        } else {
            arrayOf(Manifest.permission.ACCESS_FINE_LOCATION)
        }

    private fun hasPermissions(): Boolean =
        requiredPermissions().all { checkSelfPermission(it) == PackageManager.PERMISSION_GRANTED }

    /** BLE scanning on Android 11 and older also needs location services ON. */
    private fun locationReady(): Boolean {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) return true
        val manager = getSystemService(Context.LOCATION_SERVICE) as? LocationManager ?: return true
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
            manager.isLocationEnabled
        } else {
            manager.isProviderEnabled(LocationManager.GPS_PROVIDER) ||
                manager.isProviderEnabled(LocationManager.NETWORK_PROVIDER)
        }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode != REQ_PERMISSIONS) return
        if (grantResults.isNotEmpty() && grantResults.all { it == PackageManager.PERMISSION_GRANTED }) {
            ensureReady()
        } else {
            systemBlocked = true
            blockUi("Falta el permiso de Dispositivos cercanos")
            AlertDialog.Builder(this)
                .setTitle("Permiso")
                .setMessage("La app necesita el permiso de Dispositivos cercanos para encontrar el tablero Derbie.")
                .setPositiveButton("AJUSTES") { _, _ -> openAppSettings() }
                .setNegativeButton("CERRAR", null)
                .show()
        }
    }

    // ----------------------------------------------------- machine callbacks

    override fun onSearch(attempt: Int) {
        panel.setConnected(false)
        panel.setConnectLabel("CONECTAR")
        panel.setStatus(if (attempt <= 0) "Conectando…" else "Conectando… ($attempt/4)")
        panel.hideBanner()
    }

    override fun onConnected(deviceName: String?) {
        panel.setConnected(true)
        panel.setStatus("Conectado")
        panel.hideBanner()
        panel.setConnectLabel("CONECTAR")
        panel.appendLog("enlace establecido" + (deviceName?.let { " · $it" } ?: ""))
    }

    override fun onDisconnected() {
        panel.setConnected(false)
        panel.setStatus("Reconectando…")
        panel.appendLog("enlace caído")
    }

    override fun onTimeout() {
        panel.setConnected(false)
        panel.setStatus("Sin respuesta")
        panel.setConnectLabel("RECONECTAR")
        panel.showBanner("Sin respuesta en 20 s · pulsa RECONECTAR")
        panel.appendLog("tiempo agotado (20 s)")
        showMessage("Sin conexión", MSJ_TIMEOUT)
    }

    override fun onFailed(reason: String) {
        panel.setConnected(false)
        panel.setStatus("Sin conexión")
        panel.setConnectLabel("RECONECTAR")
        panel.showBanner("Conexión fallida · pulsa RECONECTAR")
        panel.appendLog("conexión fallida: $reason")
        showMessage("Sin conexión", "$reason.\n\nPulsa RECONECTAR para volver a intentarlo.")
    }

    override fun onNotify(text: String) {
        val name = nameOf(text)
        panel.setStatus(name)
        panel.appendLog("← $text ($name)")
    }

    override fun onLog(line: String) {
        panel.appendLog(line)
    }

    private fun showMessage(title: String, message: String) {
        if (isFinishing) return
        AlertDialog.Builder(this)
            .setTitle(title)
            .setMessage(message)
            .setPositiveButton("ACEPTAR", null)
            .setCancelable(false)
            .show()
    }

    // ------------------------------------------------------------ simulation

    private fun cycleSim() {
        val fakeTransport = fake ?: return
        val scenarios = FakeTransport.Scenario.entries
        fakeTransport.scenario = scenarios[(fakeTransport.scenario.ordinal + 1) % scenarios.size]
        panel.setSimLabel("SIM: ${fakeTransport.scenario.label}")
        panel.appendLog("sim: ${fakeTransport.scenario.label}")
        machine.restart()
    }

    private fun registerReceiverCompat() {
        val filter = IntentFilter(BluetoothAdapter.ACTION_STATE_CHANGED)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            registerReceiver(stateReceiver, filter, Context.RECEIVER_NOT_EXPORTED)
        } else {
            @Suppress("UnspecifiedRegisterReceiverFlag")
            registerReceiver(stateReceiver, filter)
        }
    }

    private companion object {
        const val RC_ENABLE = 100
        const val REQ_PERMISSIONS = 200

        const val MSJ_TIMEOUT =
            "Tiempo agotado (20 s): no se encontró el tablero «Derbie». " +
                "Revisa que el Bluetooth esté encendido, que el tablero esté " +
                "encendido y cerca, y que la app tenga el permiso de " +
                "Dispositivos cercanos. El tablero deja de anunciarse si ya " +
                "tiene dos clientes conectados. Pulsa RECONECTAR para volver " +
                "a intentarlo."
    }
}
