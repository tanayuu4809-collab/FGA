package io.github.fate_grand_automata.util

import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import androidx.core.content.FileProvider
import io.github.fate_grand_automata.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import java.io.File
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.zip.ZipFile

/**
 * Opt-in updater for this SHARK 9 fork only.
 * Uses public GitHub Releases. Never embeds credentials and never installs silently.
 */
object SharkUpdater {
    private const val releasesApi = "https://api.github.com/repos/tanayuu4809-collab/FGA/releases?per_page=30"
    private const val expectedApkName = "FGA-SHARK9-STABLE.apk"
    private const val releasePrefix = "https://github.com/tanayuu4809-collab/FGA/releases/download/"
    private const val maxApkBytes = 400L * 1024L * 1024L

    private data class Release(
        val code: Int,
        val tag: String,
        val url: String,
        val size: Long,
        val sha256: String?
    )

    suspend fun checkAndInstall(context: Context, report: (String) -> Unit) {
        try {
            report("GitHubの最新版を確認しています")
            val release = withContext(Dispatchers.IO) { findLatest() }
            if (release == null) {
                report("SHARK 9版のリリースが見つかりません")
                return
            }
            if (release.code <= BuildConfig.VERSION_CODE) {
                report("最新です（現在 v${BuildConfig.VERSION_CODE}）")
                return
            }
            if (!context.packageManager.canRequestPackageInstalls()) {
                report("更新を許可する設定画面を開きます。許可後にもう一度更新を押してください")
                val settings = Intent(
                    Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:${context.packageName}")
                ).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                context.startActivity(settings)
                return
            }

            report("v${release.code} をダウンロードしています")
            val apk = withContext(Dispatchers.IO) {
                download(context, release) { loaded ->
                    val pct = if (release.size > 0) (loaded * 100L / release.size).coerceIn(0L, 100L) else 0L
                    // Progress is intentionally only reported in coarse increments.
                    if (pct % 10L == 0L) report("ダウンロード中: ${pct}%")
                }
            }
            withContext(Dispatchers.IO) { validateApk(context, apk, release.code) }
            val uri = FileProvider.getUriForFile(
                context,
                "${context.packageName}.updater",
                apk
            )
            val install = Intent(Intent.ACTION_VIEW)
                .setDataAndType(uri, "application/vnd.android.package-archive")
                .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION or Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(install)
            report("Androidのインストール確認を開きました")
        } catch (e: Exception) {
            report("更新に失敗しました: ${e.message ?: e.javaClass.simpleName}")
            android.util.Log.e("SHARK updater", "Update failed", e)
        }
    }

    private fun request(url: String): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 15000
            readTimeout = 30000
            instanceFollowRedirects = true
            setRequestProperty("User-Agent", "Suzune-FGA-SHARK9-Updater")
            setRequestProperty("Accept", "application/vnd.github+json")
        }

    private fun findLatest(): Release? {
        val connection = request(releasesApi)
        try {
            check(connection.responseCode == 200) { "GitHub API HTTP ${connection.responseCode}" }
            val data = JSONArray(connection.inputStream.bufferedReader().use { it.readText() })
            val tagPattern = Regex("^shark9-stable-(\\d+)-(\\d+)$")
            var newest: Release? = null
            for (i in 0 until data.length()) {
                val entry = data.getJSONObject(i)
                if (entry.optBoolean("draft")) continue
                val tag = entry.optString("tag_name")
                val match = tagPattern.matchEntire(tag) ?: continue
                val code = match.groupValues[1].toIntOrNull() ?: continue
                val assets = entry.optJSONArray("assets") ?: continue
                for (j in 0 until assets.length()) {
                    val asset = assets.getJSONObject(j)
                    if (asset.optString("name") != expectedApkName) continue
                    val url = asset.optString("browser_download_url")
                    if (!url.startsWith("$releasePrefix$tag/") || !url.endsWith("/$expectedApkName")) continue
                    val size = asset.optLong("size", -1)
                    if (size !in 1..maxApkBytes) continue
                    val hash = asset.optString("digest")
                        .takeIf { it.matches(Regex("sha256:[a-fA-F0-9]{64}")) }
                        ?.removePrefix("sha256:")?.lowercase()
                    val candidate = Release(code, tag, url, size, hash)
                    if (newest == null || candidate.code > newest.code) newest = candidate
                }
            }
            return newest
        } finally {
            connection.disconnect()
        }
    }

    private fun download(context: Context, release: Release, reportBytes: (Long) -> Unit): File {
        val dir = File(context.cacheDir, "updates")
        check(dir.isDirectory || dir.mkdirs()) { "更新用フォルダを作成できません" }
        val apk = File(dir, "FGA-SHARK9-${release.code}.apk")
        val partial = File(dir, "FGA-SHARK9-${release.code}.part")
        partial.delete()
        val digest = MessageDigest.getInstance("SHA-256")
        val connection = request(release.url)
        try {
            check(connection.responseCode == 200) { "APK download HTTP ${connection.responseCode}" }
            var bytes = 0L
            var lastProgress = -1L
            connection.inputStream.use { input ->
                partial.outputStream().buffered().use { output ->
                    val buffer = ByteArray(64 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        bytes += count
                        check(bytes <= maxApkBytes) { "APKが大きすぎます" }
                        digest.update(buffer, 0, count)
                        output.write(buffer, 0, count)
                        val decade = bytes * 10L / release.size
                        if (decade != lastProgress) {
                            lastProgress = decade
                            reportBytes(bytes)
                        }
                    }
                }
            }
            check(bytes == release.size) { "APKサイズが一致しません" }
            val hash = digest.digest().joinToString("") { "%02x".format(it.toInt() and 0xff) }
            if (release.sha256 != null) check(hash == release.sha256) { "APKのSHA-256が一致しません" }
            ZipFile(partial).use { zip ->
                check(zip.getEntry("AndroidManifest.xml") != null) { "APK形式が不正です" }
            }
            apk.delete()
            check(partial.renameTo(apk)) { "APKを保存できません" }
            return apk
        } finally {
            connection.disconnect()
            partial.delete()
        }
    }

    @Suppress("DEPRECATION")
    private fun validateApk(context: Context, apk: File, expectedCode: Int) {
        val pm = context.packageManager
        val archive = pm.getPackageArchiveInfo(apk.absolutePath, PackageManager.GET_SIGNING_CERTIFICATES)
            ?: error("APKの情報を読み取れません")
        check(archive.packageName == context.packageName) { "別のアプリのAPKです" }
        check(archive.longVersionCode == expectedCode.toLong()) { "リリースのバージョンが一致しません" }
        check(archive.longVersionCode > BuildConfig.VERSION_CODE) { "古いAPKです" }
        val installed = pm.getPackageInfo(context.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        val oldSigners = installed.signingInfo?.apkContentsSigners?.map { it.toCharsString() }?.toSet()
        val newSigners = archive.signingInfo?.apkContentsSigners?.map { it.toCharsString() }?.toSet()
        check(!oldSigners.isNullOrEmpty() && oldSigners == newSigners) { "アプリ署名が一致しません" }
    }
}
