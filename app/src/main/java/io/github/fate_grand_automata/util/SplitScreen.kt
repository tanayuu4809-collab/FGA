package io.github.fate_grand_automata.util

import android.graphics.Rect
import io.github.fate_grand_automata.accessibility.TapperService
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.lib_automata.Location
import io.github.lib_automata.Region
import io.github.lib_automata.Size
import timber.log.Timber
import javax.inject.Inject
import javax.inject.Singleton
import kotlin.math.roundToInt

/**
 * FGO in a split screen window, as on a SHARK 9 in portrait ([GameAreaMode.Split]).
 *
 * FGO keeps laying itself out for the whole display in landscape (1604x720 on a SHARK 9), and
 * the system squeezes that frame into the smaller split window: on the SHARK 9 to 0.8x
 * horizontally and 1.0x vertically, relative to a uniform scale. Measured on the user's
 * screenshots, upstream templates only match once the frame is stretched back.
 *
 * So FGA is shown a virtual full screen of [virtualSize], the landscape display, and:
 * - captures crop [fgoContent] out of the real screen and stretch it to [virtualSize]
 *   (see SplitScreenshotService), and
 * - taps and highlights go through [toScreen], which maps virtual screen coordinates back
 *   onto [fgoContent].
 */
@Singleton
class SplitScreen @Inject constructor(
    private val display: DisplayHelper,
    private val prefsCore: PrefsCore
) {
    val isActive get() = prefsCore.gameAreaMode.get() == GameAreaMode.Split

    /**
     * Where FGO draws on the real screen, as of the last [refresh].
     */
    @Volatile
    var fgoContent: Rect? = null
        private set

    val virtualSize: Size
        get() = display.metrics.makeLandscape().let { Size(it.widthPixels, it.heightPixels) }

    val virtualRegion get() = Region(Location(), virtualSize)

    /**
     * Looks FGO up again; call when a run starts, the window may have moved since.
     */
    fun refresh(): Rect? {
        val found = TapperService.instance?.findFgoContentBounds()
        if (found != fgoContent) {
            Timber.i("Split screen: FGO content $found (was $fgoContent), virtual screen $virtualSize")
        }
        fgoContent = found
        return found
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
}
