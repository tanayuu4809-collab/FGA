package io.github.fate_grand_automata.scripts.supportSelection

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.sharkSupportPickerVisible
import io.github.fate_grand_automata.scripts.sharkFirstSupportTapTarget
import io.github.fate_grand_automata.scripts.SharkRecognition
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject
import kotlin.time.Duration.Companion.seconds

@ScriptScope
class FirstSupportSelection @Inject constructor(
    api: IFgoAutomataApi
) : SupportSelectionProvider, IFgoAutomataApi by api {
    override fun select(): SupportSelectionResult {
        0.5.seconds.wait()

        val firstRow = sharkFirstSupportTapTarget()
        if (firstRow != null) {
            // Use the detected row's center Y, not the legacy (0,500)
            // coordinate. Split-screen aspect and black bars can shift it.
            // After one gesture, only retry while the same screen is detected.
            for (attempt in 1..2) {
                val target = sharkFirstSupportTapTarget()
                    ?: return SupportSelectionResult.Done
                SharkRecognition.screen("サポート狙点: x=${target.x}, y=${target.y}, attempt=$attempt")
                target.click()
                repeat(6) {
                    0.5.seconds.wait()
                    if (!sharkSupportPickerVisible()) {
                        SharkRecognition.screen("サポート画面遷移")
                        return SupportSelectionResult.Done
                    }
                }
            }
            SharkRecognition.screen("サポート画面が変化しません")
            return SupportSelectionResult.Refresh
        }

        // Stock detection can still handle the original full-screen layout.
        // Otherwise refuse a blind hardcoded tap that can hit another window.
        if (!locations.support.screenCheckRegion.exists(
                images[Images.SupportScreen], similarity = 0.85
            )
        ) {
            error("SHARK: first support row not localized; no blind tap")
        }
        locations.support.firstSupportClick.click()
        val supportPicked = locations.support.screenCheckRegion.waitVanish(
            images[Images.SupportScreen],
            similarity = 0.85,
            timeout = 10.seconds
        )
        return if (supportPicked) SupportSelectionResult.Done else SupportSelectionResult.Refresh
    }
}