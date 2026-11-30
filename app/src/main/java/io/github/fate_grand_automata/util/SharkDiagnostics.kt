package io.github.fate_grand_automata.util

import android.content.Context
import android.content.ClipData
import androidx.core.content.FileProvider
import android.content.Intent
import android.os.Build
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

internal object SharkDiagnostics {
    private const val LIMIT = 65536L
    private var app: Context? = null

    @Synchronized fun init(context: Context) {
        app = context.applicationContext
    }

    @Synchronized fun write(message: String) {
        val c = app ?: return
        runCatching {
            val file = File(c.filesDir, "shark-diagnostic.log")
            val old = File(c.filesDir, "shark-diagnostic.previous.log")
            if (file.length() >= LIMIT) {
                old.delete()
                if (!file.renameTo(old)) file.delete()
            }
            val time = SimpleDateFormat("HH:mm:ss.SSS", Locale.ROOT).format(Date())
            file.appendText("$time $message\n", Charsets.UTF_8)
        }
    }

    @Synchronized private fun read(context: Context): String = buildString {
        appendLine("FGA SHARK diagnostics")
        appendLine("Android ${Build.VERSION.RELEASE} SDK ${Build.VERSION.SDK_INT} / ${Build.MODEL}")
        // Export the live recognition trace even when farming is stalled and no
        // Script EXIT event has been generated yet. This changes diagnostics only.
        appendLine("Live recognition: " + io.github.fate_grand_automata.scripts.SharkRecognition.trace())
        for (name in listOf("shark-diagnostic.previous.log", "shark-diagnostic.log")) {
            val file = File(context.filesDir, name)
            if (file.isFile) append(runCatching { file.readText(Charsets.UTF_8) }.getOrDefault(""))
        }
    }

    /**
     * Export a real UTF-8 .txt attachment, not an ACTION_SEND text snippet.
     * The receiver (including ChatGPT) can attach/open the file directly.
     */
    fun share(context: Context) {
        init(context)
        try {
            val directory = File(context.cacheDir, "diagnostics")
            check(directory.isDirectory || directory.mkdirs()) {
                "診断ログ用フォルダを作成できません"
            }
            val time = SimpleDateFormat("yyyyMMdd-HHmmss", Locale.ROOT).format(Date())
            val txt = File(directory, "FGA-SHARK9-diagnostic-$time.txt")
            txt.writeText(read(context), Charsets.UTF_8)
            val uri = FileProvider.getUriForFile(
                context,
                "${context.packageName}.updater",
                txt
            )
            val intent = Intent(Intent.ACTION_SEND).apply {
                type = "text/plain"
                putExtra(Intent.EXTRA_STREAM, uri)
                clipData = ClipData.newRawUri("FGA SHARK9 diagnostic", uri)
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                if (context !is android.app.Activity) {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
            }
            val chooser = Intent.createChooser(intent, "診断TXTを共有")
            if (context !is android.app.Activity) {
                chooser.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            context.startActivity(chooser)
        } catch (e: Exception) {
            android.util.Log.e("SHARK diagnostics", "Failed to export TXT", e)
            android.widget.Toast.makeText(
                context, "診断TXTを共有できません: ${e.message}",
                android.widget.Toast.LENGTH_LONG
            ).show()
        }
    }
}
