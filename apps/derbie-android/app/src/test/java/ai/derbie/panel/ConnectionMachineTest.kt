package ai.derbie.panel

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class ConnectionMachineTest {

    private class FakeScheduler : ConnectionMachine.Scheduler {
        private data class Task(val at: Long, val action: () -> Unit)

        private val tasks = mutableListOf<Task>()
        private var current = 0L

        override fun now(): Long = current

        override fun schedule(delayMs: Long, action: () -> Unit): ConnectionMachine.Cancellable {
            val task = Task(current + delayMs, action)
            tasks += task
            return ConnectionMachine.Cancellable { tasks.remove(task) }
        }

        fun advance(ms: Long) {
            val target = current + ms
            while (true) {
                val next = tasks.filter { it.at <= target }.minByOrNull { it.at } ?: break
                tasks.remove(next)
                current = next.at
                next.action()
            }
            current = target
        }
    }

    private class FakeLink : Transport {
        override var listener: Transport.Listener? = null
        var scans = 0
        var cancels = 0
        val writes = mutableListOf<String>()

        override fun startScan() {
            scans++
        }

        override fun cancel() {
            cancels++
        }

        override fun write(text: String) {
            writes += text
        }

        override fun close() = Unit
    }

    private class Recorder : ConnectionMachine.Listener {
        val searches = mutableListOf<Int>()
        val failed = mutableListOf<String>()
        val logs = mutableListOf<String>()
        var connected = 0
        var disconnected = 0
        var timeouts = 0

        override fun onSearch(attempt: Int) {
            searches += attempt
        }

        override fun onConnected(deviceName: String?) {
            connected++
        }

        override fun onDisconnected() {
            disconnected++
        }

        override fun onTimeout() {
            timeouts++
        }

        override fun onFailed(reason: String) {
            failed += reason
        }

        override fun onNotify(text: String) = Unit

        override fun onLog(line: String) {
            logs += line
        }
    }

    private fun machine(scheduler: FakeScheduler, link: FakeLink, recorder: Recorder) =
        ConnectionMachine(link, scheduler, recorder)

    @Test
    fun `retries every 5 s and times out at 20 s`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.start()
        assertEquals(1, link.scans)

        scheduler.advance(5_000)
        assertEquals(2, link.scans)
        scheduler.advance(5_000)
        assertEquals(3, link.scans)
        scheduler.advance(5_000)
        assertEquals(4, link.scans)

        scheduler.advance(4_999)
        assertEquals(0, recorder.timeouts)
        scheduler.advance(1)

        assertEquals(1, recorder.timeouts)
        assertEquals(4, link.scans)
        assertEquals(listOf(0, 1, 2, 3), recorder.searches)
    }

    @Test
    fun `connect stops the watchdog`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.start()
        scheduler.advance(900)
        link.listener?.onConnected("Derbie")
        assertEquals(1, recorder.connected)

        scheduler.advance(60_000)
        assertEquals(0, recorder.timeouts)
        assertEquals(1, link.scans)
        // Only the cancel from opening the window; the link must stay up.
        assertEquals(1, link.cancels)
    }

    @Test
    fun `connect failure stops immediately with the reason`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.start()
        scheduler.advance(900)
        link.listener?.onConnectFailed("el tablero rechazó la conexión")

        assertEquals(listOf("el tablero rechazó la conexión"), recorder.failed)
        scheduler.advance(60_000)
        assertEquals(0, recorder.timeouts)
        assertEquals(1, link.scans)
    }

    @Test
    fun `send only writes while connected`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.send("la")
        assertTrue(link.writes.isEmpty())
        assertTrue(recorder.logs.any { it == "→ la NO enviado (sin enlace)" })

        machine.start()
        scheduler.advance(500)
        link.listener?.onConnected("Derbie")
        machine.send("la")
        assertEquals(listOf("la"), link.writes)
        assertTrue(recorder.logs.any { it == "→ la enviado" })
    }

    @Test
    fun `disconnect opens a new window`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.start()
        scheduler.advance(500)
        link.listener?.onConnected("Derbie")
        link.listener?.onDisconnected()

        assertEquals(1, recorder.disconnected)
        assertEquals(2, link.scans)
        assertTrue(recorder.searches.contains(0))
    }

    @Test
    fun `stop prevents further attempts`() {
        val scheduler = FakeScheduler()
        val link = FakeLink()
        val recorder = Recorder()
        val machine = machine(scheduler, link, recorder)

        machine.start()
        machine.stop()
        scheduler.advance(60_000)

        assertEquals(1, link.scans)
        assertEquals(0, recorder.timeouts)
    }
}
