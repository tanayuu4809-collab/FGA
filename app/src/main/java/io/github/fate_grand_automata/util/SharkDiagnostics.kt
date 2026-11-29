package io.github.fate_grand_automata.util

import android.content.Context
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
        for (name in listOf("shark-diagnostic.previous.log", "shark-diagnostic.log")) {
            val file = File(context.filesDir, name)
            if (file.isFile) append(runCatching { file.readText(Charsets.UTF_8) }.getOrDefault(""))
        }
    }

    fun share(context: Context) {
        init(context)
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, read(context))
        }
        context.startActivity(Intent.createChooser(intent, "SHARK診断ログ"))
    }
}
