package io.github.fate_grand_automata.util

import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import io.github.fate_grand_automata.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Updates this build from the APKs that the fork's "Story mode APK" workflow publishes as
 * GitHub releases tagged `story-mode-<run number>-<attempt>`.
 */
object GithubUpdater {
    private const val REPO = "tanayuu4809-collab/FGA"
    private const val TAG_PREFIX = "story-mode-"

    data class Release(val tag: String, val runNumber: Int, val apkUrl: String)

    /**
     * The run number this build came from: the workflow sets the version name to
     * `story-mode-<run number>`. Null for builds made any other way.
     */
    val installedRunNumber: Int?
        get() = runNumberOf(BuildConfig.VERSION_NAME)

    private fun runNumberOf(name: String) =
        name.removePrefix(TAG_PREFIX)
            .takeIf { name.startsWith(TAG_PREFIX) }
            ?.substringBefore('-')
            ?.toIntOrNull()

    private fun open(url: String) =
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15_000
            readTimeout = 30_000
            setRequestProperty("Accept", "application/vnd.github+json")
            setRequestProperty("User-Agent", "FGA-updater")
        }

    suspend fun latest(): Release? = withContext(Dispatchers.IO) {
        val conn = open("https://api.github.com/repos/$REPO/releases?per_page=30")
        try {
            if (conn.responseCode != HttpURLConnection.HTTP_OK) {
                error("GitHub: HTTP ${conn.responseCode}")
            }
            val body = conn.inputStream.bufferedReader().use { it.readText() }

            Json.parseToJsonElement(body).jsonArray
                .mapNotNull { element ->
                    val release = element.jsonObject
                    val tag = release["tag_name"]?.jsonPrimitive?.content ?: return@mapNotNull null
                    val run = runNumberOf(tag) ?: return@mapNotNull null
                    val apk = (release["assets"] as? JsonArray)
                        ?.map { it as JsonObject }
                        ?.firstOrNull { it["name"]?.jsonPrimitive?.content?.endsWith(".apk") == true }
                        ?.get("browser_download_url")?.jsonPrimitive?.content
                        ?: return@mapNotNull null

                    Release(tag, run, apk)
                }
                .maxByOrNull { it.runNumber }
        } finally {
            conn.disconnect()
        }
    }

    private fun updateFile(context: Context) =
        File(context.cacheDir, "updates").apply { mkdirs() }.resolve("FGA-update.apk")

    /**
     * Downloads the APK, following GitHub's redirect to its storage host.
     */
    suspend fun download(
        context: Context,
        release: Release,
        onProgress: (Float?) -> Unit
    ): File = withContext(Dispatchers.IO) {
        val target = updateFile(context)
        var url = release.apkUrl

        repeat(5) {
            val conn = open(url).apply { instanceFollowRedirects = false }
            try {
                when (conn.responseCode) {
                    in 300..399 -> {
                        url = conn.getHeaderField("Location") ?: error("GitHub: redirect without Location")
                        return@repeat
                    }

                    HttpURLConnection.HTTP_OK -> {
                        val total = conn.contentLengthLong.takeIf { it > 0 }
                        var done = 0L
                        conn.inputStream.use { input ->
                            target.outputStream().use { output ->
                                val buffer = ByteArray(64 * 1024)
                                while (true) {
                                    val read = input.read(buffer)
                                    if (read < 0) break
                                    output.write(buffer, 0, read)
                                    done += read
                                    onProgress(total?.let { done.toFloat() / it })
                                }
                            }
                        }
                        return@withContext target
                    }

                    else -> error("GitHub: HTTP ${conn.responseCode}")
                }
            } finally {
                conn.disconnect()
            }
        }

        error("GitHub: too many redirects")
    }

    /**
     * Whether Android lets this app open the installer. If not, [openInstallPermission] sends
     * the user to the setting.
     */
    fun canInstall(context: Context) =
        Build.VERSION.SDK_INT < Build.VERSION_CODES.O ||
                context.packageManager.canRequestPackageInstalls()

    fun openInstallPermission(context: Context) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            context.startActivity(
                Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${context.packageName}")
                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            )
        }
    }

    fun install(context: Context, apk: File) {
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.updates", apk)

        context.startActivity(
            Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
        )
    }
}
