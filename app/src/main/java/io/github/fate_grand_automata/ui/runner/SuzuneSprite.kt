package io.github.fate_grand_automata.ui.runner

import androidx.annotation.DrawableRes
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.size
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import io.github.fate_grand_automata.R
import kotlinx.coroutines.delay

private class SuzuneAnimation(@param:DrawableRes val frames: List<Int>, val frameMillis: Long)

private val dancing = SuzuneAnimation(
    listOf(
        R.drawable.suzune_run_0, R.drawable.suzune_run_1, R.drawable.suzune_run_2, R.drawable.suzune_run_3,
        R.drawable.suzune_run_4, R.drawable.suzune_run_5, R.drawable.suzune_run_6, R.drawable.suzune_run_7
    ),
    // About 6 frames a second: lively enough, light on a phone that's also running FGO
    frameMillis = 160
)
private val swaying = SuzuneAnimation(
    listOf(R.drawable.suzune_idle_0, R.drawable.suzune_idle_1, R.drawable.suzune_idle_2, R.drawable.suzune_idle_3),
    frameMillis = 350
)
private val moping = SuzuneAnimation(
    listOf(R.drawable.suzune_pause_0, R.drawable.suzune_pause_1, R.drawable.suzune_pause_2, R.drawable.suzune_pause_3),
    frameMillis = 450
)
private val startled = SuzuneAnimation(
    listOf(R.drawable.suzune_error_0, R.drawable.suzune_error_1, R.drawable.suzune_error_2, R.drawable.suzune_error_3),
    frameMillis = 300
)

/**
 * Suzune next to the play button: dancing while a script runs, swaying while idle, moping while
 * paused, startled when a script stopped on a problem.
 */
@Composable
fun SuzuneSprite(
    state: ScriptRunnerUIState,
    modifier: Modifier = Modifier
) {
    val animation = when (state) {
        ScriptRunnerUIState.Running -> dancing
        ScriptRunnerUIState.Idle -> swaying
        is ScriptRunnerUIState.Paused -> if (state.pausedStatus != null) startled else moping
    }

    var frame by remember(animation) { mutableIntStateOf(0) }

    LaunchedEffect(animation) {
        while (true) {
            delay(animation.frameMillis)
            frame = (frame + 1) % animation.frames.size
        }
    }

    Image(
        painter = painterResource(animation.frames[frame]),
        contentDescription = null,
        modifier = modifier.size(width = 40.dp, height = 50.dp)
    )
}
