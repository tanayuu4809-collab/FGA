package io.github.fate_grand_automata.imaging

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.Display
import io.github.fate_grand_automata.accessibility.SharkWindow
import io.github.fate_grand_automata.accessibility.TapperService
import io.github.fate_grand_automata.scripts.FgoGameAreaManager
import io.github.fate_grand_automata.util.KnownException
import io.github.lib_automata.ColorManager
import io.github.lib_automata.Pattern
import io.github.lib_automata.RealScale
import io.github.lib_automata.ScreenshotService
import org.opencv.android.Utils
import org.opencv.core.Mat
import org.opencv.core.Rect
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import timber.log.Timber
import io.github.fate_grand_automata.util.SharkDiagnostics
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executor
import java.util.concurrent.TimeUnit
import kotlin.math.roundToInt

internal class SharkScreenshotService(private val colorManager: ColorManager) : ScreenshotService {
    private val rgba = Mat()
    private val scaled = Mat()
    private val output = Mat()
    private val pattern = DroidCvPattern(output, ownsMat = false)
    private var closed = false
    private var lastRequest = 0L

    private fun fail(reason: String = "no valid FGO screenshot"): Nothing {
        io.github.fate_grand_automata.scripts.SharkRecognition.captureFailed()
        SharkDiagnostics.write("Capture failed: $reason")
        throw KnownException(KnownException.Reason.NoScreenshotReceived)
    }

    private fun requestBitmap(): Bitmap {
        val service = TapperService.instance ?: fail()
        val result = CompletableFuture<Bitmap>()
        val wait = 400L - (SystemClock.elapsedRealtime() - lastRequest)
        if (wait > 0) SystemClock.sleep(wait)
        if (!SharkWindow.valid(false)) fail()
        lastRequest = SystemClock.elapsedRealtime()
        service.takeScreenshot(Display.DEFAULT_DISPLAY, Executor { it.run() }, object : AccessibilityService.TakeScreenshotCallback {
            override fun onSuccess(screenshot: AccessibilityService.ScreenshotResult) {
                val buffer = screenshot.hardwareBuffer
                var hardware: Bitmap? = null
                try {
                    hardware = Bitmap.wrapHardwareBuffer(buffer, screenshot.colorSpace)
                    val software = hardware?.copy(Bitmap.Config.ARGB_8888, false) ?: error("No bitmap")
                    if (!result.complete(software)) software.recycle()
                } catch (e: Exception) {
                    result.completeExceptionally(e)
                } finally {
                    hardware?.recycle()
                    buffer.close()
                }
            }

            override fun onFailure(errorCode: Int) {
                io.github.fate_grand_automata.scripts.SharkRecognition.captureFailed()
                SharkDiagnostics.write("Capture OS error: $errorCode")
                Timber.w("SHARK capture OS error %d", errorCode)
                result.completeExceptionally(IllegalStateException("Screenshot error " + errorCode))
            }
        })
        return try {
            result.get(3, TimeUnit.SECONDS)
        } catch (e: Exception) {
            if (!result.cancel(false) && !result.isCompletedExceptionally) result.getNow(null)?.recycle()
            Timber.w(e, "SHARK capture failed")
            fail(e.javaClass.simpleName)
        }
    }

    @Synchronized override fun takeScreenshot(): Pattern {
        if (closed) throw KnownException(KnownException.Reason.ScreenCaptureStopped)
        val region = SharkWindow.current?.region ?: fail()
        val bitmap = requestBitmap()
        try {
            if (!SharkWindow.valid(false) || region.right > bitmap.width || region.bottom > bitmap.height) fail("window bounds outside bitmap or changed: $region bitmap=${bitmap.width}x${bitmap.height}")

            // IMPORTANT: gestures are already transformed through FgoGameAreaManager,
            // which removes 16:9 borders from a narrow split pane. Recognition must use
            // that exact same game rectangle. Cropping the whole 720x477 window and then
            // scaling it to 1280x848 made image recognition disagree with tap coordinates.
            val gameAreaManager = FgoGameAreaManager(region.size) { region.location }
            val content = gameAreaManager.gameArea
            if (content.x < region.x || content.y < region.y ||
                content.right > region.right || content.bottom > region.bottom
            ) fail("game area outside selected window: window=$region content=$content")

            val scale = RealScale(gameAreaManager).screenToImage ?: 1.0
            val w = (content.width * scale).roundToInt()
            val h = (content.height * scale).roundToInt()
            if (w !in 1..8192 || h !in 1..8192 || w.toLong() * h > 12000000L) fail("scaled frame exceeds limit: ${w}x${h}")

            Utils.bitmapToMat(bitmap, rgba)
            val rect = Rect(content.x, content.y, content.width, content.height)
            rgba.submat(rect).use { source ->
                Imgproc.resize(source, scaled, Size(w.toDouble(), h.toDouble()), 0.0, 0.0,
                    if (scale > 1.0) Imgproc.INTER_CUBIC else Imgproc.INTER_AREA)
            }
            Imgproc.cvtColor(scaled, output, if (colorManager.isColor) Imgproc.COLOR_RGBA2BGR else Imgproc.COLOR_RGBA2GRAY)
            Timber.d("SHARK capture %dx%d window=%s content=%s scale=%.3f output=%dx%d", bitmap.width, bitmap.height, region, content, scale, w, h)
            SharkDiagnostics.write("Capture: ${bitmap.width}x${bitmap.height} window=$region content=$content scale=$scale output=${w}x${h}")
            io.github.fate_grand_automata.scripts.SharkRecognition.captured()
            return pattern
        } finally {
            bitmap.recycle()
        }
    }

    override fun startRecording(): AutoCloseable? = null

    @Synchronized override fun close() {
        if (closed) return
        closed = true
        rgba.release()
        scaled.release()
        output.release()
    }
}
