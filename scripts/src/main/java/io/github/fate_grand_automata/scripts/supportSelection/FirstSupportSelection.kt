package io.github.fate_grand_automata.scripts.supportSelection

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.sharkSupportPickerVisible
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

        if (sharkSupportPickerVisible()) {
            // A split-screen tap can be consumed just to focus the FGO window.
            // Retry at most once, and ONLY while the support list is still
            // positively recognized. Do not blindly double-tap a new screen.
            for (attempt in 1..2) {
                SharkRecognition.screen("サポートタップ $attempt 回目")
                locations.support.firstSupportClick.click()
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

        locations.support.firstSupportClick.click()
        // Stock full-screen support detection is still used as a fallback.
        val supportPicked = locations.support.screenCheckRegion.waitVanish(
            images[Images.SupportScreen],
            similarity = 0.85,
            timeout = 10.seconds
        )
        return if (supportPicked) SupportSelectionResult.Done else SupportSelectionResult.Refresh
    }
}