package io.github.fate_grand_automata.scripts

import io.github.lib_automata.Size
import kotlin.math.abs
import kotlin.math.roundToInt

/**
 * SHARK 9 split-screen support picker detection.
 *
 * The stock FGA support-row template is too large for the cropped game window.
 * Keep this fallback in the scripts module so both initial AutoDetect and the
 * actual running battle loop use exactly the same screen predicate.
 *
 * Call this outside of another useSameSnapIn block: it needs a fresh color frame.
 */
fun IFgoAutomataApi.sharkSupportPickerVisible(): Boolean = useColor {
    useSameSnapIn {
        val area = locations.scriptArea
        val third = area.width / 3
        val rightThird = area.copy(x = area.right - third, width = third)
        val original = images[Images.SupportConfirmSetupButton]

        for (ratio in doubleArrayOf(0.80, 0.85, 0.75, 0.90)) {
            val width = (original.width * ratio).roundToInt().coerceAtLeast(1)
            val height = (original.height * ratio).roundToInt().coerceAtLeast(1)
            val scaled = original.resize(Size(width, height))
            val matches = try {
                rightThird.findAll(scaled, similarity = 0.65)
            } finally {
                scaled.close()
            }

            // Two distinct buttons in separate rows: do not accept a lone
            // similarly colored game element as a support screen.
            for (i in matches.indices) {
                for (j in i + 1 until matches.size) {
                    val first = matches[i].region.center
                    val second = matches[j].region.center
                    if (abs(first.x - second.x) <= width &&
                        abs(first.y - second.y) >= height * 2) {
                        return@useSameSnapIn true
                    }
                }
            }
        }
        false
    }
}
