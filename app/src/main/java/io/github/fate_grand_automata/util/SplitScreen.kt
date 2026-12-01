package io.github.fate_grand_automata.util

import android.graphics.Rect
import io.github.fate_grand_automata.accessibility.TapperService
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.lib_automata.Location
import io.github.lib_automata.Pattern
import io.github.lib_automata.Region
import io.github.lib_automata.Size
import timber.log.Timber
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.roundToInt

/**
 * FGO in a split screen window ([GameAreaMode.Split]), e.g. a SHARK 9 in portrait.
 *
 * How FGO draws into the window depends on the device and its settings:
 * - [Layout.Squeezed]: FGO keeps laying itself out for the whole display in landscape (1604x720
 *   on a SHARK 9), and the system squeezes that frame into the window. On the SHARK 9 that is
 *   0.8x horizontally relative to a uniform scale; measured on the user's screenshots, templates
 *   only match once the frame is stretched back.
 * - [Layout.Window]: FGO lays itself out for the window, e.g. once it is made resizable.
 *
 * [calibrate] picks the layout when a run starts. FGA is then shown a virtual full screen,
 * [virtualSize], 720 px high and as wide as the layout: captures stretch where FGO draws to it
 * (SplitScreenshotService), and taps and highlights map back through [toScreen].
 */
@Singleton
class SplitScreen @Inject constructor(
    private val display: DisplayHelper,
    private val prefsCore: PrefsCore
) {
    enum class Layout { Squeezed, Window }

    val isActive get() = prefsCore.gameAreaMode.get() == GameAreaMode.Split

    /**
     * Where FGO draws on the real screen, as of the last [refresh].
     */
    @Volatile
    var fgoContent: Rect? = null
        private set

    @Volatile
    var layout = Layout.Squeezed
        private set

    private fun aspectOf(layout: Layout): Double {
        val content = fgoContent
        return when {
            layout == Layout.Window && content != null && !content.isEmpty ->
                content.width() / content.height().toDouble()
            layout == Layout.Window -> 16.0 / 9
            else -> display.metrics.makeLandscape().let { it.widthPixels / it.heightPixels.toDouble() }
        }
    }

    private fun virtualSizeOf(layout: Layout) =
        Size((VIRTUAL_HEIGHT * aspectOf(layout)).roundToInt(), VIRTUAL_HEIGHT)

    val virtualSize: Size get() = virtualSizeOf(layout)

    val virtualRegion get() = Region(Location(), virtualSize)

    /**
     * Looks FGO up again: when a run starts, and periodically during it.
     */
    fun refresh(): Rect? {
        val found = TapperService.instance?.findFgoContentBounds()
        if (found != fgoContent) {
            Timber.i("Split screen: FGO content $found (was $fgoContent)")
        }
        fgoContent = found
        return found
    }

    data class Calibration(val layout: Layout, val score: Double?)

    /**
     * Picks the [layout] the frame on screen fits best: [screen] is a capture of the real screen,
     * [templates] are images of common screens. Keeps the current layout when no template fits
     * either way well enough, e.g. in the middle of a story scene.
     */
    fun calibrate(screen: Pattern, templates: List<Pattern>): Calibration {
        val content = fgoContent ?: return Calibration(layout, null)

        val crop = Region(content.left, content.top, content.width(), content.height())
            .clampTo(screen.width, screen.height)

        val scores = screen.crop(crop).use { fgo ->
            Layout.entries.associateWith { candidate ->
                fgo.resize(virtualSizeOf(candidate)).use { frame ->
                    templates.maxOfOrNull { template ->
                        frame.findBestMatch(template, 0.0)?.score ?: 0.0
                    } ?: 0.0
                }
            }
        }

        val (best, bestScore) = scores.maxBy { it.value }
        val currentScore = scores.getValue(layout)
        Timber.i("Split screen calibration: $scores, was $layout")

        if (bestScore >= CALIBRATION_MIN_SCORE && (best == layout || bestScore - currentScore >= CALIBRATION_MARGIN)) {
            layout = best
            return Calibration(best, bestScore)
        }

        return Calibration(layout, null)
    }

    /**
     * A screen point inside FGO to tap so its window gets input focus: the middle of its top
     * edge, where no screen has buttons (battles show enemy info there; a tap can change target).
     */
    fun focusPoint(): Location? =
        fgoContent?.let { Location(it.centerX(), it.top + 2) }

    fun toScreen(location: Location): Location {
        val content = fgoContent ?: return location
        val virtual = virtualSize

        return Location(
            content.left + (location.x * content.width() / virtual.width.toDouble()).roundToInt(),
            content.top + (location.y * content.height() / virtual.height.toDouble()).roundToInt()
        )
    }

    fun toScreen(region: Region): Region {
        val topLeft = toScreen(region.location)
        val bottomRight = toScreen(Location(region.right, region.bottom))

        return Region(topLeft.x, topLeft.y, bottomRight.x - topLeft.x, bottomRight.y - topLeft.y)
    }

    companion object {
        // The height FGA matches images at, so the virtual screen needs no further scaling
        const val VIRTUAL_HEIGHT = 720
        const val CALIBRATION_MIN_SCORE = 0.8
        const val CALIBRATION_MARGIN = 0.05

        fun Region.clampTo(width: Int, height: Int): Region {
            val x = x.coerceIn(0, width - 1)
            val y = y.coerceIn(0, height - 1)

            return Region(
                x, y,
                this.width.coerceIn(1, width - x),
                this.height.coerceIn(1, height - y)
            )
        }
    }
}
