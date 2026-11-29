package io.github.fate_grand_automata.accessibility

import android.graphics.Rect
import android.os.PowerManager
import android.app.KeyguardManager
import android.view.accessibility.AccessibilityWindowInfo
import io.github.fate_grand_automata.scripts.enums.GameServers
import io.github.lib_automata.Location
import io.github.lib_automata.Region
import timber.log.Timber

internal object SharkWindow {
    data class Target(val id: Int, val region: Region, val focused: Boolean)
    @Volatile var current: Target? = null
        private set

    private fun read(): Target? {
        val service = TapperService.instance ?: return null
        if (!service.getSystemService(PowerManager::class.java).isInteractive ||
            service.getSystemService(KeyguardManager::class.java).isKeyguardLocked) return null
        return try {
            var result: Target? = null
            for (window in service.windows) {
                if (window.type != AccessibilityWindowInfo.TYPE_APPLICATION) continue
                val root = window.root ?: continue
                val pkg = root.packageName?.toString()
                root.recycle()
                val server = pkg?.let { GameServers.fromPackageName(it) } ?: continue
                if (result != null) return null
                val rect = Rect()
                window.getBoundsInScreen(rect)
                if (rect.width() < 160 || rect.height() < 120 || rect.left < 0 || rect.top < 0) return null
                result = Target(window.id, Region(rect.left, rect.top, rect.width(), rect.height()), window.isFocused)
                service.noteServer(server)
            }
            result
        } catch (e: Exception) {
            Timber.w(e, "SHARK window query failed")
            null
        }
    }

    fun begin(): Boolean {
        val target = read()
        current = target?.takeIf { it.focused }
        Timber.i("SHARK start: %s", current)
        return current != null
    }

    fun valid(focus: Boolean): Boolean {
        val expected = current ?: return false
        val actual = read() ?: return false
        return actual.id == expected.id && actual.region == expected.region && (!focus || actual.focused)
    }

    fun requirePoint(point: Location) {
        val r = current?.region ?: error("FGO window not selected")
        check(valid(true) && point.x >= r.x && point.x < r.right && point.y >= r.y && point.y < r.bottom) {
            "FGO window moved or lost focus; stop and restart"
        }
        Timber.d("SHARK tap %s inside %s", point, r)
    }
}
