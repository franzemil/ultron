package ai.derbie.panel

import android.os.Handler
import android.os.Looper
import android.os.SystemClock

/** Main-thread scheduler: all BLE callbacks end up on the UI thread. */
class HandlerScheduler : ConnectionMachine.Scheduler {
    private val handler = Handler(Looper.getMainLooper())

    override fun now(): Long = SystemClock.elapsedRealtime()

    override fun schedule(delayMs: Long, action: () -> Unit): ConnectionMachine.Cancellable {
        val runnable = Runnable { action() }
        handler.postDelayed(runnable, delayMs)
        return ConnectionMachine.Cancellable { handler.removeCallbacks(runnable) }
    }
}
