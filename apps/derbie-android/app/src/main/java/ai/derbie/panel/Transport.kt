package ai.derbie.panel

/** Link to the board. Two implementations: real BLE and the emulator's fake board. */
interface Transport {
    var listener: Listener?

    fun startScan()
    fun cancel()
    fun write(text: String)
    fun close()

    interface Listener {
        fun onConnected(deviceName: String?)
        fun onConnectFailed(reason: String)
        fun onDisconnected()
        fun onNotify(text: String)

        /** Optional diagnostics shown in the LOG panel. */
        fun onLog(line: String) {}
    }
}
