package io.github.fate_grand_automata.ui.more

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.lazy.LazyListScope
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.prefs.core.Pref
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.fate_grand_automata.ui.prefs.SwitchPreference
import io.github.fate_grand_automata.ui.prefs.remember

private fun LazyListScope.storyHeading(key: String, title: Int, first: Boolean = false) {
    item(key = key) {
        if (!first) HorizontalDivider(Modifier.padding(horizontal = 16.dp, vertical = 8.dp))
        Text(
            text = stringResource(title),
            style = MaterialTheme.typography.titleSmall,
            color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.padding(start = 16.dp, end = 16.dp, top = 16.dp, bottom = 8.dp)
        )
    }
}

@Composable
private fun Pref<Boolean>.storySwitch(title: Int, summary: Int) {
    SwitchPreference(title = stringResource(title), summary = stringResource(summary))
}

fun LazyListScope.storyGroup(prefs: PrefsCore) {
    storyHeading("progress", R.string.suzune_group_progress, first = true)
    item(key = "confirm") {
        prefs.suzuneStoryConfirm.storySwitch(R.string.suzunestoryconfirm, R.string.suzunestoryconfirm_summary)
    }
    item(key = "quest-selection-wait") {
        prefs.suzuneQuestSelectionWait.storySwitch(R.string.suzunequestselectionwait, R.string.suzunequestselectionwait_summary)
    }
    item(key = "focus-retry") {
        prefs.suzuneFocusRetry.storySwitch(R.string.suzunefocusretry, R.string.suzunefocusretry_summary)
    }
    item(key = "skip") {
        prefs.suzuneStorySkipRecovery.storySwitch(R.string.suzunestoryskiprecovery, R.string.suzunestoryskiprecovery_summary)
    }

    storyHeading("next", R.string.suzune_group_next)
    item(key = "next-options") {
        val enabled by prefs.suzuneStoryNext.remember()
        Column {
            prefs.suzuneStoryNext.storySwitch(R.string.suzunestorynext, R.string.suzunestorynext_summary)
            if (enabled) {
                Text(stringResource(R.string.suzune_group_next_detail),
                    style = MaterialTheme.typography.labelLarge,
                    modifier = Modifier.padding(start = 24.dp, top = 12.dp, bottom = 4.dp))
                prefs.suzuneNextCommon.storySwitch(R.string.suzunenextcommon, R.string.suzunenextcommon_summary)
                prefs.suzuneNextOrleans.storySwitch(R.string.suzunenextorleans, R.string.suzunenextorleans_summary)
                prefs.suzuneNextSeptem.storySwitch(R.string.suzunenextseptem, R.string.suzunenextseptem_summary)
            } else {
                Text(stringResource(R.string.suzune_group_next_off),
                    style = MaterialTheme.typography.bodySmall,
                    modifier = Modifier.padding(start = 16.dp, end = 16.dp, bottom = 12.dp))
            }
        }
    }

    storyHeading("popups", R.string.suzune_group_popup)
    item(key = "party-conditions") {
        prefs.suzunePartyConditions.storySwitch(R.string.suzunepartyconditions, R.string.suzunepartyconditions_summary)
    }
    item(key = "auto-party-no") {
        prefs.suzuneAutoPartyNo.storySwitch(R.string.suzuneautopartyno, R.string.suzuneautopartyno_summary)
    }
    item(key = "story-choice") {
        prefs.suzuneStoryChoice.storySwitch(R.string.suzunestorychoice, R.string.suzunestorychoice_summary)
    }
    item(key = "tutorial") {
        prefs.suzuneStoryTutorial.storySwitch(R.string.suzunestorytutorial, R.string.suzunestorytutorial_summary)
    }
    item(key = "chapter") {
        prefs.suzuneChapterPopup.storySwitch(R.string.suzunechapterpopup, R.string.suzunechapterpopup_summary)
    }

    storyHeading("battle-helpers", R.string.suzune_group_battle)
    item(key = "support") {
        prefs.suzuneSupportTab.storySwitch(R.string.suzunesupporttab, R.string.suzunesupporttab_summary)
    }
    item(key = "results") {
        prefs.suzuneFastResults.storySwitch(R.string.suzunefastresults, R.string.suzunefastresults_summary)
    }
}
