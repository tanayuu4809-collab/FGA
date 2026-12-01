package io.github.fate_grand_automata.ui.more

import android.content.Context
import androidx.compose.material.icons.Icons
import androidx.compose.material3.Switch
import androidx.compose.material.icons.filled.SystemUpdate
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.ui.icon
import io.github.fate_grand_automata.ui.prefs.Preference
import io.github.fate_grand_automata.util.GithubUpdater
import kotlinx.coroutines.launch
import timber.log.Timber
import kotlin.math.roundToInt

private sealed interface UpdateState {
    data object Idle : UpdateState
    data object Checking : UpdateState
    data object UpToDate : UpdateState
    data class Downloading(val progress: Float?) : UpdateState
    data object NeedsPermission : UpdateState
    data object Launched : UpdateState
    data class Failed(val message: String) : UpdateState
}

private const val UPDATE_PREFS = "github_update"
private const val STABLE_ONLY = "stable_only"

@Composable
fun GithubUpdatePreference() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var state by remember { mutableStateOf<UpdateState>(UpdateState.Idle) }

    // Kept out of PrefsCore: only this widget reads it
    val updatePrefs = remember { context.getSharedPreferences(UPDATE_PREFS, Context.MODE_PRIVATE) }
    var stableOnly by remember { mutableStateOf(updatePrefs.getBoolean(STABLE_ONLY, true)) }
    val busy = state is UpdateState.Checking || state is UpdateState.Downloading

    val installed = GithubUpdater.installedRunNumber
    val summary = when (val s = state) {
        UpdateState.Idle -> stringResource(
            R.string.p_github_update_summary,
            installed?.toString() ?: "-"
        )
        UpdateState.Checking -> stringResource(R.string.p_github_update_checking)
        UpdateState.UpToDate -> stringResource(
            R.string.p_github_update_up_to_date,
            installed?.toString() ?: "-"
        )
        is UpdateState.Downloading -> stringResource(
            R.string.p_github_update_downloading,
            s.progress?.let { "${(it * 100).roundToInt()}%" } ?: ""
        )
        UpdateState.NeedsPermission -> stringResource(R.string.p_github_update_needs_permission)
        UpdateState.Launched -> stringResource(R.string.p_github_update_launched)
        is UpdateState.Failed -> stringResource(
            R.string.p_github_update_failed,
            s.message,
            installed?.toString() ?: "-"
        )
    }

    Preference(
        title = stringResource(R.string.p_github_update),
        summary = summary,
        icon = icon(Icons.Default.SystemUpdate),
        enabled = !busy,
        onClick = {
            if (!GithubUpdater.canInstall(context)) {
                state = UpdateState.NeedsPermission
                GithubUpdater.openInstallPermission(context)
                return@Preference
            }

            scope.launch {
                try {
                    state = UpdateState.Checking
                    val latest = GithubUpdater.latest(stable = stableOnly)
                    if (installed != null && latest.runNumber <= installed) {
                        state = UpdateState.UpToDate
                        return@launch
                    }

                    state = UpdateState.Downloading(null)
                    val apk = GithubUpdater.download(context, latest) { progress ->
                        state = UpdateState.Downloading(progress)
                    }

                    GithubUpdater.install(context, apk)
                    state = UpdateState.Launched
                } catch (e: Exception) {
                    Timber.e(e, "GitHub update failed")
                    state = UpdateState.Failed(e.message ?: e.javaClass.simpleName)
                }
            }
        }
    )

    Preference(
        title = stringResource(R.string.p_github_update_stable_only),
        summary = stringResource(R.string.p_github_update_stable_only_summary),
        enabled = !busy,
        onClick = {
            stableOnly = !stableOnly
            updatePrefs.edit().putBoolean(STABLE_ONLY, stableOnly).apply()
            state = UpdateState.Idle
        },
        trailing = {
            Switch(
                checked = stableOnly,
                onCheckedChange = {
                    stableOnly = it
                    updatePrefs.edit().putBoolean(STABLE_ONLY, it).apply()
                    state = UpdateState.Idle
                },
                enabled = !busy
            )
        }
    )
}
