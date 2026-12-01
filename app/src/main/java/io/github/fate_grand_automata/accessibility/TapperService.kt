package io.github.fate_grand_automata.accessibility

import android.accessibilityservice.AccessibilityService
import android.content.Intent
import android.graphics.Rect
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.widget.Toast
import androidx.compose.runtime.State
import androidx.compose.runtime.mutableStateOf
import io.github.fate_grand_automata.scripts.enums.GameServer
import io.github.fate_grand_automata.scripts.enums.GameServers
import timber.log.Timber

class TapperService : AccessibilityService() {
    companion object {
        private val mServiceStarted = mutableStateOf(false)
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
    fun findFgoContentBounds(): Rect? =
        try {
            windows.firstNotNullOfOrNull { window ->
                val root = window.root ?: return@firstNotNullOfOrNull null
                val packageName = root.packageName?.toString()
                if (packageName == null || GameServers.fromPackageName(packageName) == null) {
                    return@firstNotNullOfOrNull null
                }

                val surface = findSurface(root, depth = 0)
                val rootBounds = Rect().also { root.getBoundsInScreen(it) }
                val windowBounds = Rect().also { window.getBoundsInScreen(it) }
                Timber.i("FGO window $windowBounds, content $rootBounds, surface $surface")

                listOfNotNull(surface, rootBounds, windowBounds).firstOrNull { !it.isEmpty }
            }
        } catch (e: Exception) {
            Timber.e(e, "Failed to read the FGO window")
            null
        }

    /**
     * Whether FGO's window has input focus; null when its window isn't found. In a split screen,
     * touching the other app (or FGA's own dialogs) takes focus away from FGO.
     */
    fun isFgoFocused(): Boolean? =
        try {
            windows.firstOrNull { window ->
                window.root?.packageName?.toString()
                    ?.let { GameServers.fromPackageName(it) } != null
            }?.isFocused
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