package io.github.fate_grand_automata.ui.runner

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.sp
import io.github.fate_grand_automata.accessibility.SharkWindow
import io.github.fate_grand_automata.scripts.SharkRecognition
import kotlinx.coroutines.delay
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.foundation.gestures.detectDragGestures
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Badge
import androidx.compose.material3.BadgedBox
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.input.pointer.pointerInput
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.compose.ui.zIndex
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.fate_grand_automata.scripts.enums.ScriptModeEnum
import io.github.fate_grand_automata.ui.FGATheme
import io.github.fate_grand_automata.ui.prefs.remember
import kotlinx.coroutines.flow.StateFlow

@Composable
fun ScriptRunnerUI(
    state: ScriptRunnerUIState,
    prefsCore: PrefsCore,
    completedRuns: StateFlow<Int>,
    updateState: (ScriptRunnerUIAction) -> Unit,
    onDrag: (Float, Float) -> Unit,
    enabled: Boolean,
    isRecording: Boolean
) {
    val hidePlayButton by prefsCore.hidePlayButton.remember()
    val script by prefsCore.scriptMode.remember()

    val completedRunsCount by completedRuns.collectAsState()

    FGATheme(
        darkTheme = true,
        background = Color.Transparent
    ) {
        Row(
            modifier = Modifier
                .padding(5.dp)
        ) {
            val dragModifier = Modifier
                .pointerInput(Unit) {
                    detectDragGestures { change, dragAmount ->
                        change.consume()
                        onDrag(dragAmount.x, dragAmount.y)
                    }
                }

            SharkIndicator(
                active = state == ScriptRunnerUIState.Running || !enabled,
                modifier = dragModifier
            )

            Surface(
                color = when (state) {
                    ScriptRunnerUIState.Running ->
                        MaterialTheme.colorScheme.surface.copy(
                            alpha = if (hidePlayButton && script == ScriptModeEnum.Battle) 0f else 0.5f
                        )
                    else -> MaterialTheme.colorScheme.surface
                },
                contentColor = when (state) {
                    ScriptRunnerUIState.Running -> {
                        val color = if (isRecording) MaterialTheme.colorScheme.error else Color.White
                        color.copy(
                            alpha = if (hidePlayButton && script == ScriptModeEnum.Battle) 0f else 0.5f
                        )
                    }
                    else -> Color.White
                },
                tonalElevation = 5.dp,
                shape = CircleShape,
                onClick = {
                    val action = when (state) {
                        ScriptRunnerUIState.Idle -> ScriptRunnerUIAction.Start
                        is ScriptRunnerUIState.Paused -> ScriptRunnerUIAction.Resume
                        ScriptRunnerUIState.Running -> ScriptRunnerUIAction.Pause
                    }

                    updateState(action)
                },
                enabled = enabled,
                modifier = dragModifier
            ) {
                BadgedBox(
                    badge = {
                        if (script == ScriptModeEnum.Battle && state == ScriptRunnerUIState.Running) {
                            Badge(
                                containerColor = Color.Transparent,
                                contentColor = Color(0xFFA6EEFF),
                                modifier = Modifier.offset(x = 8.dp)
                            ) {
                                Text(
                                    text = "$completedRunsCount",
                                    maxLines = 1
                                )
                            }
                        }
                    },
                    modifier = Modifier.padding(18.dp, 10.dp)
                ) {
                    Icon(
                        painter = when (state) {
                            ScriptRunnerUIState.Idle, is ScriptRunnerUIState.Paused -> painterResource(R.drawable.ic_play)
                            ScriptRunnerUIState.Running -> painterResource(R.drawable.ic_pause)
                        },
                        contentDescription = when (state) {
                            ScriptRunnerUIState.Idle -> "start"
                            is ScriptRunnerUIState.Paused -> "resume"
                            ScriptRunnerUIState.Running -> "pause"
                        }
                    )
                }
            }

            AnimatedVisibility(
                state is ScriptRunnerUIState.Paused,
                enter = fadeIn() + slideInHorizontally(),
                exit = fadeOut() + slideOutHorizontally(),
                modifier = Modifier
                    .offset(x = (-18).dp)
                    .zIndex(-1f)
            ) {
                Row {
                    val shape = RoundedCornerShape(0, 50, 50, 0)

                    Surface(
                        color = Color(0xFFCF6679),
                        contentColor = Color.White,
                        shape = shape,
                        onClick = { updateState(ScriptRunnerUIAction.Stop) },
                        modifier = dragModifier
                    ) {
                        Icon(
                            painterResource(R.drawable.ic_stop),
                            contentDescription = "stop",
                            modifier = Modifier
                                .padding(18.dp, 10.dp)
                                .padding(start = 8.dp)
                        )
                    }

                    state.let {
                        if (it is ScriptRunnerUIState.Paused && it.pausedStatus != null) {
                            Surface(
                                color = MaterialTheme.colorScheme.secondary,
                                contentColor = MaterialTheme.colorScheme.onSecondary,
                                tonalElevation = 5.dp,
                                shape = shape,
                                onClick = { updateState(ScriptRunnerUIAction.Status(it.pausedStatus)) },
                                modifier = dragModifier
                                    .offset(x = (-18).dp)
                                    .zIndex(-2f)
                            ) {
                                Icon(
                                    painterResource(R.drawable.ic_info),
                                    contentDescription = "status",
                                    modifier = Modifier
                                        .padding(18.dp, 10.dp)
                                        .padding(start = 8.dp)
                                )
                            }
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun SharkIndicator(active: Boolean, modifier: Modifier = Modifier) {
    var label by remember { mutableStateOf("確認中") }
    var detail by remember { mutableStateOf("") }
    var tint by remember { mutableStateOf(Color(0xFF8B929D)) }
    LaunchedEffect(active) {
        while (true) {
            val target = SharkWindow.preview()
            val snap = SharkRecognition.snapshot
            val now = System.nanoTime()
            val fresh = snap.captureAt != 0L && now - snap.captureAt < 3_000_000_000L
            val identified = snap.screenAt != 0L && now - snap.screenAt < 5_000_000_000L
            detail = target?.let { "${it.region.width}×${it.region.height}" } ?: ""
            when {
                target == null -> { label = "FGO未検出"; tint = Color(0xFFEF7373) }
                !target.focused -> { label = "フォーカス待ち"; tint = Color(0xFFF0B85C) }
                !active -> { label = "FGO検出・待機"; tint = Color(0xFF8B929D) }
                snap.failed -> { label = "画像取得失敗"; tint = Color(0xFFEF7373) }
                !fresh -> { label = "画像取得待ち"; tint = Color(0xFFF0B85C) }
                identified && snap.screen != null -> { label = snap.screen ?: "判定待ち"; tint = Color(0xFF74DA9A) }
                else -> { label = "画像OK・判定待ち"; tint = Color(0xFF80BFFF) }
            }
            delay(500)
        }
    }
    Surface(
        modifier = modifier.padding(end = 4.dp),
        color = Color(0xE8212937),
        shape = RoundedCornerShape(12.dp)
    ) {
        Row(
            verticalAlignment = Alignment.CenterVertically,
            modifier = Modifier.padding(4.dp)
        ) {
            Image(
                painter = painterResource(R.drawable.shark_suzune),
                contentDescription = "涼音ちゃん 認識状態",
                modifier = Modifier.size(32.dp).clip(CircleShape).border(2.dp, tint, CircleShape)
            )
            Column(modifier = Modifier.padding(start = 5.dp).widthIn(max = 108.dp)) {
                Text(label, color = tint, fontSize = 11.sp, maxLines = 2)
                if (detail.isNotEmpty()) Text(detail, color = Color.White, fontSize = 9.sp)
            }
        }
    }
}
