package io.github.fate_grand_automata.runner

import kotlinx.coroutines.withContext
import kotlinx.coroutines.flow.drop
import kotlinx.coroutines.Dispatchers
import android.app.Service
import android.content.Context
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.android.scopes.ServiceScoped
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.di.service.ServiceCoroutineScope
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.fate_grand_automata.scripts.prefs.IPreferences
import io.github.fate_grand_automata.scripts.prefs.wantsMediaProjectionToken
import io.github.fate_grand_automata.util.DisplayHelper
import io.github.fate_grand_automata.util.ImageLoader
import io.github.fate_grand_automata.util.ScreenOffReceiver
import io.github.fate_grand_automata.util.ScriptMessages
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import timber.log.Timber
import javax.inject.Inject
import kotlin.time.Duration.Companion.seconds

@ServiceScoped
class ScriptRunnerServiceController @Inject constructor(
    private val service: Service,
    @param:ApplicationContext private val context: Context,
    private val scriptManager: ScriptManager,
    private val screenshotServiceHolder: ScreenshotServiceHolder,
    private val imageLoader: ImageLoader,
    private val overlay: ScriptRunnerOverlay,
    private val prefs: IPreferences,
    private val prefsCore: PrefsCore,
    private val notification: ScriptRunnerNotification,
    private val displayHelper: DisplayHelper,
    private val messages: ScriptMessages,
    private val messageBox: ScriptRunnerMessageBox,
    @param:ServiceCoroutineScope private val scope: CoroutineScope
) {
    private val screenOffReceiver = ScreenOffReceiver()

    fun onDestroy() {
        Timber.i("Script runner service destroyed")

        scriptManager.stopScript()
        // onScriptExit runs on `scope`, which is cancelled below, so free the OCR engine here
        scriptManager.releaseOcrService()
        screenshotServiceHolder.close()

        imageLoader.clearImageCache()

        overlay.hide()
        scope.cancel()

        screenOffReceiver.unregister(service)
    }

    fun onCreate() {
        Timber.i("Script runner service created")

        // Only claim the mediaProjection FGS type while we actually hold consent for it,
        // otherwise Android 14+ throws a SecurityException out of Service.onCreate().
        val hasMediaProjectionToken = ScriptRunnerService.mediaProjectionToken != null

        if (!notification.show(withMediaProjection = hasMediaProjectionToken)) {
            // We're not allowed to be a foreground service, and the system kills us within
            // 5s if we stay up without one. Go away quietly instead.
            Timber.e("Stopping the service because it couldn't be promoted to the foreground")
            service.stopSelf()
            return
        }

        screenOffReceiver.register(service) {
            Timber.v("SCREEN OFF")

            scriptManager.pause(ScriptManager.PauseAction.Pause).let { success ->
                if (success) {
                    val title = context.getString(R.string.script_paused)
                    val msg = context.getString(R.string.screen_turned_off)
                    messages.notify(msg)

                    scope.launch {
                        messageBox.show(title, msg)
                    }
                }
            }
        }

        // The play button depends on the game area mode (split screen shows it in portrait), and
        // the capture is set up for the mode the service started with
        scope.launch {
            prefsCore.gameAreaMode.asFlow().drop(1).collect {
                withContext(Dispatchers.Main) {
                    messages.toast(context.getString(R.string.game_area_mode_changed_restart))
                    onScreenConfigChanged()
                }
            }
        }

        val willAskForToken = prefs.wantsMediaProjectionToken && !hasMediaProjectionToken
        Timber.i(
            "Service start: token=$hasMediaProjectionToken, wantsToken=${prefs.wantsMediaProjectionToken}, " +
                    "gameAreaMode=${prefsCore.gameAreaMode.get()}, metrics=${displayHelper.metrics.let { "${it.widthPixels}x${it.heightPixels}" }}"
        )

        if (!willAskForToken) {
            if (shouldDisplayPlayButton()) {
                overlay.show()
            }

            screenshotServiceHolder.prepareScreenshotService()
        }
    }

    fun onScreenConfigChanged() {
        if (shouldDisplayPlayButton()) {
            overlay.show()
        } else {
            overlay.hide()

            // Pause if script is running
            scope.launch {
                // This delay is to avoid race-condition with screen turn OFF listener
                delay(1.seconds)

                scriptManager.pause(ScriptManager.PauseAction.Pause).let { success ->
                    if (success) {
                        val msg = context.getString(R.string.script_paused)
                        messages.toast(msg)
                    }
                }
            }
        }
    }

    private fun shouldDisplayPlayButton(): Boolean {
        val isLandscape = displayHelper.metrics.let { it.widthPixels >= it.heightPixels }

        Timber.v(if (isLandscape) "LANDSCAPE" else "PORTRAIT")

        // Upstream hides the play button in portrait. This fork keeps it: on a SHARK 9, FGO runs
        // in a split screen window inside a portrait screen. ScriptManager refuses to start in
        // portrait unless the game area mode fits.
        return true
    }

    fun onNewMediaProjectionToken() {
        Timber.i("New MediaProjection token")
        // We came up without a token, so the service is only running as specialUse. Android 14+
        // wants the mediaProjection type active before getMediaProjection() is called, and now
        // that consent has been granted we're allowed to add it.
        if (!notification.show(withMediaProjection = true)) {
            Timber.e("Stopping the service because the mediaProjection type was rejected")
            service.stopSelf()
            return
        }

        screenshotServiceHolder.prepareScreenshotService()

        if (shouldDisplayPlayButton()) {
            overlay.show()
        }
    }
}