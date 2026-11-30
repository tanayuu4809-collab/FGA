package io.github.fate_grand_automata.scripts

/** In-memory cross-module status; no images or account data are retained. */
object SharkRecognition {
    data class Snapshot(val captureAt: Long = 0L, val screenAt: Long = 0L, val screen: String? = null, val failed: Boolean = false)
    @Volatile var snapshot = Snapshot()
        private set
    @Synchronized fun reset() { snapshot = Snapshot() }
    @Synchronized fun captured() { snapshot = snapshot.copy(captureAt = System.nanoTime(), failed = false) }
    @Synchronized fun captureFailed() { snapshot = snapshot.copy(failed = true, screen = null, screenAt = 0L) }
    @Synchronized fun screen(name: String?) { snapshot = snapshot.copy(screen = name, screenAt = System.nanoTime()) }
}
