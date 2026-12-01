package io.github.fate_grand_automata.util

import android.util.Log
import timber.log.Timber
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Keeps the most recent log lines in memory so users can share them from the home screen.
 * There is no other way to get logs off devices without adb, which remote debugging relies on.
 */
object LogBuffer {
    private const val MAX_LINES = 1000

    private val lines = ArrayDeque<String>()
    private val timeFormat = SimpleDateFormat("HH:mm:ss.SSS", Locale.US)

    fun text(): String = synchronized(lines) { lines.joinToString("\n") }

    class Tree : Timber.Tree() {
        override fun isLoggable(tag: String?, priority: Int) = priority >= Log.DEBUG

        override fun log(priority: Int, tag: String?, message: String, t: Throwable?) {
            val level = when (priority) {
                Log.DEBUG -> "D"
                Log.INFO -> "I"
                Log.WARN -> "W"
                Log.ERROR -> "E"
                else -> priority.toString()
            }
            val line = buildString {
                append(timeFormat.format(Date())).append(' ').append(level).append(' ')
                if (tag != null) append(tag).append(": ")
                append(message)
                if (t != null) append('\n').append(Log.getStackTraceString(t))
            }

            synchronized(lines) {
                lines.addLast(line)
                while (lines.size > MAX_LINES) lines.removeFirst()
            }
        }
    }
}
