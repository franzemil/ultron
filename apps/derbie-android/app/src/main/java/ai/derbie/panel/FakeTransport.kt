package ai.derbie.panel

import android.os.Handler
import android.os.Looper

/**
 * Emulator board. The Android emulator has no Bluetooth, so the debug APK built
 * with -PfakeTransport=true uses this instead. Scenarios reproduce the failure
 * modes we could never trigger reliably in App Inventor.
 */
class FakeTransport : Transport {

    enum class Scenario(val label: String) {
        OK("OK"),
        NO_BOARD("SIN TABLERO"),
        FAIL("FALLA"),
    }

    var scenario = Scenario.OK

    override var listener: Transport.Listener? = null

    private val handler = Handler(Looper.getMainLooper())
    private var connected = false

    override fun startScan() {
        handler.removeCallbacksAndMessages(null)
        connected = false
        when (scenario) {
            Scenario.OK -> handler.postDelayed({
                connected = true
                listener?.onConnected("Derbie (SIM)")
            }, 900L)

            Scenario.FAIL -> handler.postDelayed({
                listener?.onConnectFailed("el tablero rechazó la conexión (SIM)")
            }, 900L)

            Scenario.NO_BOARD -> Unit
        }
    }

    override fun cancel() {
        handler.removeCallbacksAndMessages(null)
        connected = false
    }

    override fun write(text: String) {
        if (!connected) return
        handler.postDelayed({ listener?.onNotify(text) }, 250L)
    }

    override fun close() {
        handler.removeCallbacksAndMessages(null)
        connected = false
    }
}
