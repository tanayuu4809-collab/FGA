package io.github.fate_grand_automata.util

import kotlin.math.absoluteValue
import io.github.fate_grand_automata.imaging.DroidCvPattern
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

    enum class Source { Surface, Screen, Window, Previous, None }

    /**
     * How [fgoContent] was found, for diagnostics.
     */
    @Volatile
    var source = Source.None
        private set

    /**
     * Looks FGO up again: when a run starts, and periodically during it.
     *
     * The bounds of FGO's game surface, from the accessibility service, are exact. Without them
     * (the service can't always see the surface, or isn't allowed to read windows until toggled
     * after an update), FGO is found on [screen] itself: the window and status bar around it
     * reach further, which would shift everything. In a split screen FGO is bordered by rows of
     * a single colour (the status bar above, the divider below), so it is the first long run of
     * varied rows, within FGO's window when that is known. When neither works, e.g. on an
     * all-black loading screen, the previous bounds stay.
     */
    fun refresh(screen: Pattern? = null): Rect? {
        val accessibility = TapperService.instance?.findFgoContentBounds()

        val (found, from) = when {
            accessibility?.source == TapperService.BoundsSource.Surface ->
                accessibility.rect to Source.Surface
            else -> {
                val visual = (screen as? DroidCvPattern)?.let { findOnScreen(it, accessibility?.rect) }
                when {
                    visual != null -> visual to Source.Screen
                    fgoContent != null -> fgoContent to Source.Previous
                    accessibility != null -> accessibility.rect to Source.Window
                    else -> null to Source.None
                }
            }
        }

        if (found != fgoContent || from != source) {
            Timber.i("Split screen: FGO content $found from $from (was $fgoContent from $source), window ${accessibility?.rect}")
        }
        fgoContent = found
        source = from
        return found
    }

    private fun findOnScreen(screen: DroidCvPattern, window: Rect?): Rect? {
        val spreads = screen.rowSpreads()
        val height = spreads.size
        val searchTop = window?.top?.coerceIn(0, height) ?: 0
        val searchBottom = window?.bottom?.coerceIn(0, height) ?: height
        var left = window?.left?.coerceIn(0, screen.width) ?: 0
        var right = window?.right?.coerceIn(0, screen.width) ?: screen.width

        val rows = firstLongRun(spreads, searchTop, searchBottom, minLength = (height * 0.15).roundToInt())
            ?: return null
        var top = rows.first
        val bottom = rows.last + 1

        // Some devices (e.g. Xiaomi) letterbox a landscape-only app in its split window instead of
        // squeezing it: trim bars of a single colour at the sides as well. Letterboxing centres
        // the app, so only matching bars count; a dark edge of FGO's own picture (0.05 of the
        // SHARK 9's width on a night map) is one-sided and stays.
        val columns = screen.columnSpreads(top, bottom)
        var barLeft = left
        var barRight = right
        while (barLeft < barRight - 1 && columns[barLeft] < UNIFORM_ROW) barLeft++
        while (barRight - 1 > barLeft && columns[barRight - 1] < UNIFORM_ROW) barRight--
        val leftBar = barLeft - left
        val rightBar = right - barRight
        if (leftBar > 0 && rightBar > 0 &&
            (leftBar - rightBar).absoluteValue <= maxOf(4.0, (right - left) * 0.02)
        ) {
            left = barLeft
            right = barRight
        }
        val width = right - left

        // The divider below is a sharper edge than FGO's own top, which can be a dark band:
        // when the run is about 16:9, take its height from the width
        val sixteenNine = (width * 9 / 16.0).roundToInt()
        if ((bottom - top - sixteenNine).absoluteValue <= sixteenNine * 0.04) {
            top = (bottom - sixteenNine).coerceAtLeast(searchTop)
        }

        val aspect = width / (bottom - top).toDouble()
        if (aspect !in 1.3..2.4) {
            Timber.v("Split screen: varied rows $top..$bottom have aspect $aspect, not FGO")
            return null
        }

        return Rect(left, top, right, bottom)
    }

    /**
     * The first run of rows that aren't a single colour, at least [minLength] long, allowing
     * gaps of a few uniform rows inside it.
     */
    private fun firstLongRun(spreads: DoubleArray, from: Int, to: Int, minLength: Int): IntRange? {
        var y = from
        while (y < to) {
            if (spreads[y] < UNIFORM_ROW) {
                y++
                continue
            }
            val start = y
            var end = y
            var gap = 0
            while (y < to) {
                if (spreads[y] < UNIFORM_ROW) {
                    if (++gap > MAX_GAP) break
                } else {
                    gap = 0
                    end = y
                }
                y++
            }
            if (end - start + 1 >= minLength) return start..end
        }
        return null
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
        // Spread of a row of a single colour, on the 0..255 scale
        const val UNIFORM_ROW = 2.5
        const val MAX_GAP = 3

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
