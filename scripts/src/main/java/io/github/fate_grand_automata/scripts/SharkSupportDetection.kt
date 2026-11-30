package io.github.fate_grand_automata.scripts

import io.github.lib_automata.Location
import io.github.lib_automata.Size
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * SHARK 9's split viewport changes the displayed support-row sizes.
 * Rather than guessing a hardcoded row coordinate, locate the repeated
 * blue "support setup" buttons inside the FGO screenshot. The uppermost
 * verified button gives the Y position of the first selectable support row.
 *
 * All returned coordinates are FGA script coordinates; the existing
 * Transformer converts them to physical screen coordinates for gestures.
 */
fun IFgoAutomataApi.sharkFirstSupportTapTarget(): Location? = useColor {
    useSameSnapIn {
        val area = locations.scriptArea
        val third = area.width / 3
        val rightThird = area.copy(x = area.right - third, width = third)
        val original = images[Images.SupportConfirmSetupButton]

        for (ratio in doubleArrayOf(0.80, 0.85, 0.75, 0.90, 1.0)) {
            val width = (original.width * ratio).roundToInt().coerceAtLeast(1)
            val height = (original.height * ratio).roundToInt().coerceAtLeast(1)
            val scaled = original.resize(Size(width, height))
            val matches = try {
                rightThird.findAll(scaled, similarity = 0.65)
            } finally {
                scaled.close()
            }

            val rows = matches.map { it.region.center }.sortedBy { it.y }
            for (i in rows.indices) {
                for (j in i + 1 until rows.size) {
                    val first = rows[i]
                    val second = rows[j]
                    // Require two separately positioned support rows, then
                    // tap the TOP row's middle (not its setup/details button).
                    val aligned = abs(first.x - second.x) <= width
                    val distinctRows = second.y - first.y >= height * 2
                    val withinTop = first.y in
                        (area.y + area.height / 10)..(area.y + area.height * 2 / 3)
                    val withinViewport = second.y < area.bottom
                    if (aligned && distinctRows && withinTop && withinViewport) {
                        return@useSameSnapIn Location(area.center.x, first.y)
                    }
                }
            }
        }
        null
    }
}

/** Identical detection for the launcher, farming loop and tapping. */
fun IFgoAutomataApi.sharkSupportPickerVisible(): Boolean =
    sharkFirstSupportTapTarget() != null
