package io.github.fate_grand_automata.accessibility

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.graphics.Rect
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.view.accessibility.AccessibilityWindowInfo
import android.widget.Toast
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableStateOf
import io.github.fate_grand_automata.scripts.enums.GameServer
import io.github.fate_grand_automata.scripts.enums.GameServers
import timber.log.Timber

class TapperService : AccessibilityService() {
    companion object {
        private val mServiceStarted = mutableStateOf(false)

        private val FGO_TITLE = Regex("Fate|FGO|グランドオーダー|命運|페이트", RegexOption.IGNORE_CASE)
        val serviceStarted: State<Boolean> = mServiceStarted

        var instance: TapperService? = null
            private set(value) {
                field = value
                mServiceStarted.value = value != null
            }
    }

    override fun onServiceConnected() {
        Timber.i("Accessibility Service bound to system")

        // We only want events from FGO
        serviceInfo = serviceInfo.apply {
            packageNames = GameServers.packageNames.keys.toTypedArray()
        }

        instance = this

        super.onServiceConnected()
    }

    override fun onUnbind(intent: Intent?): Boolean {
        Timber.i("Accessibility Service unbind")
        Toast.makeText(this, "FGA Accessibility stopped", Toast.LENGTH_SHORT).show()
        instance = null

        return super.onUnbind(intent)
    }

    /**
     * The server of the last FGO app seen in the foreground, or null if none has been seen yet.
     * Only packages in [GameServers.packageNames] are detected, so unlisted FGO versions and FGO
     * running inside an app cloner leave this null.
     */
    var detectedFgoServer: GameServer? = null
        private set

    /**
     * This method is called on any subscribed [AccessibilityEvent] in tapper_service.xml.
     *
     * When the app in the foreground changes, this method will check if the foreground app is one
     * of the FGO APKs.
     */
    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        when (event?.eventType) {
            AccessibilityEvent.TYPE_WINDOW_STATE_CHANGED -> {
                val foregroundAppName = event.packageName?.toString()
                    ?: return

                GameServers.fromPackageName(foregroundAppName)?.let { server ->
                    Timber.d("Detected FGO: $server")

                    detectedFgoServer = server
                }
            }

            else -> {}
        }
    }

    /**
     * Where FGO draws on screen, for [GameAreaMode.Split]; null when no window of a known FGO
     * package is showing.
     *
     * The game draws into a SurfaceView, which can be smaller than its window: in a portrait
     * split screen, the window reaches under the status bar while the game starts below it.
     * So the SurfaceView's bounds are preferred, then the window content's, then the window's.
     *
     * Needs `flagRetrieveInteractiveWindows`, `flagIncludeNotImportantViews` and
     * `canRetrieveWindowContent` in tapper_service.xml.
     */
    enum class BoundsSource { Surface, Content, Window }

    data class FgoBounds(val rect: Rect, val source: BoundsSource)

    fun findFgoContentBounds(): FgoBounds? =
        try {
            findFgoWindow()?.let { (window, root) ->
                val surface = root?.let { findSurface(it, depth = 0) }
                val rootBounds = root?.let { Rect().also { r -> it.getBoundsInScreen(r) } }
                val windowBounds = Rect().also { window.getBoundsInScreen(it) }
                Timber.v("FGO window $windowBounds, content $rootBounds, surface $surface")

                listOf(
                    surface to BoundsSource.Surface,
                    rootBounds to BoundsSource.Content,
                    windowBounds to BoundsSource.Window
                ).firstNotNullOfOrNull { (rect, source) ->
                    rect?.takeIf { !it.isEmpty }?.let { FgoBounds(it, source) }
                }
            }
        } catch (e: Exception) {
            Timber.e(e, "Failed to read the FGO window")
            null
        }

    /**
     * The server of the FGO window on screen, for when no FGO window event was seen since FGA
     * started: in a split screen FGO can stay on screen the whole time and never send one.
     */
    fun findFgoServerOnScreen(): GameServer? =
        try {
            findFgoWindow()?.second?.packageName?.toString()
                ?.let { GameServers.fromPackageName(it) }
        } catch (e: Exception) {
            Timber.e(e, "Failed to read the FGO window")
            null
        }

    /**
     * FGO's window and its root node. The root's package name identifies the app; when the root
     * can't be read, the window title is tried. The root is null then.
     */
    private fun findFgoWindow(): Pair<AccessibilityWindowInfo, AccessibilityNodeInfo?>? {
        val all = windows
        all.forEach { window ->
            val root = window.root ?: return@forEach
            val packageName = root.packageName?.toString() ?: return@forEach
            if (GameServers.fromPackageName(packageName) != null) {
                return window to root
            }
        }

        return all
            .firstOrNull { window ->
                window.type == AccessibilityWindowInfo.TYPE_APPLICATION &&
                        window.title?.toString()?.let { FGO_TITLE.containsMatchIn(it) } == true
            }
            ?.also { Timber.i("FGO window found by its title: ${it.title}") }
            ?.let { it to null }
            .also { if (it == null) Timber.w("FGO window not found among ${all.map { w -> w.title }}") }
    }

    /**
     * Whether FGO's window has input focus; null when its window isn't found. In a split screen,
     * touching the other app (or FGA's own dialogs) takes focus away from FGO.
     */
    fun isFgoFocused(): Boolean? =
        try {
            findFgoWindow()?.first?.isFocused
        } catch (e: Exception) {
            Timber.e(e, "Failed to read FGO's window focus")
            null
        }

    private fun findSurface(node: AccessibilityNodeInfo, depth: Int): Rect? {
        if (node.className?.contains("SurfaceView") == true) {
            return Rect().also { node.getBoundsInScreen(it) }.takeIf { !it.isEmpty }
        }
        if (depth >= 6) return null

        return (0 until node.childCount).firstNotNullOfOrNull { i ->
            node.getChild(i)?.let { findSurface(it, depth + 1) }
        }
    }

    override fun onInterrupt() {}
}