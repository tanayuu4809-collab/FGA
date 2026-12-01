package io.github.fate_grand_automata.imaging

import io.github.fate_grand_automata.util.SplitScreen
import io.github.lib_automata.Pattern
import io.github.lib_automata.Region
import io.github.lib_automata.ScreenshotService
import io.github.lib_automata.Size
import timber.log.Timber
import kotlin.time.Duration.Companion.seconds
import kotlin.time.TimeSource

/**
 * Turns captures of the real, portrait screen into captures of the virtual landscape screen FGO
 * believes it fills ([SplitScreen]): crops where FGO draws and stretches it back to that screen's
 * shape, at [imageSize] (the virtual screen at the scale images are matched at).
 */
class SplitScreenshotService(
    private val original: ScreenshotService,
    private val splitScreen: SplitScreen,
    private val imageSize: Size,
    private val target: Pattern
) : ScreenshotService {
    private var warnedMissing = false

    private var lastRefresh = TimeSource.Monotonic.markNow()

    override fun takeScreenshot(): Pattern {
        val screenshot = original.takeScreenshot()

        // FGO can move while a run goes on, e.g. when the other app changes and the divider
        // with it; and if it wasn't found, keep looking
        if (splitScreen.fgoContent == null || lastRefresh.elapsedNow() > 3.seconds) {
            splitScreen.refresh()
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

        screenshot.crop(crop).use { it.resize(target, imageSize) }

        return target
    }

    private fun Region.clampTo(width: Int, height: Int): Region {
        val x = x.coerceIn(0, width - 1)
        val y = y.coerceIn(0, height - 1)

        return Region(
            x, y,
            this.width.coerceIn(1, width - x),
            this.height.coerceIn(1, height - y)
        )
    }

    override fun startRecording() = original.startRecording()

    override fun close() {
        original.close()
        target.close()
    }
}
