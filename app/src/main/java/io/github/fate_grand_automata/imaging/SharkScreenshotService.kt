package io.github.fate_grand_automata.imaging

import android.accessibilityservice.AccessibilityService
import android.graphics.Bitmap
import android.os.SystemClock
import android.view.Display
import io.github.fate_grand_automata.accessibility.SharkWindow
import io.github.fate_grand_automata.accessibility.TapperService
import io.github.fate_grand_automata.util.KnownException
import io.github.lib_automata.ColorManager
import io.github.lib_automata.Pattern
import io.github.lib_automata.Region
import io.github.lib_automata.ScreenshotService
import org.opencv.android.Utils
import org.opencv.core.Mat
import org.opencv.core.Rect
import org.opencv.core.Size
import org.opencv.imgproc.Imgproc
import timber.log.Timber
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Executor
import java.util.concurrent.TimeUnit
import kotlin.math.abs
import kotlin.math.roundToInt

internal class SharkScreenshotService(
    private val colorManager: ColorManager
) : ScreenshotService {
    private val rgba = Mat()
    private val resized = Mat()
    private val output = Mat()
    private val pattern = DroidCvPattern(output, ownsMat = false)

    private var closed = false
    private var lastRequest = 0L

    private fun fail(reason: String): Nothing {
        Timber.w("SHARK screenshot failed: %s", reason)
        throw KnownException(KnownException.Reason.NoScreenshotReceived)
    }

    private fun requestBitmap(): Bitmap {
        val service = TapperService.instance ?: fail("accessibility service unavailable")
        val minGap = 350L
        val remaining = minGap - (SystemClock.elapsedRealtime() - lastRequest)
        if (remaining > 0) SystemClock.sleep(remaining)

        if (!SharkWindow.valid(false)) fail("FGO window changed")
        lastRequest = SystemClock.elapsedRealtime()

        val result = CompletableFuture<Bitmap>()
        service.takeScreenshot(
            Display.DEFAULT_DISPLAY,
            Executor { it.run() },
            object : AccessibilityService.TakeScreenshotCallback {
                override fun onSuccess(screenshot: AccessibilityService.ScreenshotResult) {
                    val buffer = screenshot.hardwareBuffer
                    var hardware: Bitmap? = null
                    try {
                        hardware = Bitmap.wrapHardwareBuffer(buffer, screenshot.colorSpace)
                        val software = hardware?.copy(Bitmap.Config.ARGB_8888, false)
                            ?: error("No software bitmap")
                        if (!result.complete(software)) software.recycle()
                    } catch (e: Exception) {
                        result.completeExceptionally(e)
                    } finally {
                        hardware?.recycle()
                        buffer.close()
                    }
                }

                override fun onFailure(errorCode: Int) {
                    result.completeExceptionally(
                        IllegalStateException("Accessibility screenshot error $errorCode")
                    )
                }
            }
        )

        return try {
            result.get(3, TimeUnit.SECONDS)
        } catch (e: Exception) {
            Timber.w(e, "SHARK accessibility screenshot error")
            fail(e.javaClass.simpleName)
        }
    }

    private fun detectContentRegion(frame: Mat, window: Region): Region {
        val expectedHeight = (window.width * 9.0 / 16.0).roundToInt()
        val tolerance = maxOf(4, window.width / 70)

        if (abs(window.height - expectedHeight) <= tolerance) return window
        if (window.height < expectedHeight || expectedHeight <= 0) {
            return SharkWindow.currentContentRegion()
        }

        val left = window.x + window.width * 3 / 10
        val right = window.right - window.width * 3 / 10

        fun darkRow(y: Int): Boolean {
            if (y !in 0 until frame.rows()) return false
            val step = maxOf(1, (right - left) / 20)
            var sampled = 0
            var dark = 0
            var x = left
            while (x < right) {
                if (x in 0 until frame.cols()) {
                    val px = frame.get(y, x)
                    if (px != null && px.size >= 3) {
                        sampled++
                        if (maxOf(px[0], px[1], px[2]) < 32.0) dark++
                    }
                }
                x += step
            }
            return sampled >= 8 && dark * 10 >= sampled * 9
        }

        var top = window.y
        var bottom = window.bottom
        while (top < bottom && darkRow(top)) top++
        while (bottom > top && darkRow(bottom - 1)) bottom--

        val detectedHeight = bottom - top
        return if (abs(detectedHeight - expectedHeight) <= tolerance) {
            Region(window.x, top, window.width, detectedHeight)
        } else {
            SharkWindow.currentContentRegion()
        }
    }

    @Synchronized
    override fun takeScreenshot(): Pattern {
        if (closed) throw KnownException(KnownException.Reason.ScreenCaptureStopped)
        val target = SharkWindow.current ?: fail("FGO window not selected")
        val bitmap = requestBitmap()

        try {
            if (!SharkWindow.valid(false)) fail("FGO window changed during capture")
            if (target.region.right > bitmap.width || target.region.bottom > bitmap.height) {
                fail("FGO bounds outside screenshot ${bitmap.width}x${bitmap.height}")
            }

            Utils.bitmapToMat(bitmap, rgba)
            val content = detectContentRegion(rgba, target.region)
            SharkWindow.updateContentRegion(content)

            val crop = Rect(content.x, content.y, content.width, content.height)
            rgba.submat(crop).use { source ->
                Imgproc.resize(
                    source,
                    resized,
                    Size(1280.0, 720.0),
                    0.0,
                    0.0,
                    Imgproc.INTER_AREA
                )
            }

            Imgproc.cvtColor(
                resized,
                output,
                if (colorManager.isColor) Imgproc.COLOR_RGBA2BGR
                else Imgproc.COLOR_RGBA2GRAY
            )

            Timber.d(
                "SHARK capture display=%dx%d window=%s content=%s -> 1280x720",
                bitmap.width,
                bitmap.height,
                target.region,
                content
            )
            return pattern
        } finally {
            bitmap.recycle()
        }
    }

    override fun startRecording(): AutoCloseable? = null

    @Synchronized
    override fun close() {
        if (closed) return
        closed = true
        rgba.release()
        resized.release()
        output.release()
    }
}
