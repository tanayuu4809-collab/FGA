package io.github.fate_grand_automata.imaging

import io.github.fate_grand_automata.util.SplitScreen
import io.github.fate_grand_automata.util.SplitScreen.Companion.clampTo
import io.github.lib_automata.Pattern
import io.github.lib_automata.Region
import io.github.lib_automata.ScreenshotService
import timber.log.Timber
import kotlin.time.Duration.Companion.seconds
import kotlin.time.TimeSource

/**
 * Turns captures of the real, portrait screen into captures of the virtual screen FGO draws
 * for ([SplitScreen]): crops where FGO draws and stretches it to [SplitScreen.virtualSize].
 */
class SplitScreenshotService(
    private val original: ScreenshotService,
    private val splitScreen: SplitScreen,
    private val target: Pattern
) : ScreenshotService {
    private var warnedMissing = false

    private var lastRefresh = TimeSource.Monotonic.markNow()

    override fun takeScreenshot(): Pattern {
        val screenshot = original.takeScreenshot()

        // FGO can move while a run goes on, e.g. when the other app changes and the divider
        // with it; and if it wasn't found, keep looking
        if (splitScreen.fgoContent == null || lastRefresh.elapsedNow() > 3.seconds) {
            splitScreen.refresh(screenshot)
            lastRefresh = TimeSource.Monotonic.markNow()
        }
        val content = splitScreen.fgoContent

        val crop = if (content == null) {
            if (!warnedMissing) {
                Timber.w("Split screen: FGO not found, matching against the whole screen")
                warnedMissing = true
            }
            Region(0, 0, screenshot.width, screenshot.height)
        } else {
            warnedMissing = false
            Region(content.left, content.top, content.width(), content.height())
                .clampTo(screenshot.width, screenshot.height)
        }

        // The virtual screen is as high as images are matched at, so this is the image size
        screenshot.crop(crop).use { it.resize(target, splitScreen.virtualSize) }

        return target
    }

    /**
     * Picks FGO's layout from the screen as it is now; see [SplitScreen.calibrate].
     */
    fun calibrate(templates: List<Pattern>) =
        splitScreen.calibrate(original.takeScreenshot(), templates)

    /**
     * Finds FGO again, also on the screen as it is now; see [SplitScreen.refresh].
     */
    fun refreshFgo() = splitScreen.refresh(original.takeScreenshot())

    override fun startRecording() = original.startRecording()

    override fun close() {
        original.close()
        target.close()
    }
}
