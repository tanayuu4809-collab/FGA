package io.github.fate_grand_automata.scripts

/**
 * Minimal, bounded in-memory trace of the screen recognition lifecycle.
 * Keeps no screenshots or FGO account details; only stage labels.
 */
object SharkRecognition {
    data class Snapshot(
        val captureAt: Long = 0L,
        val screenAt: Long = 0L,
        val screen: String? = null,
        val failed: Boolean = false
    )

    @Volatile var snapshot = Snapshot()
        private set

    private val history = ArrayDeque<String>()
    private const val maxHistory = 40

    private fun record(message: String) {
        if (history.size == maxHistory) history.removeFirst()
        history.addLast(message)
    }

    @Synchronized fun reset() {
        snapshot = Snapshot()
        history.clear()
        record("session started")
    }

    @Synchronized fun captured() {
        if (snapshot.captureAt == 0L || snapshot.failed) record("capture successful")
        snapshot = snapshot.copy(captureAt = System.nanoTime(), failed = false)
    }

    @Synchronized fun captureFailed() {
        record("capture FAILED")
        snapshot = snapshot.copy(failed = true, screen = null, screenAt = 0L)
    }

    @Synchronized fun screen(name: String?) {
        if (snapshot.screen != name) record("screen: ${name ?: "no match"}")
        snapshot = snapshot.copy(screen = name, screenAt = System.nanoTime())
    }

    @Synchronized fun trace(): String = history.joinToString(" | ")
}
