package io.github.fate_grand_automata.scripts.modules

import io.github.fate_grand_automata.scripts.enums.SupportSelectionModeEnum
import io.github.fate_grand_automata.scripts.SharkRecognition
import io.github.fate_grand_automata.scripts.prefs.ISupportPreferences
import io.github.fate_grand_automata.scripts.supportSelection.ManualSupportSelection
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject

@ScriptScope
class Support @Inject constructor(
    private val decider: SupportModeDecider,
    private val loop: SupportSelectionLoop,
    private val supportPrefs: ISupportPreferences
) {
    companion object {
        const val supportRegionToolSimilarity = 0.75
    }

    fun selectSupport(selectionMode: SupportSelectionModeEnum = supportPrefs.selectionMode) {
        // Existing "--" profiles can contain a saved Preferred mode even with
        // no preferred servant or CE selected. FGA's provider throws immediately
        // for that combination, so not a single support tap is dispatched.
        // Correct the *runtime* choice rather than replacing the user's profile.
        // A deliberate Manual mode and configured preferences remain untouched.
        val effectiveMode =
            if (selectionMode == SupportSelectionModeEnum.Preferred &&
                supportPrefs.preferredServants.isEmpty() &&
                supportPrefs.preferredCEs.isEmpty() &&
                !supportPrefs.friendsOnly
            ) SupportSelectionModeEnum.First else selectionMode

        SharkRecognition.screen("サポート方式: $effectiveMode")
        val provider = decider.decide(effectiveMode)

        if (!loop.select(provider)) {
            val fallback = decider.decide(supportPrefs.fallbackTo)
            SharkRecognition.screen("サポート再試行: ${supportPrefs.fallbackTo}")
            if (!loop.select(fallback)) {
                ManualSupportSelection.select()
            }
        }
    }
}
