package io.github.fate_grand_automata.util

import timber.log.Timber
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.provider.Settings
import androidx.core.content.FileProvider
import io.github.fate_grand_automata.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Updates this build from the APK that the fork's "Story mode APK" workflow keeps in the
 * `story-mode-stable` or `story-mode-latest` release, next to a `version.txt` holding its run
 * number.
 *
 * Release downloads go through github.com, not the REST API, whose 60 requests per hour
 * without a login are easily used up on a shared (mobile or emulator) IP and answer 403.
 */
object GithubUpdater {
    private const val REPO = "tanayuu4809-collab/FGA"
    private const val TAG_PREFIX = "story-mode-"
    private const val RELEASES = "https://github.com/$REPO/releases/download"

    /**
     * [apkUrls] in order of preference: the APK for this device's ABI (a quarter to a half of
     * the size), then the universal one, which older releases only have.
     */
    data class Release(val tag: String, val runNumber: Int, val apkUrls: List<String>)

    private val abiSuffix: String?
        get() = Build.SUPPORTED_ABIS.firstNotNullOfOrNull {
            when (it) {
                "arm64-v8a" -> "arm64"
                "x86_64" -> "x86_64"
                else -> null
            }
        }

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
            instanceFollowRedirects = false
            setRequestProperty("User-Agent", "FGA-updater")
        }

    /**
     * Opens [url], following GitHub's redirects to its storage host. The caller disconnects.
     */
    private fun get(url: String): HttpURLConnection {
        var current = url
        repeat(5) {
            val conn = open(current)
            when (conn.responseCode) {
                in 300..399 -> {
                    current = conn.getHeaderField("Location")
                        ?: error("GitHub: redirect without Location")
                    conn.disconnect()
                }

                HttpURLConnection.HTTP_OK -> return conn

                else -> {
                    val code = conn.responseCode
                    conn.disconnect()
                    error("GitHub: HTTP $code")
                }
            }
        }
        error("GitHub: too many redirects")
    }

    /**
     * The newest build of a channel: `story-mode-stable` holds builds promoted by hand,
     * `story-mode-latest` every build.
     */
    suspend fun latest(stable: Boolean): Release = withContext(Dispatchers.IO) {
        val base = "$RELEASES/" + if (stable) "story-mode-stable" else "story-mode-latest"
        val conn = get("$base/version.txt")
        val run = try {
            conn.inputStream.bufferedReader().use { it.readText() }.trim().toInt()
        } finally {
            conn.disconnect()
        }

        Release(
            "$TAG_PREFIX$run",
            run,
            listOfNotNull(
                abiSuffix?.let { "$base/FGA-STORY-MODE-$it.apk" },
                "$base/FGA-STORY-MODE.apk"
            )
        )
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
        val conn = release.apkUrls.firstNotNullOfOrNull { url ->
            try {
                get(url).also { Timber.i("Updating from $url") }
            } catch (e: Exception) {
                Timber.w(e, "Couldn't get $url")
                null
            }
        } ?: error("GitHub: no APK to download")

        try {
            val total = conn.contentLengthLong.takeIf { it > 0 }
            var done = 0L
            var lastPercent = -1
            conn.inputStream.use { input ->
                target.outputStream().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val read = input.read(buffer)
                        if (read < 0) break
                        output.write(buffer, 0, read)
                        done += read

                        // The APK is ~250 MB; only report whole percents
                        val percent = total?.let { (done * 100 / it).toInt() } ?: -1
                        if (percent != lastPercent) {
                            lastPercent = percent
                            onProgress(total?.let { done.toFloat() / it })
                        }
                    }
                }
            }
        } finally {
            conn.disconnect()
        }

        target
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
