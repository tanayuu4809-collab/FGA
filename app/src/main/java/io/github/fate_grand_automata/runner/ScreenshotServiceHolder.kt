package io.github.fate_grand_automata.runner

import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.media.projection.MediaProjectionManager
import android.os.Build
import dagger.hilt.android.qualifiers.ApplicationContext
import dagger.hilt.android.scopes.ServiceScoped
import io.github.fate_grand_automata.imaging.MediaProjectionScreenshotService
import io.github.fate_grand_automata.root.RootScreenshotService
import io.github.fate_grand_automata.root.SuperUser
import io.github.fate_grand_automata.scripts.FgoGameAreaManager
import io.github.fate_grand_automata.scripts.prefs.IPreferences
import io.github.fate_grand_automata.scripts.prefs.wantsMediaProjectionToken
import io.github.fate_grand_automata.util.DisplayHelper
import io.github.fate_grand_automata.util.StorageProvider
import io.github.fate_grand_automata.util.makeLandscape
import io.github.lib_automata.ColorManager
import io.github.lib_automata.Location
import io.github.lib_automata.PlatformImpl
import io.github.lib_automata.RealScale
import io.github.lib_automata.ResizedScreenshotProvider
import io.github.lib_automata.ScreenshotService
import io.github.lib_automata.Size
import timber.log.Timber
import javax.inject.Inject
import kotlin.math.roundToInt

@ServiceScoped
class ScreenshotServiceHolder @Inject constructor(
    @param:ApplicationContext private val context: Context,
    private val prefs: IPreferences,
    private val storageProvider: StorageProvider,
    private val display: DisplayHelper,
    private val colorManager: ColorManager,
    private val mediaProjectionManager: MediaProjectionManager,
    private val platformImpl: PlatformImpl,
    private val prefsCore: PrefsCore
) : AutoCloseable {
    var screenshotService: ScreenshotService? = null
        private set

    fun prepareScreenshotService() {
        if (prefsCore.gameAreaMode.get() == GameAreaMode.Split) {
            prepareSplitScreenshotService()
            return
        }

        val landscapeMetrics = display.metrics.makeLandscape()
        val size = Size(landscapeMetrics.widthPixels, landscapeMetrics.heightPixels)
        val scale = RealScale(
            gameAreaManager = FgoGameAreaManager(
                size,
                offset = { Location() }
            )
        ).screenToImage

        screenshotService = try {
            if (prefs.wantsMediaProjectionToken) {
                // Cloning the Intent allows reuse.
                // Otherwise, the Intent gets consumed and MediaProjection cannot be started multiple times.
                val token = ScriptRunnerService.mediaProjectionToken?.clone() as Intent

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    // not allowed to reuse tokens on Android 14
                    ScriptRunnerService.mediaProjectionToken = null
                }

                val mediaProjection =
                    mediaProjectionManager.getMediaProjection(Activity.RESULT_OK, token)

                if (mediaProjection == null) {
                    Timber.e("MediaProjection is null, cannot prepare screenshot service")

                    null
                } else {
                    val scaledSize = size * (scale ?: 1.0)
                    val scaledDensity = (landscapeMetrics.densityDpi / (scale ?: 1.0)).roundToInt()

                    MediaProjectionScreenshotService(
                        context,
                        mediaProjection,
                        scaledSize,
                        scaledDensity,
                        storageProvider,
                        colorManager
                    )
                }
            } else {
                val rootSS = RootScreenshotService(
                    SuperUser(),
                    colorManager
                )

                if (scale != null) {
                    ResizedScreenshotProvider(
                        rootSS,
                        scale,
                        platformImpl
                    )
                } else rootSS
            }
        } catch (e: Exception) {
            Timber.e(e, "Error preparing screenshot service")
            null
        }
    }

    /**
     * For [GameAreaMode.Split]: FGO's window is a landscape part of a portrait screen, smaller
     * than the 720p images get matched at, and it can move between runs. So the screen is
     * captured as it is, unrotated and at its own size, and [ScreenshotManager] crops FGO's window
     * out of each capture and scales it up.
     */
    private fun prepareSplitScreenshotService() {
        val metrics = display.metrics
        val size = Size(metrics.widthPixels, metrics.heightPixels)

        screenshotService = try {
            if (!prefs.wantsMediaProjectionToken) {
                Timber.e("Split screen needs screen capture through MediaProjection")
                null
            } else {
                val token = ScriptRunnerService.mediaProjectionToken?.clone() as Intent

                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    // not allowed to reuse tokens on Android 14
                    ScriptRunnerService.mediaProjectionToken = null
                }

                mediaProjectionManager.getMediaProjection(Activity.RESULT_OK, token)
                    ?.let { mediaProjection ->
                        MediaProjectionScreenshotService(
                            context,
                            mediaProjection,
                            size,
                            metrics.densityDpi,
                            storageProvider,
                            colorManager,
                            screenScale = 1.0
                        )
                    }
                    ?: run {
                        Timber.e("MediaProjection is null, cannot prepare screenshot service")
                        null
                    }
            }
        } catch (e: Exception) {
            Timber.e(e, "Error preparing split screen screenshot service")
            null
        }
    }

    override fun close() {
        screenshotService?.close()
        screenshotService = null
    }
}