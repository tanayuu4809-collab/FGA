package io.github.fate_grand_automata.accessibility

import android.graphics.Rect
import android.os.PowerManager
import android.app.KeyguardManager
import android.view.accessibility.AccessibilityWindowInfo
import io.github.fate_grand_automata.scripts.enums.GameServers
import io.github.lib_automata.Location
import io.github.lib_automata.Region
import timber.log.Timber
import io.github.fate_grand_automata.util.SharkDiagnostics

internal object SharkWindow {
    data class Target(val id: Int, val packageName: String, val region: Region, val focused: Boolean)
    @Volatile var current: Target? = null
        private set

    private fun read(): Target? {
        val service = TapperService.instance ?: return null
        if (service.getSystemService(PowerManager::class.java)?.isInteractive != true ||
            service.getSystemService(KeyguardManager::class.java)?.isKeyguardLocked != false) return null
        return try {
            var result: Target? = null
            for (window in service.windows) {
                if (window.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
                val root = window.root ?: continue
                val pkg = root.packageName?.toString()
                root.recycle()
                if (pkg.isNullOrBlank()) continue
                val server = GameServers.fromPackageName(pkg) ?: continue
                if (result != null) return null
                val rect = Rect()
                window.getBoundsInScreen(rect)
                if (rect.width() < 160 || rect.height() < 120 || rect.left < 0 || rect.top < 0) return null
                result = Target(window.id, pkg, Region(rect.left, rect.top, rect.width(), rect.height()), window.isFocused)
                service.noteServer(server)
            }
            result
        } catch (e: Exception) {
            Timber.w(e, "SHARK window query failed")
            null
        }
    }

    fun preview(): Target? = read()

    fun begin(): Boolean {
        io.github.fate_grand_automata.scripts.SharkRecognition.reset()
        val target = read()
        current = target
        SharkDiagnostics.write("Start: $current")
        Timber.i("SHARK start: %s", current)
        return current != null
    }

    fun valid(focus: Boolean): Boolean {
        val expected = current ?: return false
        val actual = read()
        // Android may reassign AccessibilityWindowInfo.id on split-screen
        // focus transitions. A new ID does not mean a new target app.
        // Keep package and exact geometry pinned to avoid tapping a
        // different window or stale coordinates.
        val ok = actual != null &&
            actual.packageName == expected.packageName &&
            actual.region == expected.region &&
            (!focus || actual.focused)
        if (actual != null && ok && actual.id != expected.id) {
            current = actual
            SharkDiagnostics.write("FGO window ID rebound: ${expected.id} -> ${actual.id}; package and bounds unchanged")
        }
        if (!ok) SharkDiagnostics.write("Window changed: expected=$expected actual=$actual focusRequired=$focus")
        return ok
    }

    fun requirePoint(point: Location) {
        val r = current?.region ?: error("FGO window not selected")
        check(valid(false) && point.x >= r.x && point.x < r.right && point.y >= r.y && point.y < r.bottom) {
            "FGO window moved or target point outside FGO; stop and restart"
        }
        SharkDiagnostics.write("Tap requested: $point inside $r")
        Timber.d("SHARK tap %s inside %s", point, r)
    }
}
