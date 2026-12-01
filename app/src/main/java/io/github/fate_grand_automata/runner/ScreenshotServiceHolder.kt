package io.github.fate_grand_automata.runner

import io.github.fate_grand_automata.imaging.SplitScreenshotService
import io.github.fate_grand_automata.util.SplitScreen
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
    private val prefsCore: PrefsCore,
    private val splitScreen: SplitScreen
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
     * For [GameAreaMode.Split]: the real screen is captured as it is (portrait, native size), and
     * [SplitScreenshotService] turns each capture into one of the virtual landscape screen FGO
     * lays itself out for, at the scale images are matched at.
     */
    private fun prepareSplitScreenshotService() {
        val metrics = display.metrics
        val screenSize = Size(metrics.widthPixels, metrics.heightPixels)

        val virtualSize = splitScreen.virtualSize
        val imageScale = RealScale(
            gameAreaManager = FgoGameAreaManager(virtualSize, offset = { Location() })
        ).screenToImage ?: 1.0
        val imageSize = virtualSize * imageScale

        Timber.i("Split screen capture: screen $screenSize, virtual $virtualSize, images $imageSize")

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
                        SplitScreenshotService(
                            MediaProjectionScreenshotService(
                                context,
                                mediaProjection,
                                screenSize,
                                metrics.densityDpi,
                                storageProvider,
                                colorManager
                            ),
                            splitScreen,
                            imageSize,
                            platformImpl.getResizableBlankPattern()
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