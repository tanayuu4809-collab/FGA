package io.github.fate_grand_automata.ui.main

import android.content.Intent
import android.os.Build
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Share
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import io.github.fate_grand_automata.BuildConfig
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.ui.icon
import io.github.fate_grand_automata.ui.prefs.Preference
import io.github.fate_grand_automata.util.LogBuffer

/**
 * Shares the recent log as text, for debugging on devices without adb.
 */
@Composable
fun ShareLogsPreference() {
    val context = LocalContext.current

    Preference(
        title = stringResource(R.string.p_share_logs),
        summary = stringResource(R.string.p_share_logs_summary),
        icon = icon(Icons.Default.Share),
        onClick = {
            val header = "FGA ${BuildConfig.VERSION_NAME} (${BuildConfig.VERSION_CODE}), " +
                    "${Build.MANUFACTURER} ${Build.MODEL}, Android ${Build.VERSION.RELEASE} (SDK ${Build.VERSION.SDK_INT})"

            val send = Intent(Intent.ACTION_SEND)
                .setType("text/plain")
                .putExtra(Intent.EXTRA_SUBJECT, "FGA log")
                .putExtra(Intent.EXTRA_TEXT, header + "\n\n" + LogBuffer.text())

            context.startActivity(
                Intent.createChooser(send, null).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }
    )
}
