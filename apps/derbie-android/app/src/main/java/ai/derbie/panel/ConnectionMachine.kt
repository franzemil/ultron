package ai.derbie.panel

/**
 * Connection state machine, no Android imports so it runs in JVM unit tests.
 *
 * Mirrors the App Inventor app: a 20 s window, one attempt every 5 s, a hard
 * stop at the end of the window, and an explicit reconnect. A failed GATT
 * connect stops immediately with a reason.
 */
class ConnectionMachine(
    private val transport: Transport,
    private val scheduler: Scheduler,
    private val listener: Listener,
    private val tickMs: Long = 5_000L,
    private val windowMs: Long = 20_000L,
) : Transport.Listener {

    fun interface Cancellable {
        fun cancel()
    }

    interface Scheduler {
        fun now(): Long
        fun schedule(delayMs: Long, action: () -> Unit): Cancellable
    }

    interface Listener {
        /** [attempt] is 0 for the first attempt, 1..3 for the 5 s retries. */
        fun onSearch(attempt: Int)
        fun onConnected(deviceName: String?)
        fun onDisconnected()
        fun onTimeout()
        fun onFailed(reason: String)
        fun onNotify(text: String)
        fun onLog(line: String)
    }

    private enum class State { IDLE, SEARCHING, CONNECTED, STOPPED }

    private var state = State.IDLE
    private var windowStart = 0L
    private var tick: Cancellable? = null

    init {
        transport.listener = this
    }

    fun start() {
        if (state != State.CONNECTED) openWindow()
    }

    fun restart() = openWindow()

    fun stop() {
        cancelTimers()
        transport.cancel()
        state = State.STOPPED
    }

    fun shutdown() {
        cancelTimers()
        transport.close()
        state = State.IDLE
    }

    /** Commands are only written while the board link is up. */
    fun send(id: String) {
        if (state == State.CONNECTED) {
            transport.write(id)
            listener.onLog("→ $id enviado")
        } else {
            listener.onLog("→ $id NO enviado (sin enlace)")
        }
    }

    private fun openWindow() {
        cancelTimers()
        transport.cancel()
        state = State.SEARCHING
        windowStart = scheduler.now()
        listener.onSearch(0)
        listener.onLog("buscando tablero")
        attempt()
        scheduleTick()
    }

    private fun attempt() {
        listener.onLog("→ conectar")
        transport.startScan()
    }

    private fun scheduleTick() {
        tick?.cancel()
        tick = scheduler.schedule(tickMs) { onTick() }
    }

    private fun onTick() {
        if (state != State.SEARCHING) return
        val elapsed = scheduler.now() - windowStart
        if (elapsed >= windowMs) {
            cancelTimers()
            transport.cancel()
            state = State.STOPPED
            listener.onTimeout()
            return
        }
        listener.onSearch((elapsed / tickMs).toInt().coerceAtLeast(1))
        attempt()
        scheduleTick()
    }

    override fun onConnected(deviceName: String?) {
        if (state == State.CONNECTED) return
        cancelTimers()
        // No transport.cancel() here: it would close the GATT link we just got.
        state = State.CONNECTED
        listener.onConnected(deviceName)
    }

    override fun onConnectFailed(reason: String) {
        if (state == State.CONNECTED) return
        cancelTimers()
        transport.cancel()
        state = State.STOPPED
        listener.onFailed(reason)
    }

    override fun onDisconnected() {
        if (state != State.CONNECTED) return
        listener.onDisconnected()
        openWindow()
    }

    override fun onNotify(text: String) {
        listener.onNotify(text)
    }

    override fun onLog(line: String) {
        listener.onLog(line)
    }

    private fun cancelTimers() {
        tick?.cancel()
        tick = null
    }
}
