package io.github.fate_grand_automata.accessibility

import android.app.KeyguardManager
import android.graphics.Rect
import android.os.PowerManager
import android.view.accessibility.AccessibilityWindowInfo
import io.github.fate_grand_automata.scripts.enums.GameServers
import io.github.lib_automata.Location
import io.github.lib_automata.Region
import timber.log.Timber
import kotlin.math.abs
import kotlin.math.roundToInt

internal object SharkWindow {
    data class Target(
        val id: Int,
        val packageName: String,
        val region: Region,
        val focused: Boolean
    )

    val logicalRegion = Region(0, 0, 1280, 720)

    @Volatile
    var current: Target? = null
        private set

    @Volatile
    private var contentRegion: Region? = null

    private fun read(): Target? {
        val service = TapperService.instance ?: return null
        if (service.getSystemService(PowerManager::class.java)?.isInteractive != true ||
            service.getSystemService(KeyguardManager::class.java)?.isKeyguardLocked != false
        ) return null

        return try {
            val matches = service.windows.mapNotNull { window ->
                if (window.type != AccessibilityWindowInfo.TYPE_APPLICATION) return@mapNotNull null
                val root = window.root ?: return@mapNotNull null
                val pkg = try {
                    root.packageName?.toString()
                } finally {
                    root.recycle()
                } ?: return@mapNotNull null

                val server = GameServers.fromPackageName(pkg) ?: return@mapNotNull null
                val rect = Rect()
                window.getBoundsInScreen(rect)
                if (rect.width() < 160 || rect.height() < 120 ||
                    rect.left < 0 || rect.top < 0
                ) return@mapNotNull null

                service.noteServer(server)
                Target(
                    window.id,
                    pkg,
                    Region(rect.left, rect.top, rect.width(), rect.height()),
                    window.isFocused
                )
            }
            matches.singleOrNull()
        } catch (e: Exception) {
            Timber.w(e, "SHARK window query failed")
            null
        }
    }

    fun preview(): Target? = read()

    fun begin(): Boolean {
        val target = read() ?: run {
            current = null
            contentRegion = null
            return false
        }
        current = target
        contentRegion = defaultContentRegion(target.region)
        Timber.i("SHARK target: %s content=%s", target, contentRegion)
        return true
    }

    fun clear() {
        current = null
        contentRegion = null
    }

    fun valid(requireFocus: Boolean = false): Boolean {
        val expected = current ?: return false
        val actual = read() ?: return false
        val sameTarget =
            actual.packageName == expected.packageName &&
            actual.region == expected.region &&
            (!requireFocus || actual.focused)

        if (sameTarget && actual.id != expected.id) {
            current = actual
        }
        return sameTarget
    }

    fun currentContentRegion(): Region {
        val target = current ?: error("FGO window not selected")
        return contentRegion ?: defaultContentRegion(target.region)
    }

    fun updateContentRegion(region: Region) {
        val target = current ?: return
        val w = target.region
        val inside =
            region.x >= w.x && region.y >= w.y &&
            region.right <= w.right && region.bottom <= w.bottom
        val ratioError = abs(region.width.toDouble() / region.height - 16.0 / 9.0)
        if (inside && ratioError < 0.04) {
            contentRegion = region
        }
    }

    private fun defaultContentRegion(window: Region): Region {
        val expectedHeight = (window.width * 9.0 / 16.0).roundToInt()
        val tolerance = maxOf(4, window.width / 70)
        if (abs(window.height - expectedHeight) <= tolerance) return window

        if (window.height > expectedHeight && expectedHeight > 0) {
            val y = window.y + (window.height - expectedHeight) / 2
            return Region(window.x, y, window.width, expectedHeight)
        }

        val expectedWidth = (window.height * 16.0 / 9.0).roundToInt()
        if (window.width > expectedWidth && expectedWidth > 0) {
            val x = window.x + (window.width - expectedWidth) / 2
            return Region(x, window.y, expectedWidth, window.height)
        }

        return window
    }

    fun toPhysical(point: Location): Location {
        if (current == null) return point
        check(point.x in 0 until logicalRegion.width && point.y in 0 until logicalRegion.height) {
            "Logical input outside FGO canvas: $point"
        }
        val c = currentContentRegion()
        return Location(
            c.x + (point.x.toLong() * c.width / logicalRegion.width).toInt(),
            c.y + (point.y.toLong() * c.height / logicalRegion.height).toInt()
        )
    }

    fun requirePhysicalPoint(point: Location) {
        val target = current ?: error("FGO window not selected")
        check(valid(false)) { "FGO window moved, resized, or disappeared" }
        check(
            point.x >= target.region.x && point.x < target.region.right &&
            point.y >= target.region.y && point.y < target.region.bottom
        ) {
            "Mapped input outside FGO window: $point"
        }
    }

    fun safeFocusPoint(): Location? {
        val target = current ?: return null
        val c = currentContentRegion()
        val w = target.region

        val topGap = c.y - w.y
        if (topGap >= 8) {
            return Location(w.x + w.width / 2, w.y + topGap / 2)
        }

        val bottomGap = w.bottom - c.bottom
        if (bottomGap >= 8) {
            return Location(w.x + w.width / 2, c.bottom + bottomGap / 2)
        }

        val leftGap = c.x - w.x
        if (leftGap >= 8) {
            return Location(w.x + leftGap / 2, w.y + w.height / 2)
        }

        val rightGap = w.right - c.right
        if (rightGap >= 8) {
            return Location(c.right + rightGap / 2, w.y + w.height / 2)
        }

        return null
    }
}
