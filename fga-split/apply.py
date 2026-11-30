#!/usr/bin/env python3
"""Apply the split-screen prototype to the pinned upstream FGA checkout.
Exact replacements deliberately fail if upstream source drifts."""
from pathlib import Path
import sys
root = Path(sys.argv[1]).resolve()
app = "app/src/main/java/io/github/fate_grand_automata/"
lib = "libautomata/src/main/java/io/github/lib_automata/"
prefs = "prefs/src/main/java/io/github/fate_grand_automata/prefs/core/"
scripts = "scripts/src/main/java/io/github/fate_grand_automata/scripts/"

def replace(path, old, new):
    p = root / path
    s = p.read_text(encoding="utf-8-sig")
    if s.count(old) != 1:
        raise RuntimeError(f"{path}: expected exactly one match: {old[:150]!r}, got {s.count(old)}")
    p.write_text(s.replace(old, new), encoding="utf-8")

def add(path, content):
    p = root / path
    if p.exists():
        raise RuntimeError(f"{path} already exists")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content.strip() + "\n", encoding="utf-8")

replace(prefs+"GameAreaMode.kt", "    Custom\n", "    Custom,\n    SplitTop,\n    SplitBottom\n")
replace(app+"util/LocalizationExtensions.kt", "        GameAreaMode.Custom -> R.string.p_game_area_custom", """        GameAreaMode.Custom -> R.string.p_game_area_custom
        GameAreaMode.SplitTop -> R.string.suzune_split_top
        GameAreaMode.SplitBottom -> R.string.suzune_split_bottom""")
add("app/src/main/res/values/suzune_split.xml", """<resources>
    <string name="suzune_split_top">Split screen — upper FGO (experimental)</string>
    <string name="suzune_split_bottom">Split screen — lower FGO (experimental)</string>
</resources>""")
add("app/src/main/res/values-ja/suzune_split.xml", """<resources>
    <string name="suzune_split_top">分割画面：上側FGO（試験版）</string>
    <string name="suzune_split_bottom">分割画面：下側FGO（試験版）</string>
</resources>""")
add(app+"accessibility/SplitTarget.kt", """package io.github.fate_grand_automata.accessibility

import android.graphics.Rect
import android.util.DisplayMetrics
import android.view.WindowManager
import android.view.accessibility.AccessibilityWindowInfo
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import io.github.fate_grand_automata.scripts.enums.GameServers
import io.github.lib_automata.Location
import io.github.lib_automata.Region

/** One immutable target per script. Never infer a target from the focused app. */
object SplitTarget {
    data class Target(val id: Int, val pkg: String, val rect: Rect,
                      val width: Int, val height: Int, val layer: Int)
    @Volatile private var target: Target? = null
    @Volatile var overlayBounds: Rect? = null
    @Volatile private var lastOtherEvent = 0L
    val active get() = target != null

    fun isSplit(mode: GameAreaMode) =
        mode == GameAreaMode.SplitTop || mode == GameAreaMode.SplitBottom

    private fun metrics(): DisplayMetrics {
        val service = checkNotNull(TapperService.instance) { "FGA accessibility service not connected" }
        val wm = service.getSystemService(android.content.Context.WINDOW_SERVICE) as WindowManager
        return DisplayMetrics().also { wm.defaultDisplay.getRealMetrics(it) }
    }
    private fun windows(): List<AccessibilityWindowInfo> =
        checkNotNull(TapperService.instance) { "FGA accessibility service not connected" }.windows

    private fun candidates(): List<Target> {
        val m = metrics()
        if (m.widthPixels >= m.heightPixels) return emptyList()
        return windows().mapNotNull { w ->
            if (w.type != AccessibilityWindowInfo.TYPE_APPLICATION) return@mapNotNull null
            val pkg = w.root?.packageName?.toString() ?: return@mapNotNull null
            if (GameServers.fromPackageName(pkg) == null) return@mapNotNull null
            val r = Rect().also { w.getBoundsInScreen(it) }
            if (r.left < 0 || r.top < 0 || r.right > m.widthPixels || r.bottom > m.heightPixels ||
                r.width() < m.widthPixels * 0.8 || r.height() < 120 ||
                r.height() >= m.heightPixels * 0.92) return@mapNotNull null
            Target(w.id, pkg, r, m.widthPixels, m.heightPixels, w.layer)
        }
    }
    fun clear() { target = null; lastOtherEvent = 0L }
    fun bind(mode: GameAreaMode) {
        clear()
        if (!isSplit(mode)) return
        val matches = candidates().filter {
            val isTop = it.rect.top <= it.height - it.rect.bottom
            isTop == (mode == GameAreaMode.SplitTop)
        }
        check(matches.size == 1) { "FGO split window not uniquely detected. Select upper/lower pane and retry." }
        target = matches.single()
    }
    fun validate(): Target {
        val old = checkNotNull(target) { "Split target not bound. Restart script." }
        val current = candidates().singleOrNull { it.id == old.id && it.pkg == old.pkg }
        check(current != null && current.rect == old.rect && current.width == old.width &&
              current.height == old.height) { "FGO window moved, resized or disappeared. Stop and restart." }
        return current
    }
    fun region(): Region {
        val t = validate()
        return Region(t.rect.left, t.rect.top, t.rect.width(), t.rect.height())
    }
    fun userEvent(pkg: String?) {
        if (target != null && pkg != null && GameServers.fromPackageName(pkg) == null &&
            pkg != TapperService.instance?.packageName) lastOtherEvent = android.os.SystemClock.uptimeMillis()
    }
    fun userQuiet() = android.os.SystemClock.uptimeMillis() - lastOtherEvent >= 900L
    fun checkPoints(vararg points: Location) {
        if (!active) return
        val t = validate()
        for (p in points) {
            check(t.rect.contains(p.x, p.y)) { "Input outside bound FGO pane" }
            check(overlayBounds?.contains(p.x, p.y) != true) { "Move FGA overlay away from game controls" }
            val covered = windows().any { w ->
                if (w.id == t.id || w.layer <= t.layer) false
                else if (w.type != AccessibilityWindowInfo.TYPE_APPLICATION &&
                         w.type != AccessibilityWindowInfo.TYPE_INPUT_METHOD) false
                else Rect().also { w.getBoundsInScreen(it) }.contains(p.x, p.y)
            }
            check(!covered) { "FGO target is covered by another window" }
        }
    }
}""")
replace("app/src/main/res/xml/tapper_service.xml", 'android:accessibilityEventTypes="typeWindowStateChanged"\n    android:accessibilityFlags="flagDefault"', '''android:accessibilityEventTypes="typeWindowStateChanged|typeWindowsChanged|typeViewClicked|typeViewScrolled|typeViewTextChanged"
    android:accessibilityFlags="flagDefault|flagRetrieveInteractiveWindows"
    android:canRetrieveWindowContent="true"''')
replace(app+"accessibility/TapperService.kt", "        // We only want events from FGO\n        serviceInfo = serviceInfo.apply {\n            packageNames = GameServers.packageNames.keys.toTypedArray()\n        }", """        // Split mode needs interactive window bounds and best-effort other-app activity events.
        serviceInfo = serviceInfo.apply {
            packageNames = null
            flags = flags or android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
        }""")
replace(app+"accessibility/TapperService.kt", "        when (event?.eventType) {", """        if (event != null && event.eventType in setOf(
                AccessibilityEvent.TYPE_VIEW_CLICKED,
                AccessibilityEvent.TYPE_VIEW_SCROLLED,
                AccessibilityEvent.TYPE_VIEW_TEXT_CHANGED)) {
            SplitTarget.userEvent(event.packageName?.toString())
        }
        when (event?.eventType) {""")
replace(app+"util/CutoutManager.kt", "            GameAreaMode.Custom -> {", """            GameAreaMode.SplitTop, GameAreaMode.SplitBottom ->
                io.github.fate_grand_automata.accessibility.SplitTarget.region()
            GameAreaMode.Custom -> {""")
replace(app+"runner/ScriptRunnerServiceController.kt", "return isLandscape || prefsCore.gameAreaMode.get() == GameAreaMode.Duo", """return isLandscape || prefsCore.gameAreaMode.get() == GameAreaMode.Duo ||
            io.github.fate_grand_automata.accessibility.SplitTarget.isSplit(prefsCore.gameAreaMode.get())""")
replace(app+"runner/ScreenshotServiceHolder.kt", "    private val platformImpl: PlatformImpl\n", """    private val platformImpl: PlatformImpl,
    private val prefsCore: io.github.fate_grand_automata.prefs.core.PrefsCore
""")
replace(app+"runner/ScreenshotServiceHolder.kt", """        val landscapeMetrics = display.metrics.makeLandscape()
        val size = Size(landscapeMetrics.widthPixels, landscapeMetrics.heightPixels)
        val scale = RealScale(""", """        val split = io.github.fate_grand_automata.accessibility.SplitTarget.isSplit(prefsCore.gameAreaMode.get())
        val landscapeMetrics = if (split) display.metrics else display.metrics.makeLandscape()
        val size = Size(landscapeMetrics.widthPixels, landscapeMetrics.heightPixels)
        val scale = if (split) null else RealScale(""")
replace(app+"runner/ScreenshotServiceHolder.kt", """        screenshotService = try {
            if (prefs.wantsMediaProjectionToken) {""", """        screenshotService = try {
            if (split) {
                check(size.width < size.height) { "Start split mode while the device is upright" }
                check(prefs.wantsMediaProjectionToken) { "Split mode requires screen capture, not root screenshots" }
            }
            if (prefs.wantsMediaProjectionToken) {""")
replace(app+"runner/ScreenshotServiceHolder.kt", """                        storageProvider,
                        colorManager
""", """                        storageProvider,
                        colorManager,
                        nativeScreen = split
""")
replace(app+"ui/StartMediaProjection.kt", "        return mediaProjectionManager.createScreenCaptureIntent()", """        return if (android.os.Build.VERSION.SDK_INT >= 34)
            mediaProjectionManager.createScreenCaptureIntent(
                android.media.projection.MediaProjectionConfig.createConfigForDefaultDisplay())
        else mediaProjectionManager.createScreenCaptureIntent()""")
replace(lib+"ScreenshotService.kt", "interface ScreenshotService : AutoCloseable {", """interface ScreenshotService : AutoCloseable {
    /** True for unscaled full-display frames used in portrait split mode. */
    val nativeScreen: Boolean get() = false""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    private val colorManager: ColorManager\n", """    private val colorManager: ColorManager,
    override val nativeScreen: Boolean = false
""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    private val mediaProjectionCallback = object : MediaProjection.Callback() {", """    @Volatile private var captureSizeChanged = false
    private val mediaProjectionCallback = object : MediaProjection.Callback() {
        override fun onCapturedContentResize(width: Int, height: Int) {
            if (nativeScreen && (width != imageSize.width || height != imageSize.height))
                captureSizeChanged = true
        }""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "        screenshotIntoBuffer()", """        if (nativeScreen) {
            check(!captureSizeChanged) { "Screen capture geometry changed. Restart the service." }
            io.github.fate_grand_automata.accessibility.SplitTarget.validate()
        }
        screenshotIntoBuffer()""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """    override fun startRecording() =
        MediaProjectionRecording(context, mediaProjection, imageSize, screenDensity, storageProvider)""", """    override fun startRecording(): AutoCloseable? =
        if (nativeScreen) null
        else MediaProjectionRecording(context, mediaProjection, imageSize, screenDensity, storageProvider)""")
replace(lib+"ScreenshotManager.kt", """    private fun getScaledScreenshot(): Pattern =
        screenshotService.takeScreenshot()
            .crop(gameAreaManager.gameArea * (scale.screenToImage ?: 1.0))""", """    private fun getScaledScreenshot(): Pattern {
        val frame = screenshotService.takeScreenshot()
        val area = gameAreaManager.gameArea
        val ratio = scale.screenToImage ?: 1.0
        if (!screenshotService.nativeScreen) return frame.crop(area * ratio)
        check(Region(0, 0, frame.width, frame.height).contains(area)) {
            "Split game area is outside the captured display"
        }
        return frame.crop(area).use { it.resize(area.size * ratio) }
    }""")
replace(scripts+"modules/ScreenshotDrops.kt", "if (prefs.screenshotDropsUnmodified) {", "if (prefs.screenshotDropsUnmodified && !screenshotService.nativeScreen) {")
replace(scripts+"modules/ScreenshotDrops.kt", "val pattern = screenshotService.takeScreenshot()", """val pattern = if (screenshotService.nativeScreen)
                    locations.scriptArea.getPattern() else screenshotService.takeScreenshot()""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        }.view\n\n        // By default", """        }.view
        layout.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            updateSplitOverlayBounds()
        }

        // By default""")
replace(app+"runner/ScriptRunnerOverlay.kt", "    private fun setPlayBtnLocation", """    private fun updateSplitOverlayBounds() {
        val point = IntArray(2)
        layout.getLocationOnScreen(point)
        io.github.fate_grand_automata.accessibility.SplitTarget.overlayBounds =
            if (layout.width > 0 && layout.height > 0)
                android.graphics.Rect(point[0], point[1], point[0] + layout.width, point[1] + layout.height)
            else null
    }

    private fun setPlayBtnLocation""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        windowManager.updateViewLayout(layout, scriptCtrlBtnLayoutParams)", """        windowManager.updateViewLayout(layout, scriptCtrlBtnLayoutParams)
        layout.post { updateSplitOverlayBounds() }""")
replace(app+"runner/ScriptRunnerOverlay.kt", "            shown = false\n", """            shown = false
            io.github.fate_grand_automata.accessibility.SplitTarget.overlayBounds = null
""")
replace(app+"runner/ScriptRunnerOverlay.kt", """                        scriptManager.startScript(service, it, scriptComponentBuilder)""", """                        val target = io.github.fate_grand_automata.accessibility.SplitTarget
                        val mode = prefsCore.gameAreaMode.get()
                        try {
                            check(target.isSplit(mode) == it.nativeScreen) {
                                "Restart FGA service after changing game area mode"
                            }
                            target.bind(mode)
                        } catch (e: Exception) {
                            android.widget.Toast.makeText(service, e.message, android.widget.Toast.LENGTH_LONG).show()
                            return
                        }
                        scriptManager.startScript(service, it, scriptComponentBuilder)""")
replace(app+"accessibility/AccessibilityGestures.kt", "import kotlinx.coroutines.runBlocking", """import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withTimeout""")
replace(app+"accessibility/AccessibilityGestures.kt", """        Timber.d("swipe $start, $end")

        if (Build.VERSION.SDK_INT""", """        Timber.d("swipe $start, $end")
        if (SplitTarget.active) {
            SplitTarget.checkPoints(start, end)
            val path = Path().moveTo(start).lineTo(end)
            val stroke = GestureDescription.StrokeDescription(
                path, 0, gesturePrefs.swipeDuration.inWholeMilliseconds.coerceAtLeast(1))
            check(performGesture(stroke)) { "Split swipe cancelled. Restart safely." }
            wait(gesturePrefs.swipeWaitTime)
            return@runBlocking
        }

        if (Build.VERSION.SDK_INT""")
replace(app+"accessibility/AccessibilityGestures.kt", """        repeat(times) {
            performGesture(stroke)
        }""", """        repeat(times) {
            if (SplitTarget.active) {
                SplitTarget.checkPoints(location)
                check(performGesture(stroke)) { "Split tap cancelled. Restart safely." }
            } else performGesture(stroke)
        }""")
replace(app+"accessibility/AccessibilityGestures.kt", """    private suspend fun performGesture(StrokeDesc: GestureDescription.StrokeDescription): Boolean = suspendCancellableCoroutine {""", """    private suspend fun performGesture(StrokeDesc: GestureDescription.StrokeDescription): Boolean = withTimeout(15000) { suspendCancellableCoroutine {""")
replace(app+"accessibility/AccessibilityGestures.kt", """                it.resume(true)""", """                if (it.isActive) it.resume(true)""")
replace(app+"accessibility/AccessibilityGestures.kt", """                it.resume(false)""", """                if (it.isActive) it.resume(false)""")
replace(app+"accessibility/AccessibilityGestures.kt", """        TapperService.instance?.dispatchGesture(gestureDesc, callback, null)
    }""", """        val accepted = TapperService.instance?.dispatchGesture(gestureDesc, callback, null) == true
        if (!accepted && it.isActive) it.resume(false)
    } }""")
# Separate identity so official FGA and the Java lab are not overwritten.
replace("app/build.gradle.kts", 'applicationId = "io.github.fate_grand_automata"', 'applicationId = "com.suzune.fga.split.probe"')
# Probe build keeps upstream fgadebug.keystore signing so it can install alongside the private Suzune build.
print("Pinned FGA split-screen prototype patch applied successfully.")


# v0.2: auto portrait target, adaptive capture and independent XY mapping.
replace(app+"accessibility/SplitTarget.kt", "    private fun metrics(): DisplayMetrics {", """    fun nativeMode(mode: GameAreaMode) = isSplit(mode) || mode == GameAreaMode.Default

    private fun metrics(): DisplayMetrics {""")
replace(app+"accessibility/SplitTarget.kt", """        if (!isSplit(mode)) return
        val matches = candidates().filter {
            val isTop = it.rect.top <= it.height - it.rect.bottom
            isTop == (mode == GameAreaMode.SplitTop)
        }""", """        val m = metrics()
        if (mode == GameAreaMode.Default && m.widthPixels >= m.heightPixels) return
        if (!nativeMode(mode)) return
        val matches = candidates().filter {
            val isTop = it.rect.top <= it.height - it.rect.bottom
            mode == GameAreaMode.Default || isTop == (mode == GameAreaMode.SplitTop)
        }""")
replace(app+"accessibility/SplitTarget.kt", """        return Region(t.rect.left, t.rect.top, t.rect.width(), t.rect.height())
    }
    fun userEvent""", """        return Region(0, 0, t.height, t.width)
    }
    fun toPhysical(p: Location): Location {
        if (!active) return p
        val t = validate()
        check(p.x in 0 until t.height && p.y in 0 until t.width) {
            "Logical input outside game area"
        }
        return Location(
            t.rect.left + (p.x.toLong() * t.rect.width() / t.height).toInt(),
            t.rect.top + (p.y.toLong() * t.rect.height() / t.width).toInt()
        )
    }
    fun userEvent""")
replace(app+"util/CutoutManager.kt", "            GameAreaMode.Default -> Region(0, 0, w, h)", """            GameAreaMode.Default ->
                if (io.github.fate_grand_automata.accessibility.SplitTarget.active)
                    io.github.fate_grand_automata.accessibility.SplitTarget.region()
                else Region(0, 0, w, h)""")
replace(app+"runner/ScriptRunnerServiceController.kt", """io.github.fate_grand_automata.accessibility.SplitTarget.isSplit(prefsCore.gameAreaMode.get())""", """io.github.fate_grand_automata.accessibility.SplitTarget.nativeMode(prefsCore.gameAreaMode.get())""")
replace(app+"runner/ScreenshotServiceHolder.kt", """        val split = io.github.fate_grand_automata.accessibility.SplitTarget.isSplit(prefsCore.gameAreaMode.get())
        val landscapeMetrics = if (split) display.metrics else display.metrics.makeLandscape()""", """        val mode = prefsCore.gameAreaMode.get()
        val split = io.github.fate_grand_automata.accessibility.SplitTarget.isSplit(mode)
        val native = io.github.fate_grand_automata.accessibility.SplitTarget.nativeMode(mode) &&
            prefs.wantsMediaProjectionToken
        val landscapeMetrics = if (native) display.metrics else display.metrics.makeLandscape()""")
replace(app+"runner/ScreenshotServiceHolder.kt", "val scale = if (split) null else RealScale(", "val scale = if (native) null else RealScale(")
replace(app+"runner/ScreenshotServiceHolder.kt", '                check(size.width < size.height) { "Start split mode while the device is upright" }\n', "")
replace(app+"runner/ScreenshotServiceHolder.kt", "nativeScreen = split", "nativeScreen = native")
replace(app+"runner/ScriptRunnerOverlay.kt", """                            check(target.isSplit(mode) == it.nativeScreen) {
                                "Restart FGA service after changing game area mode"
                            }
                            target.bind(mode)""", """                            val portrait = display.metrics.let { m -> m.widthPixels < m.heightPixels }
                            check(!target.isSplit(mode) || it.nativeScreen) {
                                "Restart FGA service with screen capture after changing game area mode"
                            }
                            check(!portrait || it.nativeScreen) {
                                "Portrait split needs full-display screen capture. Turn root screenshots off."
                            }
                            check(target.nativeMode(mode) || !it.nativeScreen) {
                                "Restart FGA service after changing game area mode"
                            }
                            target.bind(mode)""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        scriptCtrlBtnLayoutParams.y = maxOf(m.widthPixels, m.heightPixels)", "        scriptCtrlBtnLayoutParams.y = (m.heightPixels / 2).coerceAtLeast(0)")
replace(app+"runner/ScriptRunnerOverlay.kt", """        if (!shown && Settings.canDrawOverlays(service)) {""", """        if (shown) {
            setPlayBtnLocation(scriptCtrlBtnLayoutParams.x, scriptCtrlBtnLayoutParams.y)
            runCatching { windowManager.updateViewLayout(layout, scriptCtrlBtnLayoutParams) }
            layout.post { updateSplitOverlayBounds() }
            return
        }
        if (Settings.canDrawOverlays(service)) {""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        return Location(x, y)", "        return Location(x.coerceAtLeast(0), y.coerceAtLeast(0))")
replace(app+"runner/ScriptRunnerOverlay.kt", """                        scriptManager.startScript(service, it, scriptComponentBuilder)
                    }""", """                        scriptManager.startScript(service, it, scriptComponentBuilder)
                    } ?: android.widget.Toast.makeText(service,
                        "Screen capture unavailable. Restart FGA service.",
                        android.widget.Toast.LENGTH_LONG).show()""")
replace(app+"accessibility/AccessibilityGestures.kt", """            SplitTarget.checkPoints(start, end)
            val path = Path().moveTo(start).lineTo(end)""", """            val physicalStart = SplitTarget.toPhysical(start)
            val physicalEnd = SplitTarget.toPhysical(end)
            SplitTarget.checkPoints(physicalStart, physicalEnd)
            val path = Path().moveTo(physicalStart).lineTo(physicalEnd)""")
replace(app+"accessibility/AccessibilityGestures.kt", """                SplitTarget.checkPoints(location)
                check(performGesture(stroke))""", """                val physical = SplitTarget.toPhysical(location)
                SplitTarget.checkPoints(physical)
                val physicalStroke = GestureDescription.StrokeDescription(
                    Path().moveTo(physical), gesturePrefs.clickDelay.inWholeMilliseconds,
                    gesturePrefs.clickDuration.inWholeMilliseconds)
                check(performGesture(physicalStroke))""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    private val imageSize: Size,", "    private var imageSize: Size,")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    private val imageReader = ImageReader.newInstance", "    private var imageReader = ImageReader.newInstance")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """    @Volatile private var captureSizeChanged = false
    private val mediaProjectionCallback = object : MediaProjection.Callback() {
        override fun onCapturedContentResize(width: Int, height: Int) {
            if (nativeScreen && (width != imageSize.width || height != imageSize.height))
                captureSizeChanged = true
        }""", """    private val splitPattern = DroidCvPattern()
    private val mediaProjectionCallback = object : MediaProjection.Callback() {""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """        if (nativeScreen) {
            check(!captureSizeChanged) { "Screen capture geometry changed. Restart the service." }
            io.github.fate_grand_automata.accessibility.SplitTarget.validate()
        }
        screenshotIntoBuffer()

        if (colorManager.isColor) {""", """        val splitTarget = io.github.fate_grand_automata.accessibility.SplitTarget
        if (nativeScreen) {
            if (splitTarget.active) splitTarget.validate()
            resizeNativeScreen()
        }
        screenshotIntoBuffer()

        val frame = if (colorManager.isColor) {""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """            grayscalePattern
        }
    }

    private fun screenshotIntoBuffer()""", """            grayscalePattern
        }
        if (nativeScreen && splitTarget.active) {
            val target = splitTarget.validate()
            val r = target.rect
            val pane = io.github.lib_automata.Region(r.left, r.top, r.width(), r.height())
            check(io.github.lib_automata.Region(0, 0, frame.width, frame.height).contains(pane)) {
                "FGO pane is outside captured image"
            }
            frame.crop(pane).use { it.resize(splitPattern, Size(target.height, target.width)) }
            splitPattern
        } else frame
    }

    // Keep one MediaProjection session. Reconfigure its surface when rotating;
    // never reuse the consent token or create a second virtual display.
    private fun resizeNativeScreen() {
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as android.view.WindowManager
        val m = android.util.DisplayMetrics().also { wm.defaultDisplay.getRealMetrics(it) }
        val size = Size(m.widthPixels, m.heightPixels)
        if (size == imageSize) return
        val vd = checkNotNull(virtualDisplay) { "Screen capture unavailable" }
        val replacement = ImageReader.newInstance(size.width, size.height, PixelFormat.RGBA_8888, 2)
        try {
            vd.resize(size.width, size.height, m.densityDpi)
            vd.setSurface(replacement.surface)
        } catch (e: Exception) {
            replacement.close()
            throw e
        }
        val old = imageReader
        imageReader = replacement
        imageSize = size
        hasFrame = false
        old.close()
    }

    private fun screenshotIntoBuffer()""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """        val image = imageReader.acquireLatestImage()
            ?: awaitFirstImage()""", """        val image = imageReader.acquireLatestImage()
            ?: if (nativeScreen) awaitNativeFrame() else awaitFirstImage()""")
# Parentheses around conditional Elvis are necessary so the existing final ?: return applies to both branches.
replace(app+"imaging/MediaProjectionScreenshotService.kt", "?: if (nativeScreen) awaitNativeFrame() else awaitFirstImage()", "?: (if (nativeScreen) awaitNativeFrame() else awaitFirstImage())")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    private fun awaitFirstImage(): Image? {", """    private fun awaitNativeFrame(): Image? {
        if (hasFrame) return null
        val end = android.os.SystemClock.uptimeMillis() + 3000L
        while (!closed.get() && android.os.SystemClock.uptimeMillis() < end) {
            imageReader.acquireLatestImage()?.let { return it }
            Thread.sleep(25)
        }
        throw KnownException(KnownException.Reason.NoScreenshotReceived)
    }

    private fun awaitFirstImage(): Image? {""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "            grayscalePattern.close()", "            splitPattern.close()\n            grayscalePattern.close()")
# Stop an ongoing script on orientation change; geometry is fixed within each run.
replace(app+"runner/ScriptRunnerServiceController.kt", """    fun onScreenConfigChanged() {
        if (shouldDisplayPlayButton()) {""", """    private var previousOrientation: Boolean? = null
    fun onScreenConfigChanged() {
        val landscape = displayHelper.metrics.let { it.widthPixels >= it.heightPixels }
        val previous = previousOrientation
        previousOrientation = landscape
        if (previous != null && previous != landscape) scriptManager.stopScript()
        if (shouldDisplayPlayButton()) {""")
replace(app+"runner/ScriptRunnerServiceController.kt", """        Timber.i("Script runner service created")""", """        Timber.i("Script runner service created")
        previousOrientation = displayHelper.metrics.let { it.widthPixels >= it.heightPixels }""")
# Avoid reusing stale split binding after a run exits.
replace(app+"runner/ScriptManager.kt", """        scriptState = ScriptState.Stopped
        delay(250.milliseconds)""", """        scriptState = ScriptState.Stopped
        io.github.fate_grand_automata.accessibility.SplitTarget.clear()
        delay(250.milliseconds)""")
print("v0.2 automatic split target and adaptive screenshot patch applied.")


# v0.3: native accessibility control panel in portrait, upstream script runner retained.
replace("app/src/ci/res/values/strings.xml", '<string name="app_name">FGA (CI)</string>', '<string name="app_name">Suzune FGA Split</string>')
replace(app+"runner/ScriptRunnerOverlay.kt", "    private var shown = false", """    private var shown = false
    private var portraitPanel: android.widget.LinearLayout? = null
    private var portraitManager: WindowManager? = null
    private var portraitOwner: io.github.fate_grand_automata.accessibility.TapperService? = null
    private var portraitPlay: android.widget.Button? = null
    private var portraitStop: android.widget.Button? = null

    private fun refreshPortraitBounds() {
        val panel = portraitPanel ?: return
        val p = IntArray(2)
        panel.getLocationOnScreen(p)
        if (panel.width > 0 && panel.height > 0)
            io.github.fate_grand_automata.accessibility.SplitTarget.overlayBounds =
                android.graphics.Rect(p[0], p[1], p[0] + panel.width, p[1] + panel.height)
    }

    private fun hidePortraitControls() {
        val panel = portraitPanel ?: return
        runCatching { portraitManager?.removeViewImmediate(panel) }
        portraitPanel = null
        portraitManager = null
        portraitOwner = null
        portraitPlay = null
        portraitStop = null
        io.github.fate_grand_automata.accessibility.SplitTarget.overlayBounds = null
    }

    private fun refreshPortraitButtons() {
        val state = uiStateHolder.uiState
        portraitPlay?.apply {
            text = if (state == io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Running) "Ⅱ" else "▶"
            isEnabled = uiStateHolder.isPlayButtonEnabled
        }
        portraitStop?.isEnabled = scriptManager.scriptState is ScriptState.Started
    }

    private fun showPortraitControls(): Boolean {
        val owner = io.github.fate_grand_automata.accessibility.TapperService.instance ?: run {
            hidePortraitControls()
            return false
        }
        if (portraitOwner !== owner) hidePortraitControls()
        if (portraitPanel?.isAttachedToWindow == true) {
            refreshPortraitButtons()
            refreshPortraitBounds()
            return true
        }
        hidePortraitControls()
        val manager = owner.getSystemService(android.content.Context.WINDOW_SERVICE) as WindowManager
        val metrics = display.metrics
        fun dp(v: Int) = (v * metrics.density + 0.5f).toInt()
        val panel = android.widget.LinearLayout(owner).apply {
            orientation = android.widget.LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), 0, dp(2), 0)
            background = android.graphics.drawable.GradientDrawable().apply {
                setColor(0xEB20364C.toInt())
                cornerRadius = dp(12).toFloat()
            }
        }
        val params = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.LEFT
            x = dp(8)
            y = (metrics.heightPixels / 2 + dp(24)).coerceAtMost(metrics.heightPixels - dp(70))
        }
        fun makeButton(label: String) = android.widget.Button(owner).apply {
            text = label
            textSize = 14f
            setTextColor(android.graphics.Color.WHITE)
            setBackgroundColor(android.graphics.Color.TRANSPARENT)
            setPadding(0, 0, 0, 0)
            minWidth = 0
            minimumWidth = 0
            minHeight = 0
            minimumHeight = 0
        }
        val drag = makeButton("↕")
        val play = makeButton("▶")
        val stop = makeButton("■")
        panel.addView(drag, android.widget.LinearLayout.LayoutParams(dp(32), dp(44)))
        panel.addView(play, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))
        panel.addView(stop, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))
        play.contentDescription = "Suzune FGA start or pause"
        stop.contentDescription = "Suzune FGA stop"
        play.setOnClickListener {
            val action = when (uiStateHolder.uiState) {
                io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Idle -> ScriptRunnerUIAction.Start
                io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Running -> ScriptRunnerUIAction.Pause
                is io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Paused -> ScriptRunnerUIAction.Resume
            }
            act(action)
            refreshPortraitButtons()
        }
        stop.setOnClickListener { act(ScriptRunnerUIAction.Stop); refreshPortraitButtons() }
        drag.setOnTouchListener(object : android.view.View.OnTouchListener {
            private var sx = 0f
            private var sy = 0f
            private var px = 0
            private var py = 0
            override fun onTouch(v: android.view.View, event: android.view.MotionEvent): Boolean {
                when (event.actionMasked) {
                    android.view.MotionEvent.ACTION_DOWN -> {
                        sx = event.rawX; sy = event.rawY; px = params.x; py = params.y
                    }
                    android.view.MotionEvent.ACTION_MOVE -> {
                        val m = display.metrics
                        params.x = (px + (event.rawX-sx).roundToInt()).coerceIn(0, (m.widthPixels-panel.width).coerceAtLeast(0))
                        params.y = (py + (event.rawY-sy).roundToInt()).coerceIn(0, (m.heightPixels-panel.height).coerceAtLeast(0))
                        runCatching { manager.updateViewLayout(panel, params) }
                        panel.post { refreshPortraitBounds() }
                    }
                }
                return true
            }
        })
        return try {
            manager.addView(panel, params)
            portraitManager = manager
            portraitOwner = owner
            portraitPanel = panel
            portraitPlay = play
            portraitStop = stop
            panel.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> refreshPortraitBounds() }
            panel.post { refreshPortraitBounds() }
            refreshPortraitButtons()
            Timber.i("Suzune portrait accessibility control attached")
            true
        } catch (e: Exception) {
            Timber.e(e, "Suzune portrait control unavailable; using upstream overlay")
            false
        }
    }""")
replace(app+"runner/ScriptRunnerOverlay.kt", """    fun show() {
        if (shown) {""", """    fun show() {
        val portrait = display.metrics.let { it.widthPixels < it.heightPixels }
        if (portrait && io.github.fate_grand_automata.accessibility.SplitTarget.nativeMode(prefsCore.gameAreaMode.get())) {
            if (showPortraitControls()) {
                hideStandardOverlay()
                refreshPortraitBounds()
                return
            }
        } else hidePortraitControls()
        if (shown) {""")
replace(app+"runner/ScriptRunnerOverlay.kt", """    fun hide() {
        if (shown) {""", """    fun hide() {
        hidePortraitControls()
        hideStandardOverlay()
    }

    private fun hideStandardOverlay() {
        if (shown) {""")
# Poll cheaply on the main thread to recover when HyperOS does not dispatch a configuration change.
replace(app+"runner/ScriptRunnerServiceController.kt", """        screenOffReceiver.register(service) {""", """        scope.launch(kotlinx.coroutines.Dispatchers.Main) {
            while (true) {
                delay(1.seconds)
                if (screenshotServiceHolder.screenshotService != null) {
                    val portrait = displayHelper.metrics.let { it.widthPixels < it.heightPixels }
                    if (portrait && shouldDisplayPlayButton()) overlay.show()
                    val landscape = !portrait
                    if (previousOrientation != landscape) onScreenConfigChanged()
                }
            }
        }

        screenOffReceiver.register(service) {""")
print("v0.3 independent portrait accessibility control applied.")


# v0.5: transient hidden/moved pane is a waiting condition, not an error.
# The run remains bound to the original window ID and exact original geometry.
replace(app+"accessibility/SplitTarget.kt", "    fun clear() { target = null; lastOtherEvent = 0L }", """    class TemporarilyUnavailable : IllegalStateException("FGO is temporarily outside its original screen area")
    @Volatile var exitManager: io.github.lib_automata.ExitManager? = null
    @Volatile var waitingForPane = false
        private set

    fun clear() {
        target = null
        exitManager = null
        waitingForPane = false
        lastOtherEvent = 0L
    }""")
replace(app+"accessibility/SplitTarget.kt", """        check(current != null && current.rect == old.rect && current.width == old.width &&
              current.height == old.height) { "FGO window moved, resized or disappeared. Stop and restart." }
        return current""", """        if (current == null || current.rect != old.rect || current.width != old.width ||
            current.height != old.height) throw TemporarilyUnavailable()
        return current""")
replace(app+"accessibility/SplitTarget.kt", """    fun region(): Region {
        val t = validate()
        return Region(0, 0, t.height, t.width)
    }""", """    // Logical dimensions remain immutable for the lifetime of this script.
    fun region(): Region {
        val t = checkNotNull(target) { "Split target not bound" }
        return Region(0, 0, t.height, t.width)
    }

    fun awaitVisible(isCaptureClosed: () -> Boolean = { false }): Boolean {
        val initial = target ?: return false
        var interrupted = false
        try {
            while (true) {
                if (target !== initial || isCaptureClosed())
                    throw io.github.lib_automata.ScriptAbortException()
                val manager = exitManager
                manager?.checkExitRequested()
                try {
                    validate()
                    if (interrupted) {
                        // Confirm recovery on a second observation, only after an interruption.
                        Thread.sleep(150)
                        manager?.checkExitRequested()
                        if (target !== initial || isCaptureClosed())
                            throw io.github.lib_automata.ScriptAbortException()
                        validate()
                    }
                    return interrupted
                } catch (e: TemporarilyUnavailable) {
                    if (manager == null || android.os.Looper.myLooper() == android.os.Looper.getMainLooper())
                        throw e
                    interrupted = true
                    waitingForPane = true
                    Thread.sleep(150)
                }
            }
        } finally {
            waitingForPane = false
        }
    }""")
replace(app+"di/script/ScriptEntryPoint.kt", "    fun ocrService(): OcrService", """    fun ocrService(): OcrService
    fun exitManager(): io.github.lib_automata.ExitManager""")
replace(app+"runner/ScriptManager.kt", """        val hiltEntryPoint = EntryPoints.get(scriptComponent, ScriptEntryPoint::class.java)

        // A fresh ScriptComponent""", """        val hiltEntryPoint = EntryPoints.get(scriptComponent, ScriptEntryPoint::class.java)
        if (io.github.fate_grand_automata.accessibility.SplitTarget.active)
            io.github.fate_grand_automata.accessibility.SplitTarget.exitManager = hiltEntryPoint.exitManager()

        // A fresh ScriptComponent""")
replace(app+"runner/ScriptManager.kt", """                Timber.e(e, "Screen detection failed")""", """                io.github.fate_grand_automata.accessibility.SplitTarget.clear()
                Timber.e(e, "Screen detection failed")""")
replace(app+"runner/ScriptManager.kt", """                // onScriptExit never runs on this path
                releaseOcrService()""", """                // onScriptExit never runs on this path
                io.github.fate_grand_automata.accessibility.SplitTarget.clear()
                releaseOcrService()""")
replace(app+"runner/ScriptRunnerServiceController.kt", """        scriptManager.stopScript()
        // onScriptExit""", """        scriptManager.stopScript()
        io.github.fate_grand_automata.accessibility.SplitTarget.clear()
        // onScriptExit""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """    override fun takeScreenshot(): Pattern = synchronized(lock) {""", """    override fun takeScreenshot(): Pattern {
        val split = io.github.fate_grand_automata.accessibility.SplitTarget
        if (!nativeScreen || !split.active) return captureOnce()
        while (true) {
            val recovered = split.awaitVisible { closed.get() }
            try {
                return captureOnce(recovered)
            } catch (e: io.github.fate_grand_automata.accessibility.SplitTarget.TemporarilyUnavailable) {
                // Retry outside the capture lock so projection close cannot deadlock.
                if (closed.get()) throw KnownException(KnownException.Reason.ScreenCaptureStopped)
            }
        }
    }

    private fun captureOnce(recovered: Boolean = false): Pattern = synchronized(lock) {""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """        screenshotIntoBuffer()

        val frame = if""", """        if (recovered) {
            // Never use the last partially visible frame after returning to the original pane.
            imageReader.acquireLatestImage()?.close()
            hasFrame = false
        }
        screenshotIntoBuffer()

        val frame = if""")
# Gate only when the original pane is missing or moved; valid geometry has no artificial delay.
replace(app+"accessibility/AccessibilityGestures.kt", """            val physicalStart = SplitTarget.toPhysical(start)
            val physicalEnd = SplitTarget.toPhysical(end)
            SplitTarget.checkPoints(physicalStart, physicalEnd)""", """            val (physicalStart, physicalEnd) = awaitPhysical(start, end).let { it[0] to it[1] }""")
replace(app+"accessibility/AccessibilityGestures.kt", """                val physical = SplitTarget.toPhysical(location)
                SplitTarget.checkPoints(physical)""", """                val physical = awaitPhysical(location).single()""")
replace(app+"accessibility/AccessibilityGestures.kt", """    private suspend fun performGesture(StrokeDesc: GestureDescription.StrokeDescription): Boolean = withTimeout(15000) { suspendCancellableCoroutine {""", """    private fun awaitPhysical(vararg points: Location): List<Location> {
        while (true) {
            SplitTarget.awaitVisible()
            try {
                val physical = points.map { SplitTarget.toPhysical(it) }
                SplitTarget.checkPoints(*physical.toTypedArray())
                return physical
            } catch (e: SplitTarget.TemporarilyUnavailable) {
                // Geometry changed between validation and mapping; wait again, never tap elsewhere.
            }
        }
    }

    private suspend fun performGesture(StrokeDesc: GestureDescription.StrokeDescription): Boolean = withTimeout(15000) { suspendCancellableCoroutine {""")
replace(app+"runner/ScriptRunnerOverlay.kt", """            text = if (state == io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Running) "Ⅱ" else "▶"
            isEnabled = uiStateHolder.isPlayButtonEnabled""", """            text = if (io.github.fate_grand_automata.accessibility.SplitTarget.waitingForPane) "待"
                else if (state == io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Running) "Ⅱ" else "▶"
            isEnabled = uiStateHolder.isPlayButtonEnabled""")
print("v0.5 transient pane visibility recovery applied.")


# v0.6: JP story quest confirmation. Screenshot crops contain only game UI text.
import base64, struct, zlib

def story_template(name, width, height, packed_b64):
    packed = zlib.decompress(base64.b64decode(packed_b64, validate=True))
    pixels = bytes(v*17 for b in packed for v in (b >> 4, b & 15))
    assert len(pixels) == width*height
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind+data) & 0xffffffff)
    scan = b"".join(b"\x00"+pixels[y*width:(y+1)*width] for y in range(height))
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width,height,8,0,0,0,0)) + chunk(b"IDAT",zlib.compress(scan)) + chunk(b"IEND",b"")
    path = root / "app/src/main/assets/Jp" / name
    assert not path.exists()
    path.write_bytes(data)

story_template("suzune_story_prompt.png", 150, 33, "eNptlst62kgQhR8qeYMYJvtBIl4HtXC2Y9TC3o5BiGxtrp5dbBBylrG5rs1N3o4BSesJurwAqOe0AMeTiT4bPoH676pTp6rRNFxFqhXVhr1q452quFdNx572586qchesprN58EApLYfrgoynG2F0L9P40ur9rkL3lxajsFy9Y+sK52gaLeaHzGvXzGBd/BpNavUhuye0WA4XOVkrag2X3SR3q0vDYJKTX6O0WlUrDdk/Am5rtR1qLAmfnGXx6/bqKN1k9yJFNAtF5uGH28skwo9R0XPmP6j63J7NHOYZg9nM7uEpjiLkLARqUxGyHKVqzWCsZIFqhhO876KyorH0CoX9nCAIWRTE1xifqsNwWTfMEAlue0ZnHn1LlwwzWFbrbegYXWaNFpdI/hlVhHhGx2J+r103jH4FX6l3YWTbDkNUeA/C6EYs207or+bTijrc/nE8nCi/iorTFHXEnhWF4BNJVItAeUbN5AlG0za2+Sbqc4f5M3dZOJkvP74felXl/yj+J4knVnSTILgEUeYoyJ46cXmClVS6GUKr+l00rj89S2f2g5RuBpPCL6NCRo1weZFU9x9y1KMkfXLWsexYCDNoZnSbB+rcvyByE8X9FQqvusXGtGRU49s4wUWtFsse+yq6F4l6t706c79rpl/RjWHotX6NorrLxvX5tBWTNI7yIXsQyz5zQpiB5EfbQtn1+vNgNkfF/UnxNQoy72QvmSE0xVLud15woKadwbSrNKf9/sDhqDNnUzh3vWHsmtWcbQoyAerhgJJ5Npqmz1m06nWcbUurD+wlvBMuNd6MRK2q2AhakbK7uUAbmnhyahSbbHMhI6rtHoWCIUosKbtsy+vi9zrzgK0LXHZy0IDKDaAUoHLl8Fm3pxVJEM4Dnpl+QClA9apcPTOMHqWEWA6DMFi1C0IWKLkxQ3L9/myicRQfDLnP4SMpAiSQ8kQSf0J5LTig7LDNn2/TGldsWkm9SWSH7FEdhIzZ+F9qTT4ZPgN1HT0epY5EjBr96k2aclTrRattReXKRONMsmSCeIUtRcKjytYaqPhdMK2IMarJvkvX0b3Aq16qloqCTIlu+S3ygrqQi5gvm8tEdoCm25zC8qgFT1CB25Vrv5U5oMbka3ST7mB8zGb9LlQmuuPtUZTIm4+/FUsDZ5FJN5ylGW5O03wSxbLnTpyFdO3thwy9jh7kkXf5wQp8By2OOYkEf6AUeZ1JYzIYlRS6tHDichSl+6jOdiiSN/m8uose1Kd17tj1e0at43g7lN9S9lFlx0BRlRKxubpNHfOointU3hgEXnuE0WPEqMZ82nEf0eNegZC8BYdy1PYQFdWrcQGImLfGuQTq/QNVRhaR7UT+qmdiMsiqDsvdp06s9ceEkB1tCmRXwT0qb8YjConqzn1CxsjNvKD06SD0+2606tZ4VHE6GD15a32aFPKjNV+pP3EUNxX6as9UG/6XhKrDnfIBpVbOggnauavIcQUpObGY19KddQ69ba13Ue17kKjNYN8base+geDSu6Qcyw6LEunYeRCuvat3yR2K5i34teOsT0X0cZwgbLTYHV5I9QXl4JhUJIHsbjmKnAe3Iiq4m6K8FV0/xPzgqLzlcRSiB1ImtHQXLA6ohrus7eYNZswOxWddegQzqDFKORmu2qN15zUKvo0m/PQbuNurA0p3t9OeYRgd2HWPQsFzH4ASVC47hLW75K+/s4Cgj5/iBNHjzJ8YA7TqOnMYJDj5IgxOGIA9kxglN/2H1AeUSMEBy6fo0LtIlL+8t3wMjHkYyw6JGPOxhm1vjg4oCtdgCvDrUYhR+eHiNJEd4bcDDi9YtGmPU6J2+t4K4qMcKH5gmiFfFWDXxAtKrfMwcfm3Yowqz26PRNXsxnvc4Bxc5FCUzLHld/FrBp6X4CaK/mUssh8yRyKlr2AdTLpeG97Ljtg4X0klZKrlsp25vbpINpdXR6JChLy1zAncojsULdUH015VOhLkHySFf4EXboisad/KmbfYSEqJaqlWzSTL9+8S3Nf5Tuv3hCA3upLIUfx4oATjkNB/Abpq8NM=")
story_template("suzune_story_start.png", 60, 31, "eNotkztbGkEUhmeWPzC73Nq9ILSsC6xllovaKsIjll4waskjRC0JkUBSRaOo6dSVi2WUi5A2yqK1uusfCEv+AWYGc4pp3ud855tvzvCCxHMTzSgvSTwvTD8Mh1esozPAdcUx85Rvbhw46l7gmguLwPMwfL1ChJqDM0AlAoVWjnWWFZioVLLA82vwesW67w3DGJwCS1G+NFXRWfdSG4ZxCjyd4etP5Hn4OzSNPWA/Htsqb7LOCy+cL5VSmOpaFrhrrWrP/AbkCkPmYmUghEMclO9v0wqwrq5EfvSz1FqDicTGkZO4ioVFKPeuQwjQPGf9+rxoKd6NlB1YebpUWkKedn2Zg0IIWL4+zro7f7Cray+hGwN9D3k6z+VFelplLV9+R6fv+2OFZm7Um6hWUkju9LspJnHrtW5/D7+vlqnIShA5LhToisXw3I55t8gkGqIrHhUiyRgkScqNIC9I4wjKbbMxQ63VWVeIo2met61mMplC9wCf6SChdcWyrbL+IAKA8Qdqd9UWKXzukbmq11ZQ2clljpHihUBVzeR38/ndzIfjM+Tu9M+99qNzbiodWy20buRqzhfyhcOSb7I4ovuso5Kj8ZvcvAwGcnV/HFEhFgrx/xQ5Kym40DN6mqbJtcYma99VcFbVEcWRNJeoje5FHpdc01XRUZ6FG7q2jwKdfhZMNBRqp7EsSJJEqOIoz8AF7Y2mIAmyWJ+FPM8HjpufRKI8X2m99cJAjrWd4Guvfs5P5tMhzjrHQn9s+wxTUw37grT9sq7Yjw19Mh3lEMUjwPDrI6pdLCE4ViO0p019/hSibSsi8CeLhBqG9p0Ftq3DUa9ce85xMvaMXeEk23rPuBYB9CcxfTHw6+/RE03s2dBJznhXz2kaQJ/XVsS0bWaZxN0MxBu7j9yXutFNUXMs8Iu415TbT4u2nacZksbZiKrK2KEixGddhZuu3L4W3bVbomyQJPXuRyy1HM8oVCSZDBylhLX7x3dgqnS4BHDOatB/opcrBwrEHy+QCcq1l0cF+qMS3vb2U8q13jN0HC/0RWL/AN9AgIE=")
replace(scripts+"Images.kt", '    Cancel("cancel.png")', '''    StoryQuestPrompt("suzune_story_prompt.png"),
    StoryQuestStart("suzune_story_start.png"),
    Cancel("cancel.png")''')
replace(scripts+"locations/Locations.kt", "    val menuStorySkipYesClick = Location(320, 1100).xFromCenter()", """    val storyQuestPromptRegion = Region(-400, 640, 800, 440).xFromCenter()
    val storyQuestStartRegion = Region(210, 1030, 510, 160).xFromCenter()

    val menuStorySkipYesClick = Location(320, 1100).xFromCenter()""")
replace(scripts+"entrypoints/AutoBattle.kt", "            { isInMenu() } to { menu() },", """            { findStoryQuestStart() != null } to { confirmStoryQuest() },
            { isInMenu() } to { menu() },""")
replace(scripts+"entrypoints/AutoBattle.kt", "    private fun isInMenu() = images[Images.Menu] in locations.menuScreenRegion", """    private fun findStoryQuestStart(): Match? {
        if (prefs.gameServer !is GameServer.Jp) return null
        // Require both the quest-specific question and the right-hand start label.
        if (!locations.storyQuestPromptRegion.exists(images[Images.StoryQuestPrompt], similarity = 0.85))
            return null
        return locations.storyQuestStartRegion.find(images[Images.StoryQuestStart], similarity = 0.88)
    }

    private fun confirmStoryQuest() {
        // Recheck together in a fresh frame; do not tap a stale dialog position.
        val start = useSameSnapIn { findStoryQuestStart() } ?: return
        start.region.click()
        storySkipPossible = true
        isInBattle = false
    }

    private fun isInMenu() = images[Images.Menu] in locations.menuScreenRegion""")
print("v0.6 JP story confirmation applied.")


# v0.7: opt-in story addons. Legacy v12R NEXT color masks are embedded in the
# companion Kotlin source, sampled from the original supplied assets.
for prop,default in [
    ("suzuneStoryConfirm", "true"),
    ("suzuneQuestSelectionWait", "true"),
    ("suzuneFocusRetry", "true"),
    ("suzunePartyConditions", "true"),
    ("suzuneAutoPartyNo", "true"),
    ("suzuneStoryChoice", "true"),
    ("suzuneStoryNext", "false"),
    ("suzuneStoryTutorial", "false"),
    ("suzuneStorySkipRecovery", "false"),
    ("suzuneChapterPopup", "false"),
    ("suzuneSupportTab", "false"),
    ("suzuneFastResults", "false"),
    ("suzuneNextCommon", "true"),
    ("suzuneNextOrleans", "true"),
    ("suzuneNextSeptem", "true"),
]:
    key = "suzune_" + prop[6:].lower()
    replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '    val '+prop+' = maker.bool("'+key+'", '+default+')\n    val storySkip = maker.bool("story_skip")')
    replace("prefs/src/main/java/io/github/fate_grand_automata/prefs/Preferences.kt", "    override val storySkip by prefs.storySkip", "    override val "+prop+" by prefs."+prop+"\n    override val storySkip by prefs.storySkip")
    replace(scripts+"prefs/IPreferences.kt", "    val storySkip: Boolean", "    val "+prop+": Boolean get() = "+default+"\n    val storySkip: Boolean")

# Defaults leave new recognition off in the normal farming profile.
labels = [
 ("suzuneStoryConfirm","ストーリー開始確認","Story quest confirmation","戦闘なし・編成前の確認画面","Confirm story-only and pre-party quests"),
 ("suzuneQuestSelectionWait","クエスト選択後の待機（2.5秒）","Wait after quest selection (2.5 s)","OFFで固定待機を省略。AP不足画面は後から表示されても再判定します。","OFF skips the fixed delay. Late AP refill dialogs are checked again."),
 ("suzuneFocusRetry","フォーカス復帰時の操作再試行","Retry after focus restoration","開始確認・NEXT・認識済み通知・編成・選択肢。画面が変わっていない場合に早めに1回再試行。","Story confirmations, NEXT, recognized notices, formation dialogs and choices. One early retry if the recognized screen remains unchanged."),
 ("suzunePartyConditions","編成条件を閉じる","Close party conditions","編成条件の案内を閉じます。","Dismiss the recognized formation conditions notice."),
 ("suzuneAutoPartyNo","自動編成しない","Decline automatic formation","自動編成の実行確認で左のボタンを選びます。","Decline automatic formation on the recognized confirmation."),
 ("suzuneStoryChoice","スキップ後の選択肢を選ぶ","Select story choice after skip","スキップ後の選択肢を確認し一番上を選びます。","Choose the uppermost recognized story choice after skipping."),
 ("suzuneStoryNext","NEXT自動選択","Auto-select story NEXT","旧版の金色NEXT＋クエストリング判定","Legacy gold NEXT and quest-ring recognition"),
 ("suzuneStoryTutorial","既知のチュートリアルを閉じる","Close known story tutorials","見出しと閉じるボタンの両方を確認","Requires both a known heading and close button"),
 ("suzuneStorySkipRecovery","シナリオスキップ補助","Story skip recovery","本家のスキップ設定がONのときだけ状態を再確認","Recheck skip when upstream story skip is enabled"),
 ("suzuneChapterPopup","章クリア・ログイン・特異点の通知","Chapter and login notifications","日本語OCRと閉じるボタンを確認","JP OCR and a confirmed close button"),
 ("suzuneSupportTab","JPサポートタブ補正","JP support layout correction","オススメ挿入時のクラス位置と読み込み判定を補正","Correct class positions when the recommended tab is present"),
 ("suzuneFastResults","ストーリーリザルト高速化","Faster story results","短い連打と画面再確認。本家設定には影響しません","Short bursts and fresh screen checks"),
 ("suzuneNextCommon","NEXT：冬木・共通","NEXT: Fuyuki / common","NEXT自動選択がONのときだけ使用","Only used when NEXT is enabled"),
 ("suzuneNextOrleans","NEXT：オルレアン","NEXT: Orleans","NEXT自動選択がONのときだけ使用","Only used when NEXT is enabled"),
 ("suzuneNextSeptem","NEXT：セプテム","NEXT: Septem","NEXT自動選択がONのときだけ使用","Only used when NEXT is enabled"),
]
for lang in ["","-ja"]:
    xml = ["<resources>"]
    for prop,ja,en,ja_desc,en_desc in labels:
        key=prop.lower()
        xml.append('    <string name="'+key+'">'+(ja if lang else en)+'</string>')
        xml.append('    <string name="'+key+'_summary">'+(ja_desc if lang else en_desc)+'</string>')
    xml.append("</resources>")
    add("app/src/main/res/values"+lang+"/suzune_story_addons.xml","\n".join(xml))
# Add-on settings are now hosted in StoryGroup (v0.8.1 below), not BattleGroup.
add(scripts+"IStoryExtras.kt","""package io.github.fate_grand_automata.scripts

interface IStoryExtras {
    fun handle(allowNext: Boolean): Boolean
    fun reset()
}""")
add(app+"runner/SplitStoryExtras.kt", (Path(__file__).parent / "SplitStoryExtras.kt").read_text(encoding="utf-8"))
replace(app+"di/script/ScriptsModule.kt", "    abstract fun bindOcrService(ocrService: TesseractOcrService): OcrService", """    abstract fun bindOcrService(ocrService: TesseractOcrService): OcrService

    @ScriptScope
    @Binds
    abstract fun bindStoryExtras(handler: io.github.fate_grand_automata.runner.SplitStoryExtras):
        io.github.fate_grand_automata.scripts.IStoryExtras""")
battle = scripts+"entrypoints/AutoBattle.kt"
replace(battle, "    private val ceDropsTracker: CEDropsTracker\n", """    private val ceDropsTracker: CEDropsTracker,
    private val storyExtras: io.github.fate_grand_automata.scripts.IStoryExtras
""")
replace(battle, "    private var isInBattle = false", """    private var isInBattle = false
    private var lastBattleSeen = 0L
    private var lastStoryScan = 0L
    private fun storyExtrasEnabled() = prefs.suzuneStoryNext || prefs.suzuneStoryTutorial
    private val storyClock = kotlin.time.TimeSource.Monotonic.markNow()
    private fun storyMillis() = storyClock.elapsedNow().inWholeMilliseconds""")
replace(battle, """            { battle.isIdle() } to {
                storySkipPossible = false""", """            { battle.isIdle() } to {
                if (storyExtrasEnabled()) {
                    if (!isInBattle) storyExtras.reset()
                    lastBattleSeen = storyMillis()
                }
                storySkipPossible = false""")
replace(battle, """            actor?.invoke()

            0.5.seconds.wait()""", """            if (actor == null && storyExtrasEnabled()) {
                val now = storyMillis()
                if (now - lastStoryScan >= 1000L) {
                    lastStoryScan = now
                    storyExtras.handle(!isInBattle || now - lastBattleSeen >= 5000L)
                }
            } else actor?.invoke()

            0.5.seconds.wait()""")
replace(battle, """    private fun menu() {
        // In case""", """    private fun menu() {
        // A recognized NEXT or tutorial owns this iteration before the stock fixed quest position.
        if (storyExtrasEnabled() && storyExtras.handle(true)) return
        // In case""")
replace(battle, """        if (prefs.gameServer !is GameServer.Jp) return null
        // Require both""", """        if (!prefs.suzuneStoryConfirm || prefs.gameServer !is GameServer.Jp) return null
        // Require both""")
replace(battle, """        prefs.storySkip && storySkipPossible &&
                locations.menuStorySkipRegion.exists""", """        prefs.storySkip && (storySkipPossible || prefs.suzuneStorySkipRecovery) &&
                locations.menuStorySkipRegion.exists""")
print("v0.7 optional story extras applied.")


# v0.8: port remaining commonly used v12R features independently of NEXT.
add(app+"runner/ChapterPopupReader.kt", (Path(__file__).parent/"ChapterPopupReader.kt").read_text(encoding="utf-8"))
replace(scripts+"IStoryExtras.kt", "    fun reset()\n", "    fun reset()\n    fun close() {}\n")
replace(battle, "prefs.suzuneStoryNext || prefs.suzuneStoryTutorial", "prefs.suzuneStoryNext || prefs.suzuneStoryTutorial || prefs.suzuneChapterPopup")
replace(battle, """        } finally {
            refill.autoDecrement()""", """        } finally {
            storyExtras.close()
            refill.autoDecrement()""")
replace(battle, "    private var lastStoryScan = 0L", """    private var lastStoryScan = 0L
    private var fastResultPass = false

    private fun handleFastResultPass(): Boolean {
        if (!prefs.suzuneFastResults || !fastResultPass) return false
        val action: (() -> Unit)? = useSameSnapIn {
            when {
                isInBondScreen() -> ({ handleBondScreen() })
                isInResult() -> ({ result() })
                isInDropsScreen() -> ({ dropScreen() })
                isInQuestRewardScreen() -> ({ questReward() })
                else -> null
            }
        }
        if (action == null) {
            fastResultPass = false
            return false
        }
        action.invoke()
        return true
    }""")
replace(battle, """        while (true) {
            val actor = useSameSnapIn {""", """        while (true) {
            if (handleFastResultPass()) {
                0.25.seconds.wait()
                continue
            }
            val actor = useSameSnapIn {""")
replace(battle, """        locations.resultClick.click(
            times = if (prefs.screenshotBond) 5 else 15
        )""", """        if (prefs.suzuneFastResults) fastResultPass = true
        locations.resultClick.click(
            times = when {
                prefs.screenshotBond -> 5
                prefs.suzuneFastResults -> 6
                else -> 15
            }
        )""")
# Only verified class-tab layout; retain the user's configured support selection.
story_template("suzune_support_recommended_tab.png",82,37,"eNptlM1TW1UYxk39B7wBXZPc0Bldldwb6pZ7zk2Koxtzb/lamZjwpRuBXAy4Ktg4JTrjR63TpN0Iw7eLKkyBhoXOQFtIF1Xk87IsIck5eyXn+J6bwLDwXWTy5v7yvOc875Okbg+nUpY5sv3og9LKgFu9GY+ZlyseNzAKzW3ZKQEmzAn79/cPpjXJq2C/1wuvpmko1YI+kFzbTlmWNZzQH9CX7zwel4DxeiRJ8qqmibwX5Q/dX0uJGlQf8JdvT2sBK2FZ8W4rAfNMf5sVj8cTccsa0nzJ+biocCMovjUkdWzVamUQm570ebeJ5Lb7GAp5Qwv0z/omd4dNqnUAYMPDWkMKSAkkb4JgzOzJ8VdBQ+k45tUqRlUAaw0/UVSl/adZUXN5Xpyd+bjD/l/wlYxRYPsIihDK2dHB4AW4H8aXwJ06jFRy3nFWGqydkfNdDS7zjdOAxK+vm1ix6SXwxurW6urqNuUbft1sGoULP1+zeeW7OtNA9oUiPxsMgPtW9x3KlwBEPaLrWXBAEx1V5aFIcUBWxB46KZsEEGOxPV+GVwbqoJuDWWtCtrL1OCr2536ji5IfFN3ZodtTn+VnEQB1sZjP8wAWuoc0L0jIr31Cy7dkAYp4vLnA/2mRsaFCPOQbAtxxi9BANXzNSxEfgAY0yvU82/XI2CmlVZzxL5ckq6JVf+HFiAqg6Tyz2YYkBFK3LdzvuCq5HUEUesH3NLUaW0PpI/xnlxB4PnMvluVg8t9+Rw+3vHcMNgYcDuRHKPv2ivj8cOXHthe8lOe7NbDpU85+8+pVQRzI8spHzhG3Zof6KH/2hNZApDwUDldBE4Xy/PSa82B1OpymbHrhHNSursNdzkERvN2GKjgVXOelL7PnoL/1mJfG5NpodZTy/YgzeuX7TngfmwDQJyb7JiAuTyFlzmWCixCWJa8Ap+NZyjZRmu42+RyDn4BVpXHHRwN3iFWchoVviV7I0aT8RXU0UvuE+WzTkTT0CdFVphR4FMgQVrpVl66CCtghglQaEyBuyzlBLYRVrLfnOdvTBIhU8EbMKlNOlhEkSx+Bd5CsszEZmxlCKkteuMIJUpESzFJenrEZ2xeJaM9xdjB/DNeB1MGvBNwwM/QEBsu9ecqLsQU4zbiiBDNgwAaM5PtR3YB8g1Fw6gLScds8zFrydILkMlKTgJTGfGkYctfAhJSnMNaztKAFuudtzg4/c13NMXIa68kJRz+UOo852QwHj/hpNHTvqxyAjXdsAs5cc/lGGf13GL7Fy5Med/M6gP7eeTLpaT3ctsHw+jRnrDjgkkVaC0KQ70UkRU5TsqxnkvsR17twI7oj+fo5YZtNbhU1L7Ll4CLh5SnoIBjlu8l8cNzjvg5HI3+4fCBUHJBkHakT5TFYFnsWkeBvp3GxGO23Vc0lN8PhySOX+CHttVxRdIz6DqNSF2XLDW5Y15X0ntZl/wef+zxM")
replace(scripts+"Images.kt", '    Cancel("cancel.png")', '    SuzuneRecommendedTab("suzune_support_recommended_tab.png"),\n    Cancel("cancel.png")')
replace(scripts+"locations/SupportScreenLocations.kt", "    val extraRegion = Region(1200, 200, 130, 130) + headerOffset", """    val recommendedTabRegion = Region(95,205,230,120) + headerOffset
    val extraRegion = Region(1200, 200, 130, 130) + headerOffset""")
replace(scripts+"locations/SupportScreenLocations.kt", """    fun locate(supportClass: SupportClass) = when (supportClass) {""", """    fun locate(supportClass: SupportClass, recommendedTab: Boolean = false) = (if (recommendedTab) when (supportClass) {
        SupportClass.None -> 0
        SupportClass.All -> 296
        SupportClass.Saber -> 423
        SupportClass.Archer -> 548
        SupportClass.Lancer -> 666
        SupportClass.Rider -> 785
        SupportClass.Caster -> 902
        SupportClass.Assassin -> 1028
        SupportClass.Berserker -> 1150
        SupportClass.Extra -> 1272
        SupportClass.Mix -> 1390
    } else when (supportClass) {""")
replace(scripts+"locations/SupportScreenLocations.kt", """    }.let { x -> Location(x, 256) + headerOffset }""", """    }).let { x -> Location(x, 256) + headerOffset }""")
replace(scripts+"modules/SupportScreen.kt", """    fun isListLoaded(): Boolean
}""", """    fun isListLoaded(): Boolean
    fun preferLoadedList(): Boolean = false
}""")
replace(scripts+"modules/SupportScreen.kt", """    override fun click(supportClass: SupportClass) =
        locations.support.locate(supportClass).click()""", """    private fun hasRecommendedTab() = prefs.suzuneSupportTab &&
        prefs.gameServer is io.github.fate_grand_automata.scripts.enums.GameServer.Jp &&
        locations.support.recommendedTabRegion.exists(images[Images.SuzuneRecommendedTab], similarity = 0.77)

    override fun click(supportClass: SupportClass) =
        locations.support.locate(supportClass, hasRecommendedTab()).click()

    override fun preferLoadedList() = prefs.suzuneSupportTab &&
        prefs.gameServer is io.github.fate_grand_automata.scripts.enums.GameServer.Jp""")
replace(scripts+"modules/SupportScreen.kt", """    override fun isAnyDialogOpen() =
        images[Images.SupportExtra] !in locations.support.extraRegion""", """    override fun isAnyDialogOpen() =
        !hasRecommendedTab() && images[Images.SupportExtra] !in locations.support.extraRegion""")
replace(scripts+"modules/SupportScreenRefresher.kt", """                    // wait for dialogs to close
                    screen.isAnyDialogOpen()""", """                    // JP optional layout recovery: a loaded list takes precedence.
                    screen.preferLoadedList() && screen.isListLoaded() -> return
                    // wait for dialogs to close
                    screen.isAnyDialogOpen()""")
print("v0.8 optional chapter OCR, support layout and result speed applied.")


# v0.8.1: only settings navigation and presentation; preference keys and engine unchanged.
for lang in ["","-ja"]:
    names = [
        ("suzune_story_tab","ストーリー","Story"),
        ("suzune_group_progress","ストーリー進行","Story progression"),
        ("suzune_group_next","NEXT認識","NEXT recognition"),
        ("suzune_group_next_detail","対象の章","Chapter filters"),
        ("suzune_group_next_off","NEXT自動選択をONにすると章別設定が表示されます。","Enable auto-select NEXT to display chapter filters."),
        ("suzune_group_popup","報酬・案内画面","Rewards and notices"),
        ("suzune_group_battle","戦闘・サポート補助","Battle and support helpers"),
    ]
    xml = ["<resources>"]
    for key,ja,en in names:
        xml.append('    <string name="'+key+'">'+(ja if lang else en)+'</string>')
    xml.append("</resources>")
    add("app/src/main/res/values"+lang+"/suzune_story_groups.xml","\n".join(xml))
add(app+"ui/more/StoryGroup.kt",(Path(__file__).parent/"StoryGroup.kt").read_text(encoding="utf-8"))
replace(app+"ui/more/MoreOptionsScreen.kt","                            MoreSettingsGroup.Storage -> {","""                            MoreSettingsGroup.Story -> {
                                storyGroup(vm.prefsCore)
                            }

                            MoreSettingsGroup.Storage -> {""")
replace(app+"ui/more/MoreOptionsScreen.kt","    Battle, Storage, Advanced;","    Battle, Story, Storage, Advanced;")
replace(app+"ui/more/MoreOptionsScreen.kt","            Storage -> R.string.p_storage","""            Story -> R.string.suzune_story_tab
            Storage -> R.string.p_storage""")
print("v0.8.1 story settings tab and groups applied.")


# v0.8.2: prioritize known story confirmation during stock post-selection wait.
# Keep refill checks and the configured wait multiplier for ordinary quests.
replace(battle, """    private fun afterSelectingQuest() {
        // delay so refill with copper is not disturbed
        2.5.seconds.wait()""", """    private fun afterSelectingQuest() {
        // Preserve stock behavior for repeat farming and when story confirmation is OFF.
        if (!prefs.suzuneQuestSelectionWait) {
            // No fixed post-selection delay. The normal checks below still run.
        } else if (!isContinuing && prefs.suzuneStoryConfirm && prefs.gameServer is GameServer.Jp) {
            val budget = 2.5.seconds * prefs.platformPrefs.waitMultiplier
            val started = kotlin.time.TimeSource.Monotonic.markNow()
            while (started.elapsedNow() < budget) {
                val remaining = budget - started.elapsedNow()
                if (remaining.isPositive()) minOf(0.20.seconds, remaining).wait(false)
                // Two distinct image anchors in a fresh shared screenshot, as in v0.6.
                if (useSameSnapIn { findStoryQuestStart() } != null) {
                    confirmStoryQuest()
                    return
                }
            }
        } else {
            // delay so refill with copper is not disturbed
            2.5.seconds.wait()
        }""")
print("v0.8.2 responsive story confirmation applied.")


# v0.8.3: when the fixed wait is OFF, recognize delayed stamina dialogs in the
# normal main loop as well. Refill still rechecks a fresh frame and uses stock logic.
replace(battle, """            { isInMenu() } to { menu() },""", """            { !prefs.suzuneQuestSelectionWait &&
                images[Images.Stamina] in locations.staminaScreenRegion } to { refill.refill() },
            { isInMenu() } to { menu() },""")
print("v0.8.3 optional post-selection wait applied.")


# v0.8.4: optional read-only input focus status. No focus requests or extra
# gestures. Reuse existing portrait overlay refresh (approximately 1 second).
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneFocusIndicator = maker.bool("suzune_focus_indicator", false)
    val storySkip = maker.bool("story_skip")''')
for lang in ["","-ja"]:
    ja = bool(lang)
    label = "FGOフォーカス状態を表示" if ja else "Show FGO input focus"
    summary = "分割操作中にFGO・他・不明を表示する診断用機能。自動でフォーカスを変更しません。" if ja else "Show FGO, other, or unknown input focus in split mode. Read-only diagnostic."
    add("app/src/main/res/values"+lang+"/suzune_focus_indicator.xml", '<resources>\n<string name="suzune_focus_indicator">'+label+'</string>\n<string name="suzune_focus_indicator_summary">'+summary+'</string>\n</resources>')
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.stageCounterNew.SwitchPreference(""", """    item {
        prefs.suzuneFocusIndicator.SwitchPreference(
            title = stringResource(R.string.suzune_focus_indicator),
            summary = stringResource(R.string.suzune_focus_indicator_summary)
        )
    }

    item {
        prefs.stageCounterNew.SwitchPreference(""")
replace(app+"accessibility/SplitTarget.kt", """    fun region(): Region {""", """    // Input focus is distinct from accessibility focus. Do not inspect other
    // apps' content or try to change their focus.
    fun inputFocusStatus(): Boolean? {
        val bound = target ?: return null
        return runCatching {
            windows().singleOrNull { it.id == bound.id }?.isFocused
        }.getOrNull()
    }
    fun region(): Region {""")
replace(app+"runner/ScriptRunnerOverlay.kt", """    private var portraitStop: android.widget.Button? = null""", """    private var portraitStop: android.widget.Button? = null
    private var portraitFocus: android.widget.TextView? = null""")
replace(app+"runner/ScriptRunnerOverlay.kt", """        portraitStop = null
        io.github""", """        portraitStop = null
        portraitFocus = null
        io.github""")
replace(app+"runner/ScriptRunnerOverlay.kt", """        portraitStop?.isEnabled = scriptManager.scriptState is ScriptState.Started
    }""", """        portraitStop?.isEnabled = scriptManager.scriptState is ScriptState.Started
        portraitFocus?.apply {
            val enabled = prefsCore.suzuneFocusIndicator.get() &&
                io.github.fate_grand_automata.accessibility.SplitTarget.active
            val visibilityWanted = if (enabled) android.view.View.VISIBLE else android.view.View.GONE
            if (visibility != visibilityWanted) visibility = visibilityWanted
            if (enabled) {
                val focus = io.github.fate_grand_automata.accessibility.SplitTarget.inputFocusStatus()
                val label = when (focus) {
                    true -> "FGO"
                    false -> "OTHER"
                    null -> "?"
                }
                if (text.toString() != label) text = label
                setTextColor(when (focus) {
                    true -> 0xFFA5D6A7.toInt()
                    false -> 0xFFFFD180.toInt()
                    null -> android.graphics.Color.WHITE
                })
            }
        }
    }""")
replace(app+"runner/ScriptRunnerOverlay.kt", """        panel.addView(stop, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))""", """        panel.addView(stop, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))
        val focusView = android.widget.TextView(owner).apply {
            textSize = 10f
            gravity = Gravity.CENTER
            visibility = android.view.View.GONE
            contentDescription = "FGO input focus status"
        }
        panel.addView(focusView, android.widget.LinearLayout.LayoutParams(dp(48), dp(44)))""")
replace(app+"runner/ScriptRunnerOverlay.kt", """            portraitStop = stop
            panel.addOnLayoutChangeListener""", """            portraitStop = stop
            portraitFocus = focusView
            panel.addOnLayoutChangeListener""")
print("v0.8.4 read-only input focus indicator applied.")


# v0.8.5: bounded, screen-verified retry for two known story transitions.
# No forced focus, no change to battle clicks, AP spending or other applications.
replace(scripts+"IStoryExtras.kt", "    fun close() {}", """    fun close() {}
    fun inputFocusStatus(): Boolean? = null""")
replace(battle, "    private var lastStoryScan = 0L", """    private var lastStoryScan = 0L
    private var lastFocusRetryAt: Long = -1500L""")
replace(battle, """        val start = useSameSnapIn { findStoryQuestStart() } ?: return
        start.region.click()
        storySkipPossible = true""", """        val start = useSameSnapIn { findStoryQuestStart() } ?: return
        val mayHaveLostTap = prefs.suzuneFocusRetry &&
            storyMillis() - lastFocusRetryAt >= 1500L &&
            storyExtras.inputFocusStatus() == false
        start.region.click()
        if (mayHaveLostTap) {
            0.20.seconds.wait(false)
            // The input focus must now belong to FGO, and both known dialog
            // anchors must still be present in two fresh frames.
            if (storyExtras.inputFocusStatus() == true) {
                val first = useSameSnapIn { findStoryQuestStart() }
                if (first != null && sameStoryButton(start, first)) {
                    0.12.seconds.wait(false)
                    val second = useSameSnapIn { findStoryQuestStart() }
                    if (second != null && sameStoryButton(start, second) &&
                        storyExtras.inputFocusStatus() == true) {
                        lastFocusRetryAt = storyMillis()
                        second.region.click()
                    }
                }
            }
        }
        storySkipPossible = true""")
replace(battle, "    private fun confirmStoryQuest() {", """    private fun sameStoryButton(a: Match, b: Match): Boolean =
        kotlin.math.abs(a.region.center.x - b.region.center.x) <= 12 &&
        kotlin.math.abs(a.region.center.y - b.region.center.y) <= 12 &&
        a.region.width == b.region.width && a.region.height == b.region.height

    private fun confirmStoryQuest() {""")
print("v0.8.5 bounded story focus retry applied.")


# v0.8.6: narrowly scoped JP party notices and post-skip choices.
replace(scripts+"IStoryExtras.kt", "    fun inputFocusStatus(): Boolean? = null", """    fun inputFocusStatus(): Boolean? = null
    fun handleSpecial(allowChoice: Boolean, allowParty: Boolean): Boolean = false
    fun resetSpecial() {}""")
replace(battle, "    private var lastFocusRetryAt: Long = -1500L", """    private var lastFocusRetryAt: Long = -1500L
    private var storySkipAttempted = false""")
replace(battle, """                storySkipPossible = false
                isInBattle = true""", """                storySkipAttempted = false
                storyExtras.resetSpecial()
                storySkipPossible = false
                isInBattle = true""")
replace(battle, """            val actor = useSameSnapIn {
                screens""", """            if (prefs.gameServer is GameServer.Jp &&
                storyExtras.handleSpecial(prefs.storySkip, true)) {
                0.25.seconds.wait(false)
                continue
            }
            val actor = useSameSnapIn {
                screens""")
replace(battle, """    private fun menu() {
        // A recognized""", """    private fun menu() {
        storySkipAttempted = false
        storyExtras.resetSpecial()
        // A recognized""")
replace(battle, """    private fun skipStory() {
        locations.menuStorySkipClick.click()""", """    private fun skipStory() {
        storySkipAttempted = true
        locations.menuStorySkipClick.click()""")
replace(battle, """    fun startQuest() {
        partySelection.selectParty()""", """    fun startQuest() {
        // A verified special popup takes priority over the normal party click.
        if (storyExtras.handleSpecial(false, true)) {
            storySkipPossible = true
            return
        }
        partySelection.selectParty()""")
print("v0.8.6 party and post-skip recognition applied.")



# v0.8.7: optional keyboard-first pause for portrait split sessions.
# Do not change input focus, inject additional taps, or read typed text.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneTypingPriority = maker.bool("suzune_typing_priority", false)
    val storySkip = maker.bool("story_skip")''')
for lang in ["","-ja"]:
    ja=bool(lang)
    label="文字入力優先モード" if ja else "Prioritize typing"
    summary="分割画面でキーボード表示中は自動操作を待機。閉じてから1秒後に再開。設定変更は次の実行から反映。" if ja else "Pause split-screen automation while the keyboard is visible. Resume one second after dismissal. Applies to the next run."
    add("app/src/main/res/values"+lang+"/suzune_typing_priority.xml", '<resources>\n<string name="suzune_typing_priority">'+label+'</string>\n<string name="suzune_typing_priority_summary">'+summary+'</string>\n</resources>')
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.suzuneFocusIndicator.SwitchPreference(""", """    item {
        prefs.suzuneTypingPriority.SwitchPreference(
            title = stringResource(R.string.suzune_typing_priority),
            summary = stringResource(R.string.suzune_typing_priority_summary)
        )
    }

    item {
        prefs.suzuneFocusIndicator.SwitchPreference(""")
replace(app+"accessibility/SplitTarget.kt", """    @Volatile var waitingForPane = false
        private set""", """    @Volatile var waitingForPane = false
        private set
    @Volatile var typingPriority = false
    @Volatile var waitingForKeyboard = false
        private set
    private var lastKeyboardSeen: Long? = null

    // Only inspect window type and bounds; never inspect keyboard or editor content.
    private fun keyboardBlocksAutomation(): Boolean {
        if (!typingPriority) return false
        val now = android.os.SystemClock.elapsedRealtime()
        val visible = windows().any { w ->
            if (w.type != AccessibilityWindowInfo.TYPE_INPUT_METHOD) false
            else !Rect().also { w.getBoundsInScreen(it) }.isEmpty
        }
        if (visible) {
            lastKeyboardSeen = now
            return true
        }
        val last = lastKeyboardSeen ?: return false
        if (now - last < 1000L) return true
        lastKeyboardSeen = null
        return false
    }""")
replace(app+"accessibility/SplitTarget.kt", """        exitManager = null
        waitingForPane = false
        lastOtherEvent = 0L""", """        exitManager = null
        waitingForPane = false
        typingPriority = false
        waitingForKeyboard = false
        lastKeyboardSeen = null
        lastOtherEvent = 0L""")
replace(app+"runner/ScriptManager.kt", """        if (io.github.fate_grand_automata.accessibility.SplitTarget.active)
            io.github.fate_grand_automata.accessibility.SplitTarget.exitManager = hiltEntryPoint.exitManager()""", """        if (io.github.fate_grand_automata.accessibility.SplitTarget.active) {
            io.github.fate_grand_automata.accessibility.SplitTarget.exitManager = hiltEntryPoint.exitManager()
            io.github.fate_grand_automata.accessibility.SplitTarget.typingPriority = prefsCore.suzuneTypingPriority.get()
        }""")
replace(app+"accessibility/SplitTarget.kt", """                manager?.checkExitRequested()
                try {
                    validate()""", """                manager?.checkExitRequested()
                if (keyboardBlocksAutomation()) {
                    if (manager == null || android.os.Looper.myLooper() == android.os.Looper.getMainLooper())
                        throw TemporarilyUnavailable()
                    interrupted = true
                    waitingForKeyboard = true
                    Thread.sleep(100)
                    continue
                }
                waitingForKeyboard = false
                try {
                    validate()""")
replace(app+"accessibility/SplitTarget.kt", """                        validate()
                    }
                    return interrupted""", """                        if (keyboardBlocksAutomation()) continue
                        validate()
                    }
                    return interrupted""")
replace(app+"accessibility/SplitTarget.kt", """        } finally {
            waitingForPane = false
        }""", """        } finally {
            waitingForPane = false
            waitingForKeyboard = false
        }""")
replace(app+"runner/ScriptRunnerOverlay.kt", """            text = if (io.github.fate_grand_automata.accessibility.SplitTarget.waitingForPane) "待"
                else if""", """            text = if (io.github.fate_grand_automata.accessibility.SplitTarget.waitingForKeyboard) "鍵"
                else if (io.github.fate_grand_automata.accessibility.SplitTarget.waitingForPane) "待"
                else if""")
print("v0.8.7 optional keyboard-first pause applied.")


# v0.9.0: explicit user-initiated, OS-scoped screenshot of the bound FGO window.
# Never take a whole-display screenshot as a fallback or upload automatically.
replace("app/src/main/res/xml/tapper_service.xml", 'android:canPerformGestures="true"', 'android:canPerformGestures="true"\n    android:canTakeScreenshot="true"')
replace(app+"runner/ScriptRunnerOverlay.kt", "    private var portraitFocus: android.widget.TextView? = null", """    private var portraitFocus: android.widget.TextView? = null
    private var portraitCapture: android.widget.Button? = null""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        portraitFocus = null", """        portraitFocus = null
        portraitCapture = null""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        portraitStop?.isEnabled = scriptManager.scriptState is ScriptState.Started", """        portraitStop?.isEnabled = scriptManager.scriptState is ScriptState.Started
        portraitCapture?.isEnabled = android.os.Build.VERSION.SDK_INT >= 34 &&
            io.github.fate_grand_automata.accessibility.SplitTarget.active &&
            !io.github.fate_grand_automata.accessibility.GameWindowScreenshot.busy""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        panel.addView(focusView, android.widget.LinearLayout.LayoutParams(dp(48), dp(44)))", """        panel.addView(focusView, android.widget.LinearLayout.LayoutParams(dp(48), dp(44)))
        val capture = makeButton("📷").apply {
            contentDescription = "FGO画面のみ撮影"
            setOnClickListener {
                io.github.fate_grand_automata.accessibility.GameWindowScreenshot.capture()
                refreshPortraitButtons()
            }
        }
        panel.addView(capture, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))""")
replace(app+"runner/ScriptRunnerOverlay.kt", "            portraitFocus = focusView", """            portraitFocus = focusView
            portraitCapture = capture""")
add(app+"accessibility/GameWindowScreenshot.kt", '''package io.github.fate_grand_automata.accessibility

import android.accessibilityservice.AccessibilityService
import android.content.ClipData
import android.content.ContentValues
import android.content.Intent
import android.graphics.Bitmap
import android.os.Build
import android.provider.MediaStore
import android.widget.Toast
import androidx.annotation.RequiresApi
import java.util.concurrent.atomic.AtomicBoolean

/** Only the currently bound FGO window, requested by the user's camera button. */
object GameWindowScreenshot {
    private val running = AtomicBoolean(false)
    val busy: Boolean get() = running.get()

    fun capture() {
        val service = TapperService.instance ?: return
        if (Build.VERSION.SDK_INT < 34) {
            Toast.makeText(service, "FGOのみ撮影はAndroid 14以降に対応", Toast.LENGTH_SHORT).show()
            return
        }
        if (!running.compareAndSet(false, true)) return
        captureWindow(service)
    }

    @RequiresApi(34)
    private fun captureWindow(service: AccessibilityService) {
        fun fail(message: String) {
            running.set(false)
            Toast.makeText(service, message, Toast.LENGTH_SHORT).show()
        }
        val target = runCatching { SplitTarget.validate() }.getOrElse {
            fail("FGOの分割画面を確認できません"); return
        }
        try {
            service.takeScreenshotOfWindow(target.id, service.mainExecutor,
                object : AccessibilityService.TakeScreenshotCallback {
                    override fun onFailure(errorCode: Int) {
                        fail("FGO画面の撮影に失敗しました ($errorCode)")
                    }

                    override fun onSuccess(result: AccessibilityService.ScreenshotResult) {
                        val hardware = result.hardwareBuffer
                        val bitmap = try {
                            // Fail closed if the original bound game pane has changed.
                            check(SplitTarget.validate() == target)
                            val wrapped = checkNotNull(Bitmap.wrapHardwareBuffer(hardware, result.colorSpace))
                            try {
                                // Do not accept a display-sized or otherwise ambiguous image.
                                check(wrapped.width == target.rect.width() &&
                                    wrapped.height == target.rect.height())
                                checkNotNull(wrapped.copy(Bitmap.Config.ARGB_8888, false))
                            } finally {
                                wrapped.recycle()
                            }
                        } catch (e: Exception) {
                            fail("FGOの画面範囲を確認できません。保存を中止しました")
                            return
                        } finally {
                            hardware.close()
                        }
                        Thread({
                            val resolver = service.contentResolver
                            var uri: android.net.Uri? = null
                            var published = false
                            try {
                                val values = ContentValues().apply {
                                    put(MediaStore.Images.Media.DISPLAY_NAME,
                                        "SuzuneFGO-" + System.currentTimeMillis() + ".png")
                                    put(MediaStore.Images.Media.MIME_TYPE, "image/png")
                                    put(MediaStore.Images.Media.RELATIVE_PATH, "Pictures/SuzuneFGO")
                                    put(MediaStore.Images.Media.IS_PENDING, 1)
                                }
                                val saved = checkNotNull(resolver.insert(
                                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values))
                                uri = saved
                                checkNotNull(resolver.openOutputStream(saved)).use {
                                    check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it))
                                }
                                check(resolver.update(saved, ContentValues().apply {
                                    put(MediaStore.Images.Media.IS_PENDING, 0)
                                }, null, null) == 1)
                                published = true
                                service.mainExecutor.execute {
                                    running.set(false)
                                    Toast.makeText(service, "FGO画面を保存しました", Toast.LENGTH_SHORT).show()
                                    val share = Intent(Intent.ACTION_SEND).apply {
                                        type = "image/png"
                                        putExtra(Intent.EXTRA_STREAM, saved)
                                        clipData = ClipData.newUri(resolver, "FGO screenshot", saved)
                                        addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                    }
                                    runCatching {
                                        service.startActivity(Intent.createChooser(share, "FGO画面を共有").apply {
                                            addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_GRANT_READ_URI_PERMISSION)
                                        })
                                    }.onFailure {
                                        Toast.makeText(service, "共有画面を開けません。ギャラリーから選択してください", Toast.LENGTH_LONG).show()
                                    }
                                }
                            } catch (e: Exception) {
                                if (!published) uri?.let { runCatching { resolver.delete(it, null, null) } }
                                service.mainExecutor.execute { fail("FGO画面の保存に失敗しました") }
                            } finally {
                                bitmap.recycle()
                            }
                        }, "suzune-game-screenshot").start()
                    }
                })
        } catch (e: Exception) {
            fail("FGO画面の撮影を開始できません")
        }
    }
}''')
print("v0.9.0 explicit FGO-window screenshot applied.")


# v0.9.1: explicit user-controlled release of capture and accessibility.
# Never hide an enabled service, change platform privacy settings, or auto-enable it.
replace(app+"runner/ScriptRunnerService.kt", "        var mediaProjectionToken: Intent? = null", """        // Called only by an explicit full-stop control.
        fun stopAll(context: Context) {
            val running = instance
            if (running != null) {
                running.controller.stopAll()
            } else {
                mediaProjectionToken = null
                io.github.fate_grand_automata.accessibility.TapperService.instance?.disableSelf()
            }
        }

        var mediaProjectionToken: Intent? = null""")
replace(app+"runner/ScriptRunnerServiceController.kt", "    fun onDestroy() {", """    fun stopAll() {
        // End the actual automation and projection before disabling accessibility.
        scriptManager.stopScript()
        io.github.fate_grand_automata.accessibility.SplitTarget.clear()
        screenshotServiceHolder.close()
        overlay.hide()
        ScriptRunnerService.mediaProjectionToken = null
        service.stopSelf()
        io.github.fate_grand_automata.accessibility.TapperService.instance?.disableSelf()
    }

    fun onDestroy() {""")
replace(app+"runner/ScriptRunnerOverlay.kt", '        stop.contentDescription = "Suzune FGA stop"', '        stop.contentDescription = "自動操作停止（長押しで画面共有も終了）"')
replace(app+"runner/ScriptRunnerOverlay.kt", "        stop.setOnClickListener { act(ScriptRunnerUIAction.Stop); refreshPortraitButtons() }", """        stop.setOnClickListener { act(ScriptRunnerUIAction.Stop); refreshPortraitButtons() }
        stop.setOnLongClickListener {
            act(ScriptRunnerUIAction.Stop)
            ScriptRunnerService.stopService(service)
            true
        }
        val fullStop = makeButton("全停止").apply {
            textSize = 11f
            contentDescription = "FGA完全停止（画面共有とユーザー補助を終了）"
            setOnClickListener {
                ScriptRunnerService.stopAll(service)
            }
        }
        panel.addView(fullStop, android.widget.LinearLayout.LayoutParams(dp(52), dp(44)))""")
replace(app+"runner/ScriptRunnerNotification.kt", "        return NotificationCompat.Builder(service, Channels.service)", """        val fullStopIntent = PendingIntent.getBroadcast(
            service, 3,
            Intent(service, NotificationReceiver::class.java).apply {
                putExtra(keyAction, actionFullStop)
            },
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val fullStopAction = NotificationCompat.Action.Builder(
            R.drawable.ic_close,
            service.getString(R.string.suzune_full_stop),
            fullStopIntent
        ).build()
        return NotificationCompat.Builder(service, Channels.service)""")
replace(app+"runner/ScriptRunnerNotification.kt", "            .addAction(stopAction)", """            .addAction(stopAction)
            .addAction(fullStopAction)""")
replace(app+"runner/ScriptRunnerNotification.kt", '        const val actionStop = "ACTION_STOP"', '''        const val actionStop = "ACTION_STOP"
        const val actionFullStop = "SUZUNE_ACTION_FULL_STOP"''')
replace(app+"runner/ScriptRunnerNotification.kt", "                actionStop -> ScriptRunnerService.stopService(context)", """                actionStop -> ScriptRunnerService.stopService(context)
                actionFullStop -> ScriptRunnerService.stopAll(context)""")
for lang in ["","-ja"]:
    label = "完全停止" if lang else "Stop all services"
    add("app/src/main/res/values"+lang+"/suzune_full_stop.xml", '<resources>\n<string name="suzune_full_stop">'+label+'</string>\n</resources>')
print("v0.9.1 explicit capture and accessibility shutdown controls applied.")


# v0.9.2: optional capture button and management of only app-owned screenshots.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneScreenshotButton = maker.bool("suzune_screenshot_button", true)
    val storySkip = maker.bool("story_skip")''')
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.suzuneTypingPriority.SwitchPreference(""", """    item {
        prefs.suzuneScreenshotButton.SwitchPreference(
            title = stringResource(R.string.suzune_screenshot_button),
            summary = stringResource(R.string.suzune_screenshot_button_summary),
            enabled = android.os.Build.VERSION.SDK_INT >= 34
        )
    }
    item {
        val ctx = androidx.compose.ui.platform.LocalContext.current
        Preference(
            title = stringResource(R.string.suzune_screenshot_manage),
            summary = stringResource(R.string.suzune_screenshot_manage_summary),
            enabled = android.os.Build.VERSION.SDK_INT >= 29,
            onClick = {
                ctx.startActivity(android.content.Intent(ctx,
                    io.github.fate_grand_automata.accessibility.GameScreenshotGallery::class.java))
            }
        )
    }
    item {
        prefs.suzuneTypingPriority.SwitchPreference(""")
for lang in ["","-ja"]:
    ja=bool(lang)
    values={
        "suzune_screenshot_button":"FGO専用スクショボタン" if ja else "FGO screenshot button",
        "suzune_screenshot_button_summary":"分割画面の撮影ボタンを表示。OFFでも保存済み画像は管理できます。" if ja else "Show the capture button in split mode. Saved images remain manageable.",
        "suzune_screenshot_manage":"撮影画像の管理・削除" if ja else "Manage captured images",
        "suzune_screenshot_manage_summary":"涼音FGAが保存したスクショだけを表示・削除します。" if ja else "View and delete only screenshots saved by Suzune FGA."
    }
    add("app/src/main/res/values"+lang+"/suzune_screenshot_manage.xml",
        "<resources>\n"+"\n".join('<string name="'+key+'">'+value+'</string>' for key,value in values.items())+"\n</resources>")
replace(app+"runner/ScriptRunnerOverlay.kt", """        portraitCapture?.isEnabled = android.os.Build.VERSION.SDK_INT >= 34 &&
            io.github.fate_grand_automata.accessibility.SplitTarget.active &&
            !io.github.fate_grand_automata.accessibility.GameWindowScreenshot.busy""", """        portraitCapture?.apply {
            val showCapture = prefsCore.suzuneScreenshotButton.get() &&
                android.os.Build.VERSION.SDK_INT >= 34
            val wanted = if (showCapture) android.view.View.VISIBLE else android.view.View.GONE
            if (visibility != wanted) visibility = wanted
            isEnabled = showCapture &&
                io.github.fate_grand_automata.accessibility.SplitTarget.active &&
                !io.github.fate_grand_automata.accessibility.GameWindowScreenshot.busy
        }""")
replace(app+"runner/ScriptRunnerOverlay.kt", """                io.github.fate_grand_automata.accessibility.GameWindowScreenshot.capture()
                refreshPortraitButtons()
            }
        }""", """                if (prefsCore.suzuneScreenshotButton.get()) {
                    io.github.fate_grand_automata.accessibility.GameWindowScreenshot.capture()
                }
                refreshPortraitButtons()
            }
            setOnLongClickListener {
                service.startActivity(android.content.Intent(service,
                    io.github.fate_grand_automata.accessibility.GameScreenshotGallery::class.java)
                    .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }
        }""")
replace("app/src/main/AndroidManifest.xml", '        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />', '''        <activity android:name=".accessibility.GameScreenshotGallery"
            android:exported="false"
            android:theme="@android:style/Theme.Material.NoActionBar"
            android:resizeableActivity="true" />
        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />''')
add(app+"accessibility/GameScreenshotGallery.kt", '''package io.github.fate_grand_automata.accessibility

import android.app.Activity
import android.app.AlertDialog
import android.content.ContentUris
import android.graphics.ImageDecoder
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.provider.MediaStore
import android.view.ViewGroup
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ListView
import android.widget.TextView
import android.widget.Toast

/** Explicit management of this application's own exported game screenshots. */
class GameScreenshotGallery : Activity() {
    private data class Shot(val uri: Uri, val name: String)
    private lateinit var list: ListView
    private lateinit var info: TextView
    private lateinit var deleteAll: Button
    private var shots: List<Shot> = emptyList()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        if (Build.VERSION.SDK_INT < 29) { finish(); return }
        val panel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            val pad = (12 * resources.displayMetrics.density).toInt()
            setPadding(pad,pad,pad,pad)
        }
        info = TextView(this).apply { textSize = 17f }
        panel.addView(info)
        val buttons = LinearLayout(this)
        buttons.addView(Button(this).apply {
            text = "戻る"; setOnClickListener { finish() }
        }, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        deleteAll = Button(this).apply {
            text = "一括削除"; setOnClickListener { confirmDelete(shots.toList()) }
        }
        buttons.addView(deleteAll, LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1f))
        panel.addView(buttons)
        list = ListView(this)
        panel.addView(list, LinearLayout.LayoutParams(-1, 0, 1f))
        list.setOnItemClickListener { _, _, position, _ -> shots.getOrNull(position)?.let { preview(it) } }
        setContentView(panel)
    }

    override fun onResume() {
        super.onResume()
        if (::list.isInitialized) reload()
    }

    private fun ownedScreenshots(): List<Shot> {
        val m = MediaStore.Images.Media.EXTERNAL_CONTENT_URI
        val id = MediaStore.Images.Media._ID
        val name = MediaStore.Images.Media.DISPLAY_NAME
        val owner = MediaStore.Images.Media.OWNER_PACKAGE_NAME
        val path = MediaStore.Images.Media.RELATIVE_PATH
        val pending = MediaStore.Images.Media.IS_PENDING
        val mime = MediaStore.Images.Media.MIME_TYPE
        val result = mutableListOf<Shot>()
        val selection = "$owner = ? AND $path = ? AND $name LIKE ? AND $mime = ? AND $pending = 0"
        val args = arrayOf(packageName, "Pictures/SuzuneFGO/", "SuzuneFGO-%.png", "image/png")
        checkNotNull(contentResolver.query(m, arrayOf(id,name), selection, args, "$id DESC")).use { c ->
            while (c.moveToNext()) {
                val n = c.getString(1) ?: continue
                if (!Regex("SuzuneFGO-[0-9]+[.]png").matches(n)) continue
                result.add(Shot(ContentUris.withAppendedId(m,c.getLong(0)), n))
            }
        }
        return result
    }

    private fun reload() {
        shots = try { ownedScreenshots() } catch (e: Exception) {
            Toast.makeText(this,"画像一覧を取得できません",Toast.LENGTH_SHORT).show()
            emptyList()
        }
        info.text = "涼音FGAの撮影画像 (" + shots.size + "枚)"
        deleteAll.isEnabled = shots.isNotEmpty()
        list.adapter = ArrayAdapter(this, android.R.layout.simple_list_item_1, shots.map { it.name })
    }

    private fun preview(shot: Shot) {
        val preview = ImageView(this).apply {
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
            maxHeight = (resources.displayMetrics.heightPixels * .48).toInt()
        }
        try {
            val bmp = ImageDecoder.decodeBitmap(ImageDecoder.createSource(contentResolver, shot.uri)) { decoder, image, _ ->
                val scale = minOf(1.0, 1200.0 / maxOf(image.size.width, image.size.height))
                decoder.setTargetSize((image.size.width*scale).toInt().coerceAtLeast(1),
                    (image.size.height*scale).toInt().coerceAtLeast(1))
            }
            preview.setImageBitmap(bmp)
        } catch (e: Exception) {
            Toast.makeText(this,"プレビューを表示できません",Toast.LENGTH_SHORT).show()
        }
        AlertDialog.Builder(this).setTitle(shot.name).setView(preview)
            .setPositiveButton("削除") { _, _ -> confirmDelete(listOf(shot)) }
            .setNegativeButton("閉じる",null).show()
    }

    private fun confirmDelete(selected: List<Shot>) {
        if (selected.isEmpty()) return
        AlertDialog.Builder(this).setTitle("画像を削除")
            .setMessage("涼音FGAが保存した " + selected.size + " 枚を削除します。元に戻せません。")
            .setNegativeButton("取消",null)
            .setPositiveButton("削除") { _, _ ->
                val stillOwned = try { ownedScreenshots().toSet() } catch (e: Exception) {
                    Toast.makeText(this,"所有権を確認できないため削除を中止しました",Toast.LENGTH_LONG).show()
                    return@setPositiveButton
                }
                var deleted = 0
                for (shot in selected) {
                    if (shot !in stillOwned) continue
                    try {
                        if (contentResolver.delete(shot.uri,null,null) == 1) deleted++
                    } catch (e: Exception) { /* Never request broader media permissions. */ }
                }
                Toast.makeText(this, "$deleted / " + selected.size + " 枚削除しました", Toast.LENGTH_SHORT).show()
                reload()
            }.show()
    }
}''')
print("v0.9.2 optional screenshot button and owned image manager applied.")


# v0.9.3: manage the actual support recognition images, not just screenshots.
replace(app+"util/StorageProvider.kt", "    fun supportImageWriter(kind: SupportImageKind) =", """    // The manager can browse only the three existing support-image directories.
    fun supportImageManagerFolder(kind: SupportImageKind): DocumentFile? {
        val name = when (kind) {
            SupportImageKind.Servant -> "servant"
            SupportImageKind.CE -> "ce"
            SupportImageKind.Friend -> "friend"
        }
        return dirRoot?.findFile(supportFolderName)?.takeIf { it.isDirectory }
            ?.findFile(name)?.takeIf { it.isDirectory }
    }

    fun supportImageWriter(kind: SupportImageKind) =""")
replace(app+"ui/support_img_namer/SupportImageNamer.kt", "                .setNegativeButton(android.R.string.cancel) { dialog, _ -> dialog.dismiss() }", """                .setNeutralButton("登録画像の管理", null)
                .setNegativeButton(android.R.string.cancel) { dialog, _ -> dialog.dismiss() }""")
replace(app+"ui/support_img_namer/SupportImageNamer.kt", """        showOverlayDialog(context) {
            setCancelable(false)""", """        val namingDialog = showOverlayDialog(context) {
            setCancelable(false)""")
replace(app+"ui/support_img_namer/SupportImageNamer.kt", """                .setOnDismissListener {
                    coroutine.resume(Unit)
                }
        }""", """                .setOnDismissListener {
                    coroutine.resume(Unit)
                }
        }
        // Do not dismiss the naming dialog or discard the user's pending selections.
        namingDialog.getButton(androidx.appcompat.app.AlertDialog.BUTTON_NEUTRAL)
            .setOnClickListener { SupportImageManager.show(context, storageProvider, true) }""")
replace(app+"ui/battle_config_item/SupportGroup.kt", """            var supportClass by config.supportClass.remember()""", """            val supportManagerContext = LocalContext.current
            Preference(
                title = "サポート登録画像の管理・削除",
                summary = "サーヴァント・概念礼装・フレンド名の認識画像を管理",
                onClick = {
                    supportManagerContext.startActivity(android.content.Intent(supportManagerContext,
                        io.github.fate_grand_automata.ui.support_img_namer.SupportImageManagerActivity::class.java))
                }
            )

            var supportClass by config.supportClass.remember()""")
replace("app/src/main/AndroidManifest.xml", '        <activity android:name=".accessibility.GameScreenshotGallery"', '''        <activity android:name=".ui.support_img_namer.SupportImageManagerActivity"
            android:exported="false"
            android:theme="@style/AppTheme"
            android:resizeableActivity="true" />
        <activity android:name=".accessibility.GameScreenshotGallery"''')
add(app+"ui/support_img_namer/SupportImageManager.kt", r'''package io.github.fate_grand_automata.ui.support_img_namer

import android.content.Context
import android.graphics.BitmapFactory
import android.os.Bundle
import android.widget.ImageView
import android.widget.Toast
import androidx.appcompat.app.AlertDialog
import androidx.activity.ComponentActivity
import androidx.documentfile.provider.DocumentFile
import dagger.hilt.android.AndroidEntryPoint
import io.github.fate_grand_automata.SupportImageKind
import io.github.fate_grand_automata.runner.ScriptRunnerService
import io.github.fate_grand_automata.util.StorageProvider
import io.github.fate_grand_automata.util.dayNightThemed
import io.github.fate_grand_automata.util.showOverlayDialog
import javax.inject.Inject

@AndroidEntryPoint
class SupportImageManagerActivity : ComponentActivity() {
    @Inject lateinit var storage: StorageProvider

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // A running script may still hold cached templates. Don't mutate its files.
        if (ScriptRunnerService.serviceStarted.value) {
            Toast.makeText(this, "FGAのサービスを停止してから画像を管理してください", Toast.LENGTH_LONG).show()
            finish()
            return
        }
        SupportImageManager.show(this, storage, false) { finish() }
    }
}

object SupportImageManager {
    private fun label(kind: SupportImageKind) = when(kind) {
        SupportImageKind.Servant -> "サーヴァント"
        SupportImageKind.CE -> "概念礼装"
        SupportImageKind.Friend -> "フレンド名"
    }

    private fun dialog(context: Context, overlay: Boolean, block: AlertDialog.Builder.() -> Unit): AlertDialog =
        if (overlay) showOverlayDialog(context, block)
        else AlertDialog.Builder(context.dayNightThemed()).apply(block).show()

    fun show(context: Context, storage: StorageProvider, overlay: Boolean, onClose: () -> Unit = {}) {
        Browser(context, storage, overlay, onClose).categories()
    }

    private class Browser(
        val context: Context, val storage: StorageProvider, val overlay: Boolean,
        val onClose: () -> Unit
    ) {
        private fun say(text: String) = Toast.makeText(context,text,Toast.LENGTH_SHORT).show()
        private fun png(file: DocumentFile): Boolean =
            file.isFile && file.name?.endsWith(".png", true) == true

        fun categories() {
            val kinds = SupportImageKind.entries.toList()
            dialog(context,overlay) {
                setTitle("サポート登録画像の管理")
                setItems(kinds.map { label(it) }.toTypedArray()) { _, i -> browse(kinds[i], null) }
                setNegativeButton("閉じる") { _, _ -> onClose() }
                setOnCancelListener { onClose() }
            }
        }

        private fun folder(kind: SupportImageKind, group: String?): DocumentFile? {
            val root = storage.supportImageManagerFolder(kind) ?: return null
            return if (group == null) root else root.listFiles().firstOrNull {
                it.isDirectory && it.name == group
            }
        }

        private fun back(kind: SupportImageKind, group: String?) {
            if (group == null) categories() else browse(kind,null)
        }

        private fun browse(kind: SupportImageKind, group: String?) {
            val entries = try {
                folder(kind,group)?.listFiles()?.filter {
                    png(it) || (group == null && it.isDirectory && it.name != null)
                }?.sortedBy { it.name?.lowercase() } ?: emptyList()
            } catch(e: Exception) { say("画像一覧を取得できません"); back(kind,group); return }
            val title = label(kind) + (group?.let { " / $it" } ?: "")
            dialog(context,overlay) {
                setTitle(title)
                if (entries.isEmpty()) setMessage("登録画像がありません")
                else setItems(entries.map {
                    (if(it.isDirectory) "📁 " else "") + (it.name ?: "")
                }.toTypedArray()) { _, i ->
                    val item=entries[i]
                    if(item.isDirectory) browse(kind,item.name)
                    else preview(kind,group,item)
                }
                setNegativeButton("戻る") { _, _ -> back(kind,group) }
                setOnCancelListener { back(kind,group) }
            }
        }

        private fun preview(kind: SupportImageKind, group: String?, item: DocumentFile) {
            val image = ImageView(context).apply {
                adjustViewBounds=true
                scaleType=ImageView.ScaleType.FIT_CENTER
                maxHeight=(context.resources.displayMetrics.heightPixels*.45).toInt()
            }
            try {
                val opts=BitmapFactory.Options().apply { inJustDecodeBounds=true }
                storage.resolver.openInputStream(item.uri)?.use { BitmapFactory.decodeStream(it,null,opts) }
                var sample=1
                while(maxOf(opts.outWidth,opts.outHeight)/sample>1200) sample*=2
                opts.inJustDecodeBounds=false;opts.inSampleSize=sample
                val bitmap=storage.resolver.openInputStream(item.uri)?.use { BitmapFactory.decodeStream(it,null,opts) }
                if(bitmap!=null) image.setImageBitmap(bitmap) else say("画像を表示できません")
            } catch(e: Exception) { say("画像を表示できません") }
            dialog(context,overlay) {
                setTitle(item.name ?: "画像")
                setView(image)
                setPositiveButton("削除") { _, _ -> confirm(kind,group,item) }
                setNegativeButton("戻る") { _, _ -> browse(kind,group) }
                setOnCancelListener { browse(kind,group) }
            }.setOnDismissListener { image.setImageDrawable(null) }
        }

        private fun confirm(kind: SupportImageKind, group: String?, item: DocumentFile) {
            dialog(context,overlay) {
                setTitle("認識画像を削除しますか？")
                setMessage((item.name ?: "") + "\n周回設定でこの画像を指定している場合は、設定も見直してください。同梱画像は再抽出時に復元される場合があります。")
                setNegativeButton("取消") { _, _ -> browse(kind,group) }
                setOnCancelListener { browse(kind,group) }
                setPositiveButton("削除") { _, _ ->
                    try {
                        // Resolve again inside the selected support folder; do not delete arbitrary URIs.
                        val parent=folder(kind,group)
                        val current=parent?.listFiles()?.singleOrNull { it.uri==item.uri && png(it) }
                        if(current==null || (!overlay && ScriptRunnerService.serviceStarted.value)) {
                            say("画像または実行状態が変わったため削除を中止しました")
                        } else if(current.delete()) {
                            say("削除しました")
                            // Remove an empty named group only, never a category root.
                            if(group!=null && parent!=null && parent.listFiles().isEmpty()) {
                                parent.delete()
                            }
                        } else say("削除できませんでした")
                    } catch(e: Exception) { say("削除に失敗しました") }
                    browse(kind,group)
                }
            }
        }
    }
}''')
print("v0.9.3 support recognition image manager applied.")


# v0.9.4: Suzune character skin for the portrait floating panel.
# Keep the existing Button hit areas, state machine, listeners and diagnostic text.
asset = root / "app/src/main/res/drawable-nodpi/suzune_control_strip.jpg"
asset.parent.mkdir(parents=True, exist_ok=True)
asset.write_bytes(base64.b64decode("".join((Path(__file__).resolve().parent / "suzune_control_strip.jpg.b64").read_text().split()), validate=True))
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneCharacterControls = maker.bool("suzune_character_controls", true)
    val storySkip = maker.bool("story_skip")''')
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.suzuneScreenshotButton.SwitchPreference(""", """    item {
        prefs.suzuneCharacterControls.SwitchPreference(
            title = stringResource(R.string.suzune_character_controls),
            summary = stringResource(R.string.suzune_character_controls_summary)
        )
    }
    item {
        prefs.suzuneScreenshotButton.SwitchPreference(""")
for lang in ["","-ja"]:
    ja=bool(lang)
    title="涼音ちゃん操作パネル" if ja else "Suzune character controls"
    summary="分割画面の操作ボタンを涼音ちゃんのイラストに変更。OFFで従来の記号表示に戻ります。" if ja else "Use Suzune character icons on the split-screen controls. Turn off to restore the original symbols."
    add("app/src/main/res/values"+lang+"/suzune_character_controls.xml",
        '<resources>\n<string name="suzune_character_controls">'+title+'</string>\n<string name="suzune_character_controls_summary">'+summary+'</string>\n</resources>')
replace(app+"runner/ScriptRunnerOverlay.kt", "    private var portraitPanel: android.widget.LinearLayout? = null", """    private var portraitPanel: android.widget.LinearLayout? = null
    private var portraitSkinEnabled: Boolean? = null
    private val suzuneIcons by lazy {
        android.graphics.BitmapFactory.decodeResource(service.resources,
            io.github.fate_grand_automata.R.drawable.suzune_control_strip)
    }""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        portraitPanel = null", """        portraitPanel = null
        portraitSkinEnabled = null""")
replace(app+"runner/ScriptRunnerOverlay.kt", """    private fun refreshPortraitButtons() {
        val state = uiStateHolder.uiState""", """    private fun refreshPortraitButtons() {
        val panel = portraitPanel
        if (panel != null) {
            val skin = prefsCore.suzuneCharacterControls.get()
            if (portraitSkinEnabled != skin) {
                portraitSkinEnabled = skin
                for (i in 0 until panel.childCount) {
                    (panel.getChildAt(i) as? SuzuneControlButton)?.characterSkin = skin
                }
                val dp = panel.resources.displayMetrics.density
                panel.background = android.graphics.drawable.GradientDrawable().apply {
                    setColor(if (skin) 0xF02C3147.toInt() else 0xEB20364C.toInt())
                    cornerRadius = 12 * dp
                    if (skin) setStroke(dp.roundToInt().coerceAtLeast(1), 0xFFB0C3F5.toInt())
                }
            }
        }
        val state = uiStateHolder.uiState""")
replace(app+"runner/ScriptRunnerOverlay.kt", "        fun makeButton(label: String) = android.widget.Button(owner).apply {", """        fun makeButton(label: String) = SuzuneControlButton(owner, suzuneIcons).apply {""")
replace(app+"runner/ScriptRunnerOverlay.kt", '        val drag = makeButton("↕")', '''        val drag = makeButton("↕").apply { contentDescription = "操作パネルを移動" }''')
replace(app+"runner/ScriptRunnerOverlay.kt", """            isEnabled = uiStateHolder.isPlayButtonEnabled
        }""", """            contentDescription = when (text.toString()) {
                "Ⅱ" -> "一時停止"
                "待" -> "FGO画面の復帰待ち"
                "鍵" -> "文字入力の終了待ち"
                else -> "開始・再開"
            }
            isEnabled = uiStateHolder.isPlayButtonEnabled
        }""")
add(app+"runner/SuzuneControlButton.kt", '''package io.github.fate_grand_automata.runner

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Rect
import android.graphics.RectF
import android.widget.Button

/** Draw only presentation; actual clicks, enabled state and long presses remain Button behavior. */
class SuzuneControlButton(context: Context, private val icons: Bitmap?) : Button(context) {
    var characterSkin = true
        set(value) {
            if (field != value) { field = value; invalidate() }
        }

    private val brush = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val source = Rect()
    private val destination = RectF()
    private val badge = RectF()

    override fun onDraw(canvas: Canvas) {
        val sheet = icons
        val symbol = text.toString()
        val tile = when (symbol) {
            "↕", "▶" -> 0
            "Ⅱ", "待", "鍵" -> 1
            "■", "全停止" -> 2
            "📷" -> 3
            else -> -1
        }
        if (!characterSkin || sheet == null || sheet.width != 256 || sheet.height != 64 ||
            tile < 0 || width <= 0 || height <= 0) {
            super.onDraw(canvas)
            return
        }

        // Draw the static icon with a small recognizable action badge.
        // No animations, decoding, or per-frame bitmap allocations.
        val scale = minOf(width.toFloat(), height.toFloat())
        val pad = 1.5f * resources.displayMetrics.density
        val side = (scale - 2 * pad).coerceAtLeast(1f)
        val left = (width - side) / 2f
        val top = (height - side) / 2f
        source.set(tile * 64, 0, (tile + 1) * 64, 64)
        destination.set(left, top, left + side, top + side)
        brush.alpha = if (isEnabled) (if (isPressed) 185 else 255) else 100
        canvas.drawBitmap(sheet, source, destination, brush)

        val mark = if (symbol == "全停止") "全" else symbol
        val badgeSize = side * .38f
        badge.set(destination.right-badgeSize, destination.bottom-badgeSize,
            destination.right, destination.bottom)
        brush.color = if (symbol == "全停止" || symbol == "■") 0xFF993C4D.toInt() else 0xFF263D69.toInt()
        brush.alpha = if (isEnabled) 242 else 130
        canvas.drawRoundRect(badge, badgeSize*.22f,badgeSize*.22f,brush)
        brush.color = 0xFFFFFFFF.toInt()
        brush.alpha = if (isEnabled) 255 else 155
        brush.textAlign = Paint.Align.CENTER
        brush.textSize = badgeSize*.72f
        brush.typeface = android.graphics.Typeface.DEFAULT_BOLD
        val fm = brush.fontMetrics
        canvas.drawText(mark,badge.centerX(),badge.centerY()-(fm.ascent+fm.descent)/2,brush)
    }
}''')
print("v0.9.4 Suzune character controls applied.")


# v0.9.5: one verified retry for the existing Attack action after focus restoration.
# No extra card/skill clicks, no focus request, no new automation worker.
battle_module = scripts+"modules/Battle.kt"
replace(battle_module, "    private val autoChooseTarget: AutoChooseTarget", """    private val autoChooseTarget: AutoChooseTarget,
    private val storyExtras: io.github.fate_grand_automata.scripts.IStoryExtras""")
replace(battle_module, """    fun clickAttack(): List<ParsedCard> {
        locations.battle.attackClick.click()

        // Wait for Attack button to disappear
        locations.battle.screenCheckRegion.waitVanish(images[Images.BattleScreen], 5.seconds)

        prefs.waitBeforeCards.wait()

        return card.readCommandCards()
    }""", """    fun clickAttack(): List<ParsedCard> {
        val check = locations.battle.screenCheckRegion
        val template = images[Images.BattleScreen]
        // Only arm this retry when a real split-pane focus loss is observed.
        val unfocused = prefs.suzuneFocusRetry && storyExtras.inputFocusStatus() == false
        val original = if (unfocused) useSameSnapIn { check.find(template) } else null

        locations.battle.attackClick.click()

        if (original != null) {
            // Use two independently refreshed battle-screen matches. Do not
            // retry once command cards have started appearing.
            fun unchangedAttack(): Boolean = useSameSnapIn {
                val current = check.find(template) ?: return@useSameSnapIn false
                val same = kotlin.math.abs(current.region.center.x - original.region.center.x) <= 12 &&
                    kotlin.math.abs(current.region.center.y - original.region.center.y) <= 12 &&
                    current.region.width == original.region.width &&
                    current.region.height == original.region.height
                if (!same) return@useSameSnapIn false
                val cardTypes = listOf(images[Images.Buster], images[Images.Arts], images[Images.Quick])
                val visibleCards = io.github.fate_grand_automata.scripts.models.CommandCard.Face.list.count {
                    cardTypes in locations.attack.typeRegion(it)
                }
                visibleCards < 2
            }
            0.30.seconds.wait(false)
            if (storyExtras.inputFocusStatus() == true && unchangedAttack()) {
                0.15.seconds.wait(false)
                if (storyExtras.inputFocusStatus() == true && unchangedAttack()) {
                    locations.battle.attackClick.click()
                }
            }
        }

        // Preserve the original normal transition and configured card wait.
        val vanished = check.waitVanish(template, 5.seconds)
        if (original != null && !vanished && useSameSnapIn { check.find(template) != null }) {
            // Never interpret the still-visible skill screen as command cards.
            throw IllegalStateException("Attack画面への遷移を確認できませんでした。FGO画面を確認して再開してください。")
        }
        prefs.waitBeforeCards.wait()
        return card.readCommandCards()
    }""")
for lang in ["","-ja"]:
    res = "app/src/main/res/values"+lang+"/suzune_story_addons.xml"
    old = "開始確認・NEXT・認識済み通知・編成・選択肢。画面が変わっていない場合に早めに1回再試行。" if lang else "Story confirmations, NEXT, recognized notices, formation dialogs and choices. One early retry if the recognized screen remains unchanged."
    new = "開始確認・NEXT・認識済み通知・編成・選択肢・Attackボタン。フォーカス復帰後、画面が変わっていない場合だけ1回再試行。" if lang else "Story confirmations, NEXT, recognized notices, formation dialogs, choices and Attack. One verified retry after focus restoration if the recognized screen remains unchanged."
    replace(res,old,new)
print("v0.9.5 verified Attack retry applied.")


# v0.9.6: local favorite quest route editor. Registration only, no playback.
replace(app+"ui/main/MainScreen.kt", """                        languagePref.ListPreference(""", """                        val routeContext = LocalContext.current
                        Preference(
                            title = "お気に入りクエスト",
                            summary = "クエストへの移動手順・認識画像を登録・編集",
                            onClick = {
                                routeContext.startActivity(android.content.Intent(routeContext,
                                    io.github.fate_grand_automata.ui.quest_routes.QuestRoutesActivity::class.java))
                            }
                        )
                        HorizontalDivider()

                        languagePref.ListPreference(""")
replace("app/src/main/AndroidManifest.xml", '        <activity android:name=".accessibility.GameScreenshotGallery"', '''        <activity android:name=".ui.quest_routes.QuestRoutesActivity"
            android:exported="false"
            android:theme="@android:style/Theme.Material.NoActionBar"
            android:resizeableActivity="true" />
        <activity android:name=".accessibility.GameScreenshotGallery"''')
add(app+"ui/quest_routes/QuestRoutesActivity.kt", r'''package io.github.fate_grand_automata.ui.quest_routes

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Matrix
import android.net.Uri
import android.os.Bundle
import android.util.AtomicFile
import android.view.MotionEvent
import android.view.ViewGroup
import android.widget.*
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.UUID

/** Local, user-edited route definitions. No gestures or automatic playback in this version. */
class QuestRoutesActivity : Activity() {
    private val directory by lazy { File(filesDir, "quest-routes").apply { mkdirs() } }
    private val index by lazy { AtomicFile(File(directory, "routes.json")) }
    private val images by lazy { File(directory, "images").apply { mkdirs() } }
    private var routes = JSONArray()
    private var selected: String? = null
    private var pendingRoute: String? = null
    private var pendingStep: String? = null
    private lateinit var panel: LinearLayout
    private var loadFailed = false

    private fun id() = UUID.randomUUID().toString()
    private fun imageFile(name: String): File {
        require(Regex("[0-9a-f-]{36}[.]png").matches(name))
        return File(images,name)
    }
    private fun items(array: JSONArray): List<JSONObject> =
        (0 until array.length()).mapNotNull { array.optJSONObject(it) }
    private fun route(id: String?) = items(routes).firstOrNull { it.optString("id") == id }
    private fun steps(r: JSONObject) = r.getJSONArray("steps")
    private fun step(r: JSONObject, id: String?) = items(steps(r)).firstOrNull { it.optString("id") == id }
    private fun say(s: String) = Toast.makeText(this,s,Toast.LENGTH_SHORT).show()
    private fun dp(n: Int) = (n * resources.displayMetrics.density + .5f).toInt()

    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        selected=state?.getString("route")
        pendingRoute=state?.getString("pendingRoute")
        pendingStep=state?.getString("pendingStep")
        try {
            routes=try { JSONArray(index.readFully().toString(Charsets.UTF_8)) }
            catch(e: java.io.FileNotFoundException) {
                if(index.baseFile.exists()) throw e
                JSONArray()
            }
        } catch(e: Exception) {
            loadFailed=true
            say("登録データを読み込めません。上書きは行いません")
        }
        render()
    }
    override fun onSaveInstanceState(out: Bundle) {
        super.onSaveInstanceState(out)
        out.putString("route",selected)
        out.putString("pendingRoute",pendingRoute)
        out.putString("pendingStep",pendingStep)
    }

    private fun persist() {
        check(!loadFailed)
        val stream=index.startWrite()
        try {
            stream.write(routes.toString().toByteArray(Charsets.UTF_8))
            index.finishWrite(stream)
        } catch(e: Exception) {
            index.failWrite(stream)
            throw e
        }
    }
    private fun change(action: () -> Unit): Boolean {
        if(loadFailed) return false
        val old=routes.toString()
        return try {
            action()
            persist()
            true
        } catch(e: Exception) {
            routes=JSONArray(old)
            say("保存に失敗しました")
            false
        }
    }
    private fun title(s: String) {
        panel.addView(TextView(this).apply { text=s;textSize=22f;setPadding(0,dp(8),0,dp(8)) })
    }
    private fun note(s: String) {
        panel.addView(TextView(this).apply { text=s;textSize=14f;setPadding(0,dp(4),0,dp(8)) })
    }
    private fun button(text: String, parent: LinearLayout=panel, action: () -> Unit): Button =
        Button(this).apply {
            this.text=text
            setOnClickListener { action() }
            if(parent.orientation==LinearLayout.HORIZONTAL)
                parent.addView(this,LinearLayout.LayoutParams(0,-2,1f))
            else parent.addView(this,LinearLayout.LayoutParams(-1,-2))
        }
    private fun row(): LinearLayout=LinearLayout(this).also { panel.addView(it) }
    private fun divider() {
        panel.addView(android.view.View(this).apply { setBackgroundColor(0xFF555A65.toInt()) },
            LinearLayout.LayoutParams(-1,dp(1)).apply { topMargin=dp(8);bottomMargin=dp(8) })
    }
    private fun ask(label: String, initial: String="", action: (String)->Unit) {
        val input=EditText(this).apply { setSingleLine(true);setText(initial) }
        AlertDialog.Builder(this).setTitle(label).setView(input)
            .setNegativeButton("取消",null).setPositiveButton("保存") { _,_ ->
                val value=input.text.toString().trim().take(100)
                if(value.isNotEmpty()) action(value) else say("名前を入力してください")
            }.show()
    }
    private fun confirm(label: String, action: ()->Unit) {
        AlertDialog.Builder(this).setTitle(label).setMessage("登録データのみを削除します。元の写真は残ります。")
            .setNegativeButton("取消",null).setPositiveButton("削除") { _,_->action() }.show()
    }
    private fun render() {
        panel=LinearLayout(this).apply { orientation=LinearLayout.VERTICAL;setPadding(dp(14),dp(12),dp(14),dp(20)) }
        setContentView(ScrollView(this).apply { addView(panel) })
        if(loadFailed) {
            title("登録データの読み込みエラー")
            button("閉じる"){finish()}
            return
        }
        val r=route(selected)
        if(r==null) {
            selected=null
            title("★ お気に入りクエスト")
            note("移動経路の登録・編集（自動移動は未対応）\nFGOだけを撮影したスクショを登録してください。")
            button("＋ 新しいクエスト"){ask("クエスト名"){name->
                val key=id()
                if(change { routes.put(JSONObject().put("id",key).put("name",name).put("steps",JSONArray())) })
                    selected=key
                render()
            }}
            for(q in items(routes)) {
                val key=q.getString("id")
                button(q.getString("name")+"  ("+steps(q).length()+"手順)"){selected=key;render()}
            }
            if(routes.length()==0) note("登録済みのクエストはありません")
            button("閉じる"){finish()}
            return
        }
        title(r.getString("name"))
        button("‹ 一覧へ"){selected=null;render()}
        button("クエスト名を編集"){ask("クエスト名",r.getString("name")){name->
            change { r.put("name",name) };render()
        }}
        note("手順は上から順番に保存されます。画像を登録し、画像上のタップ位置を指定できます。")
        val array=steps(r)
        for((i,s) in items(array).withIndex()) {
            divider()
            val key=s.getString("id")
            val file=s.optString("image","")
            val ready=file.isNotEmpty() && s.has("x") && s.has("y")
            note((i+1).toString()+". "+s.getString("name")+
                if(ready) "　[登録済み]" else "　[未設定]")
            if(file.isNotEmpty()) {
                try {
                    val bmp=BitmapFactory.decodeFile(imageFile(file).absolutePath)
                    if(bmp!=null) {
                        panel.addView(ImageView(this).apply {
                            setImageBitmap(bmp);scaleType=ImageView.ScaleType.FIT_CENTER
                            setOnClickListener { targetEditor(r,s) }
                        },LinearLayout.LayoutParams(-1,dp(112)))
                    }
                } catch(e:Exception) { note("画像を読み込めません") }
            }
            button(if(file.isEmpty()) "認識画像を登録" else "画像を差し替え") {
                pendingRoute=r.getString("id");pendingStep=key
                try {
                    startActivityForResult(Intent(Intent.ACTION_OPEN_DOCUMENT).apply {
                        type="image/*";addCategory(Intent.CATEGORY_OPENABLE)
                    },91)
                } catch(e:Exception) { say("画像選択を開けません") }
            }
            if(file.isNotEmpty()) button("タップ位置を指定・確認"){targetEditor(r,s)}
            val edit=row()
            button("名前",edit){ask("手順名",s.getString("name")){name->change{s.put("name",name)};render()}}
            button("↑",edit){move(r,i,i-1)}.isEnabled=i>0
            button("↓",edit){move(r,i,i+1)}.isEnabled=i<array.length()-1
            button("削除",edit){confirm("この手順を削除しますか？"){
                if(change{array.remove(i)}) deleteUnused(file)
                render()
            }}
        }
        divider()
        button("＋ 手順を追加"){ask("手順名（例：イベントバナー）"){name->
            change{steps(r).put(JSONObject().put("id",id()).put("name",name))};render()
        }}
        button("クエストを削除"){confirm("クエストを削除しますか？"){
            val files=items(steps(r)).map{it.optString("image")}
            val position=items(routes).indexOfFirst{it.optString("id")==selected}
            if(position>=0 && change{routes.remove(position)}) {
                selected=null
                files.forEach{deleteUnused(it)}
            }
            render()
        }}
    }

    private fun move(r:JSONObject, from:Int,to:Int) {
        val a=steps(r)
        if(to !in 0 until a.length()) return
        change {
            val one=a.getJSONObject(from)
            val two=a.getJSONObject(to)
            a.put(from,two);a.put(to,one)
        }
        render()
    }
    private fun deleteUnused(name:String) {
        if(name.isBlank()) return
        if(items(routes).any { q -> items(steps(q)).any{it.optString("image")==name} }) return
        runCatching{imageFile(name).delete()}
    }

    @Deprecated("Uses system document picker")
    override fun onActivityResult(requestCode:Int,resultCode:Int,data:Intent?) {
        super.onActivityResult(requestCode,resultCode,data)
        if(requestCode!=91) return
        val r=route(pendingRoute)
        val s=r?.let{step(it,pendingStep)}
        pendingRoute=null;pendingStep=null
        val uri=data?.data
        if(resultCode!=RESULT_OK || uri==null || r==null || s==null) return
        val newName=id()+".png"
        val previous=s.optString("image")
        try {
            importImage(uri,imageFile(newName))
            if(change {
                s.put("image",newName)
                s.remove("x");s.remove("y")
            }) {
                deleteUnused(previous)
                selected=r.getString("id")
                render()
                targetEditor(r,s)
            } else deleteUnused(newName)
        } catch(e:Exception) {
            deleteUnused(newName)
            say("画像の読み込みに失敗しました")
        }
    }

    private fun importImage(uri:Uri,dest:File) {
        val opts=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        checkNotNull(contentResolver.openInputStream(uri)).use{BitmapFactory.decodeStream(it,null,opts)}
        require(opts.outWidth>0 && opts.outHeight>0)
        var sample=1
        while(maxOf(opts.outWidth,opts.outHeight)/sample>1600) sample*=2
        opts.inJustDecodeBounds=false;opts.inSampleSize=sample
        val bmp=checkNotNull(checkNotNull(contentResolver.openInputStream(uri)).use{
            BitmapFactory.decodeStream(it,null,opts)
        })
        val atomic=AtomicFile(dest)
        try {
            val output=atomic.startWrite()
            try {
                check(bmp.compress(Bitmap.CompressFormat.PNG,100,output))
                atomic.finishWrite(output)
            } catch(e:Exception) {atomic.failWrite(output);throw e}
        } finally {bmp.recycle()}
    }

    private fun targetEditor(r:JSONObject,s:JSONObject) {
        val bitmap=try { checkNotNull(BitmapFactory.decodeFile(imageFile(s.getString("image")).absolutePath)) }
        catch(e:Exception) {say("画像を読み込めません");return}
        var x=s.optDouble("x",Double.NaN)
        var y=s.optDouble("y",Double.NaN)
        val box=LinearLayout(this).apply{orientation=LinearLayout.VERTICAL;setPadding(dp(8),0,dp(8),0)}
        val readout=TextView(this)
        val marker=object:ImageView(this) {
            private val paint=Paint(Paint.ANTI_ALIAS_FLAG).apply{color=Color.RED;strokeWidth=dp(2).toFloat();style=Paint.Style.STROKE}
            override fun onDraw(canvas:Canvas) {
                super.onDraw(canvas)
                if(x.isFinite()&&y.isFinite()) {
                    val p=floatArrayOf((x*bitmap.width).toFloat(),(y*bitmap.height).toFloat())
                    imageMatrix.mapPoints(p)
                    canvas.drawCircle(p[0],p[1],dp(11).toFloat(),paint)
                }
            }
            override fun onTouchEvent(event:MotionEvent):Boolean {
                if(event.actionMasked==MotionEvent.ACTION_DOWN) return true
                if(event.actionMasked==MotionEvent.ACTION_UP) {
                    val inverse=Matrix()
                    if(imageMatrix.invert(inverse)) {
                        val p=floatArrayOf(event.x,event.y)
                        inverse.mapPoints(p)
                        if(p[0]>=0 && p[1]>=0 && p[0]<bitmap.width && p[1]<bitmap.height) {
                            x=p[0].toDouble()/bitmap.width;y=p[1].toDouble()/bitmap.height
                            readout.text="指定位置: "+(x*100).toInt()+"%, "+(y*100).toInt()+"%"
                            invalidate()
                        }
                    }
                    performClick();return true
                }
                return true
            }
            override fun performClick():Boolean {super.performClick();return true}
        }
        marker.scaleType=ImageView.ScaleType.FIT_CENTER
        marker.setImageBitmap(bitmap)
        box.addView(marker,LinearLayout.LayoutParams(-1,dp(230)))
        readout.text=if(x.isFinite()&&y.isFinite()) "指定位置: "+(x*100).toInt()+"%, "+(y*100).toInt()+"%"
            else "画像上で実際に押したい場所をタップしてください"
        box.addView(readout)
        val dialog=AlertDialog.Builder(this).setTitle(s.getString("name")).setView(box)
            .setNegativeButton("取消",null).setPositiveButton("保存",null).create()
        dialog.setOnDismissListener{marker.setImageDrawable(null);bitmap.recycle()}
        dialog.show()
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener {
            if(!x.isFinite()||!y.isFinite()) {say("位置を指定してください");return@setOnClickListener}
            if(change{s.put("x",x);s.put("y",y)}) {dialog.dismiss();render()}
        }
    }
}''')
print("v0.9.6 favorite quest route registration applied.")


# v0.9.7: opt-in OS app sharing for portrait split. Keep system privacy
# protections and the standard consent picker; never fall back to display capture.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneAppOnlyProjection = maker.bool("suzune_app_only_projection", false)
    val storySkip = maker.bool("story_skip")''')
replace(app+"ui/more/AdvancedGroup.kt", """        prefs.suzuneCharacterControls.SwitchPreference(""", """        val runnerActive by io.github.fate_grand_automata.runner.ScriptRunnerService.serviceStarted
        prefs.suzuneAppOnlyProjection.SwitchPreference(
            title = "FGO単体キャプチャ（試験版）",
            summary = "Android 14以降。サービス停止中に変更し、縦分割画面で開始時にFGOだけを選択してください。通知保護はOSの設定に従います。",
            enabled = android.os.Build.VERSION.SDK_INT >= 34 && !runnerActive
        )
        prefs.suzuneCharacterControls.SwitchPreference(""")
replace(app+"ui/StartMediaProjection.kt", "class StartMediaProjection : ActivityResultContract<Unit, Intent?>() {", """class StartMediaProjection(private val appOnly: () -> Boolean = { false }) : ActivityResultContract<Unit, Intent?>() {""")
replace(app+"ui/StartMediaProjection.kt", "        return if (android.os.Build.VERSION.SDK_INT >= 34)", """        if (android.os.Build.VERSION.SDK_INT >= 34 && appOnly())
            return mediaProjectionManager.createScreenCaptureIntent(
                android.media.projection.MediaProjectionConfig.createConfigForUserChoice())
        return if (android.os.Build.VERSION.SDK_INT >= 34)""")
replace(app+"ui/main/MainScreen.kt", "rememberLauncherForActivityResult(StartMediaProjection())", "rememberLauncherForActivityResult(StartMediaProjection { vm.prefsCore.suzuneAppOnlyProjection.get() })")
replace(app+"runner/ScreenshotServiceHolder.kt", "        screenshotService = try {\n            if (split)", """        screenshotService = try {
            val appOnly = prefsCore.suzuneAppOnlyProjection.get() && Build.VERSION.SDK_INT >= 34
            if (appOnly) {
                check(native && prefs.wantsMediaProjectionToken) {
                    "FGO単体キャプチャは縦分割画面・画面共有方式で使用してください"
                }
            }
            if (split)""")
replace(app+"runner/ScreenshotServiceHolder.kt", "                        nativeScreen = native", """                        nativeScreen = native,
                        appOnly = appOnly""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "    override val nativeScreen: Boolean = false\n", """    override val nativeScreen: Boolean = false,
    private val appOnly: Boolean = false
""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """    private val splitPattern = DroidCvPattern()
    private val mediaProjectionCallback = object : MediaProjection.Callback() {""", """    private val splitPattern = DroidCvPattern()
    @Volatile private var capturedSize: Size? = null
    @Volatile private var capturedVisible: Boolean? = null
    private val mediaProjectionCallback = object : MediaProjection.Callback() {
        override fun onCapturedContentResize(width: Int, height: Int) {
            if (appOnly && width > 0 && height > 0) capturedSize = Size(width, height)
        }
        override fun onCapturedContentVisibilityChanged(isVisible: Boolean) {
            if (appOnly) capturedVisible = isVisible
        }""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", "        if (!nativeScreen || !split.active) return captureOnce()", """        if (appOnly) {
            check(split.active) { "FGO単体キャプチャは縦分割画面のFGOに紐づけて開始してください" }
            val deadline = android.os.SystemClock.uptimeMillis() + 3000L
            while (capturedSize == null && !closed.get() &&
                android.os.SystemClock.uptimeMillis() < deadline) {
                split.exitManager?.checkExitRequested()
                check(android.os.Looper.myLooper() != android.os.Looper.getMainLooper()) {
                    "FGOの共有サイズを確認できません"
                }
                Thread.sleep(25)
            }
            check(capturedSize != null && !closed.get()) {
                "FGOの共有サイズを確認できません。共有開始時にFGOだけを選択してください"
            }
        }
        if (!nativeScreen || !split.active) return captureOnce()""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """            val pane = io.github.lib_automata.Region(r.left, r.top, r.width(), r.height())""", """            if (appOnly) {
                check(capturedVisible != false && capturedSize == Size(r.width(), r.height()) &&
                    frame.width == r.width() && frame.height == r.height()) {
                    "共有中のアプリのサイズまたは表示状態がFGOと一致しません。FGOだけを選び直してください"
                }
                frame.resize(splitPattern, Size(target.height, target.width))
                return@synchronized splitPattern
            }
            val pane = io.github.lib_automata.Region(r.left, r.top, r.width(), r.height())""")
replace(app+"imaging/MediaProjectionScreenshotService.kt", """        val size = Size(m.widthPixels, m.heightPixels)
        if (size == imageSize) return""", """        val size = if (appOnly) {
            val target = io.github.fate_grand_automata.accessibility.SplitTarget.validate()
            val expected = Size(target.rect.width(), target.rect.height())
            check(capturedVisible != false && capturedSize == expected) {
                "FGOだけを共有してください。画面サイズが一致しない場合は停止します"
            }
            expected
        } else Size(m.widthPixels, m.heightPixels)
        if (size == imageSize) return""")
print("v0.9.7 optional Android single-app projection applied.")

# v0.9.7 restart hotfix: serialize startup and retain the old run's binding
# until its exit cleanup completes. Never blindly replay a failed game action.
replace(app+"runner/ScriptManager.kt", """        private set

    /**""", """        private set

    val canStartScript: Boolean
        get() = scriptState is ScriptState.Stopped && uiStateHolder.isPlayButtonEnabled

    /**""")
replace(app+"runner/ScriptRunnerOverlay.kt", "                if (scriptManager.scriptState is ScriptState.Stopped) {", "                if (scriptManager.canStartScript) {")
replace(app+"runner/ScriptManager.kt", """        if (scriptState !is ScriptState.Stopped) {
            return
        }

        if (!isGameServerKnown)""", """        if (!canStartScript) {
            return
        }

        if (!isGameServerKnown)""")
replace(app+"runner/ScriptManager.kt", """        scriptState = ScriptState.Stopped
        io.github.fate_grand_automata.accessibility.SplitTarget.clear()
        delay(250.milliseconds)""", """        io.github.fate_grand_automata.accessibility.SplitTarget.clear()
        delay(250.milliseconds)
        scriptState = ScriptState.Stopped""")
replace(app+"runner/ScriptManager.kt", """            uiStateHolder.isPlayButtonEnabled = true
            launcherResponseHandler.handle(resp)""", """            launcherResponseHandler.handle(resp)""")
replace(app+"runner/ScriptManager.kt", """                    uiStateHolder.isPlayButtonEnabled = true
                    composeView.close()""", """                    composeView.close()""")
replace(app+"runner/ScriptManager.kt", """                releaseOcrService()
            }
        }
    }

    fun stopScript()""", """                releaseOcrService()
            }
            uiStateHolder.isPlayButtonEnabled = true
        }
    }

    fun stopScript()""")
replace(app+"runner/ScriptManager.kt", """                val msg = e.displayMessage(context)""", """                val msg = e.displayMessage(context) + "\\n" + e.javaClass.name +
                    ": " + (e.message ?: "詳細メッセージなし")""")
replace(app+"runner/ScriptManager.kt", """                messageBox.show(msg, e.messageAndStackTrace, e)""", """                Timber.e(e, "Unexpected script exit")
                messageBox.show(msg, e.javaClass.name + ": " +
                    (e.message ?: "詳細メッセージなし") + "\\n" +
                    e.stackTraceToString(), e)""")
print("Restart hotfix: serialized start and explicit exception diagnostics applied.")

# Experimental JP blue-apple quantity confirmation (portrait split).
# Recognition is deliberately fail-closed: do not guess at a consumable amount.
story_template("suzune_refill_title.png",128,34,"eNrVVVGq4zAMXCjseQICQ89jEAh6m4LBEHi3KRgMOU8h4J2R7SR97LIf+7Xm9bVxMtZopFFULyuKCL9lrnD5Pa5jsCiWo1+ft4PD1fHRr/y48In309ckVlPsqOsdCTlFhpC15ow/3I3hwg8bGtaW8Cm4NJW+vZYY8GAMW+FWDF+t5rJWRrnXWrKvtbYXzvvaY6g792oSxUO1bnvH37c9OR7fJIqvhXsIrJZsdfz2An1sZPJDbITKkCOCv0381/5kdgTgrHjzDG+2FQGfp6x4LERl/mEtOpUOtrUTj+1HQ2LbO/7wRfwSmGun38XK6ZTPM8TJwPMc8nF81xCXL4RHNkg6Z9tqCgoNZKgroeatoIgTTx2ewMtjh0YlGk63rPVlFYmgSMCT6MTfiyLgiVft8ZlHxk/iFUmmUCvlJR7Z6CixWBEHfueP+Ch5jeQvt5X1o+YQOygqfNC3JGs78XHqRzw+KK/Xv0T0RCI54KnWwFPKBym6/jevX0H9e/wD7yJCJlaR+Ev68Mb21hGf5fT+cbyCtvPnPxQSACf5Dc/ulN6/uW6gLzM+8Y31b7RPQ0Va/cAv97I4Kcfv7GuytDN/6L8EtFhQNFrJbHG9nfHNi9p7vBXvL6EniI9TP6X9oMyehv9Pf6KTDbeL9PyD2z/ahT/xLD+SYgc7gXCEB19wbu9Df58l99E/9R3v3t3Ec2NFR6L94+hfeVQ3OS149N/Aw6+YEUL+wvo5fS+1eqCOp1qAtrT8/MCzpeHW6KUb/q8T3zrK8QslAbXl53bYgvG7/xf49xWIp+ezsTrAt5LUPbO+3MT2G/wYkTbmD6dvt7pqbQ26Cas3Tf523174J029QK3Ht7Tc1uYjVDMOaG/Moh7ePffs86fjrfcCVx14VNbQnDunIHsRGgDfFYto9Jd84PdsPq1sxoczYGDgdu8fS+6+YWTx94hOV3b9+4K0xKP0laN3RaY630OzDcbG0Zbgkycebx5QB5Xibx/Oi/G20z+veJ51eeGFv+KOdT4VJ2y2bNB/Wqb///oFZLzn/Q==")
story_template("suzune_refill_blue.png",148,31,"eNqNVgGK3DAM3CcVDIH8phAQCPKbBYNBsL8JGAR+z4LBnZG9uZZeoYG7bOxoNJJGctx94Oo5aYsfntXva/RYxBX3e736XPWPWWx2r8WLiBQr1kbNYl7mZY1IARlearkvg0/vVST8tomERy7khJuNrEWJG4utwwBPasTqx7Y25NBGWJpNXEL1S7Big/hZWz476MV2FfgCR15gC5dWSxD25+6xbj1PHi2QlHsjqItd58ib0/50eRGI22SL4BrAsKTt2l2WGUmpBVIFF74gmXcmrSDU9AMvv+Ay+IEBUlj8+rGjOFu7NsC6MUdg6REeo5Njs5WnCL71wlS4gEMkjds6qhLJP0iekbYybZVVH9cMmLfNs9VEpFKywhL5P5IKbKuwxoiOMQRS//l47Dk9HnCgow8iffKEUBCeRDBMowApo0ylHKgDA2cc/AtOz7RZl5TMKzi1zrDAsF8HOIU+sjBPj50VVnAb2bKF6sDpHMFpR2FDSO7WKkoPpFXliI4BnojfgJR2yj2fl/ZMOogVXCNP6cXa2UKCawodSHiD+WcRUPOkFQwZoAbkWYmEza6G2iWsHsj4jsRFKAd8ovKwX5xu8UYlvNpCqlaZIoDhP/QERCQUSKMSYyJ9OjXKP2GQMeWrToFPJPDt1BX+FynYQsZLPfbxFhV99ahTtCaUqaV+2oPGZDORhKZAygtp+s9HgjLamyVvs6stkCjdSnkjBrQdX/1CIifvMCCSkjW2o8TQ3UaTWa85g4iEuFJCQsBJ0Ul/Ijkao7z6IbPt58whatpekadNFxLusdk6HS4BloXEaQXFYFO2GFlzTGUODMFqYSPn8g0SHiqN66zdxQAwtWLqxAAbMdA0Whu4YTrnXUS31LmQ5FYBGszeLN3JbkL/xXBBRFrX1JqNZTdSvpHO7teXMhnWm+37AjOkEyOt0zEaAGEddAsRqX3lKTPaqB0MLiQeJWe3GPoBLR3d1mJokiz1zWSir2GYv2oXSL+pYM6CtLGDEU3hOIBJe9Ny9+f2GswAl9BZjaPPPkgMeqlAnRoHMno1QqyhlzxnBOPDPA6ipE//SDpWFlJZGRd/niOmCkYlgXlaEAiB0BgPoMVSEZ+OKJOBAwnTaSKFJPjriTePjUgQkXDmhF7mRAYEkkmtSQ4gCorJ5FiJ2hU+CNFiMvDAK2TF/SkRdaYGC2hSUqSegtVSl/PkjDDXuRX6M9rYNeUSJz1c41yfnsvMjAUAnluYzKOe6geez1aIrwE2N5vmc+LPbwfe5ss45PFtsPbv054g62D/fCx0vz8q/rr6jfv9/n9f/Z/2vwABjNoD")
story_template("suzune_refill_ok.png",82,30,"eNplVIHG9DAQDOF7nrCE8j/MEULo25QQ8jzHEvpCIf/sps1d3XLX3nayuzM719F6dja1NviFS8fN6IF8ICJjbCSJfSBafwNYSsvO+MKlNgFqODOvdh99tLNzsCXHGJBHoQ2Zl6G4Avk0WkO6Hb4eWsDi46sAt7YCndLZZKjG6aroYzB/Cvw3VvAFzCDCOdWmnI4LuI1+V7yBB6WT447ES4FX6/OUuRq+V0Vjd6YKYFgVA/ivkBm1MrL5AcT8ZGkFtKg6wwFZ5ZbdAgJJU3C5+HLTh2gfoJzpHGdPDzlKuXUKMab2AF50H3LiN06lWWArwdh05U8AdSVf2lMMpCuMZKyWlJ0L8IFrBwCyPVmhVY4dZ+sPkIMv0Uch6WGCJEBIkXTGsrgosHLhwxgqXIt0FqBUlIOxfkbUDtl8GHfRk9WP7mbHOdxA69dMIhOLLT96ywrrfEZgcJkmTOD2oDK3Js8i7V+nVcfevxysU4jLstuWB/2PPOpDwf/Vt5vF9Y+mwPMbGXQUjK8ebRcx8j9Agcx98b1q9WhyT1NMD2btipailXg4G3JzMyWX5dyq9lYSIhZeCZWxUt0M3gaq3ynrgsemaYKR5jo1NnWHPMMr5YAX6FrKpKunGL6boc3GdBml+tHq7fz0wA3cQf4/aK2BpA==")
story_template("suzune_refill_plus.png",50,66,"eNqdlO0JxCAMhocSXEgIZKFAoAsVhC500NO2akziQS//6uObbwtwGzKBb0sAvAK4JMxLCb2VwA/JS2f4I/6S4Coz5gWpgJaaP4qZSAohupmF0MkUJlUQuoSEIIIrCbUbaUThAbbMDcg2T4DEZigFLAG8BvicphAr6JXIdtxAo2Jb3h/5PDfOOV/zG4FSuXzmZrsAeJzD9klxFMXx0YonSDlj9121dJ3KKQV7P10gek+luILoPYgK3OVuLTG7LUDtjAQEYkm8GFdPB8CmQAWAhB82vblGUpeSzeOsGbH5Swz/CtznZP5rIiF2BPZPhKIACabKLNCTeq73bw3IzJZV65h8QQf6vAHtqK0JG8EN2AomMLXtCxvs3tc=")
replace(scripts+"Images.kt", '    Cancel("cancel.png")', '''    SuzuneRefillTitle("suzune_refill_title.png"),
    SuzuneRefillBlue("suzune_refill_blue.png"),
    SuzuneRefillOk("suzune_refill_ok.png"),
    SuzuneRefillPlus("suzune_refill_plus.png"),
    Cancel("cancel.png")''')
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneFruitBatch = maker.int("suzune_fruit_batch", 0)
    val storySkip = maker.bool("story_skip")''')
replace("prefs/src/main/java/io/github/fate_grand_automata/prefs/Preferences.kt", "    override val storySkip by prefs.storySkip", """    override val suzuneFruitBatch by prefs.suzuneFruitBatch
    override val storySkip by prefs.storySkip""")
replace(scripts+"prefs/IPreferences.kt", "    val storySkip: Boolean", """    val suzuneFruitBatch: Int get() = 0
    val storySkip: Boolean""")
replace(app+"ui/more/BattleGroup.kt", """    item {
        prefs.storySkip.SwitchPreference(""", """    item {
        prefs.suzuneFruitBatch.SingleSelectChipPreference(
            title = "青銅の果実：1回の使用数（縦分割・試験版）",
            entries = (0..5).associateWith { if (it == 0) "標準" else it.toString() + "個" }
        )
    }

    item {
        prefs.storySkip.SwitchPreference(""")
refill_path = scripts+"modules/Refill.kt"
replace(refill_path, "import javax.inject.Inject", """import javax.inject.Inject
import io.github.fate_grand_automata.scripts.enums.GameServer
import io.github.fate_grand_automata.scripts.enums.RefillResourceEnum
import io.github.lib_automata.Region""")
replace(refill_path, "    private fun refillOnce() {", r'''    private fun batchEnabled(): Boolean =
        prefs.gameServer is GameServer.Jp &&
            prefs.suzuneFruitBatch in 1..5 &&
            prefs.selectedServerConfigPref.selectedApple == RefillResourceEnum.Bronze &&
            prefs.selectedServerConfigPref.resources == listOf(RefillResourceEnum.Bronze)

    private fun titleRegion() = with(locations) { Region(-100, 0, 750, 300).xFromCenter() }

    fun isSuzuneFruitConfirm() = batchEnabled() &&
        titleRegion().exists(images[Images.SuzuneRefillTitle], similarity = 0.83)

    private data class FruitDialog(val amount: Int, val ok: Region, val plus: Region?)

    private fun readFruitDialog(): FruitDialog? = useSameSnapIn {
        val title = titleRegion().find(images[Images.SuzuneRefillTitle], similarity = 0.83)
            ?.region ?: return@useSameSnapIn null
        // Geometry relative to the actual matched title; not absolute device taps.
        fun relative(x: Int, y: Int, w: Int, h: Int): Region =
            Region(title.x + x * title.width / 55,
                title.y + y * title.height / 22,
                (w * title.width / 55).coerceAtLeast(1),
                (h * title.height / 22).coerceAtLeast(1))
        val blueRegion = relative(-112, 27, 95, 48)
        val okRegion = relative(35, 310, 85, 55)
        val plusRegion = relative(75, 110, 65, 90)
        val countRegion = relative(29, 187, 16, 26)
        if (listOf(blueRegion, okRegion, plusRegion, countRegion).any { it !in locations.scriptArea })
            return@useSameSnapIn null
        if (!blueRegion.exists(images[Images.SuzuneRefillBlue], similarity = 0.85))
            return@useSameSnapIn null
        val ok = okRegion.find(images[Images.SuzuneRefillOk], similarity = 0.86)
            ?.region ?: return@useSameSnapIn null
        val plus = plusRegion.find(images[Images.SuzuneRefillPlus], similarity = 0.83)?.region
        val amount = countRegion.detectText(upscale = true).trim().toIntOrNull()
            ?.takeIf { it in 1..5 } ?: return@useSameSnapIn null
        FruitDialog(amount, ok, plus)
    }

    private fun confirmSuzuneFruit() {
        val remaining = prefs.selectedServerConfigPref.currentAppleCount - timesRefilled
        if (remaining <= 0) throw AutoBattle.BattleExitException(AutoBattle.ExitReason.APRanOut)
        val target = minOf(remaining, prefs.suzuneFruitBatch.coerceIn(1, 5))
        fun read() = readFruitDialog()
            ?: throw IllegalStateException("青銅の果実の確認画面または使用数を確認できません。手動で確認してください。")
        var dialog = read()
        if (dialog.amount != 1) throw IllegalStateException("果実の使用数を1個に戻して再開してください。")
        while (dialog.amount < target) {
            val plus = dialog.plus ?: break
            plus.click()
            0.5.seconds.wait(false)
            val next = read()
            if (next.amount == dialog.amount) break // game limit or a focus-only tap; never guess
            check(next.amount == dialog.amount + 1 && next.amount <= target) {
                "果実の使用数が想定と異なります。自動確定を中止しました。"
            }
            dialog = next
        }
        val final = read()
        check(final.amount == dialog.amount && final.amount <= target) {
            "果実の使用数が変化しました。自動確定を中止しました。"
        }
        // Count conservatively once the commit is attempted. No blind confirmation retries.
        timesRefilled += final.amount
        final.ok.click()
        if (!titleRegion().waitVanish(images[Images.SuzuneRefillTitle], timeout = 4.seconds, similarity = 0.83)) {
            throw IllegalStateException("果実の確定後も確認画面が残っています。再押下せず停止しました。")
        }
        3.seconds.wait()
    }

    private fun refillOnce() {''')
replace(refill_path, """            1.seconds.wait()
            locations.staminaOkClick.click()""", """            1.seconds.wait()
            if (batchEnabled()) {
                if (!titleRegion().exists(images[Images.SuzuneRefillTitle], timeout = 3.seconds, similarity = 0.83)) {
                    throw IllegalStateException("青銅の果実の確認画面を認識できません。自動確定を中止しました。")
                }
                confirmSuzuneFruit()
                return
            }
            locations.staminaOkClick.click()""")
replace(refill_path, """    fun refill() {
        if (images[Images.Stamina] in locations.staminaScreenRegion) {""", """    fun refill() {
        if (isSuzuneFruitConfirm()) {
            confirmSuzuneFruit()
            return
        }
        if (images[Images.Stamina] in locations.staminaScreenRegion) {""")
replace(scripts+"entrypoints/AutoBattle.kt", "            { connectionRetry.needsToRetry() } to { connectionRetry.retry() },", """            { refill.isSuzuneFruitConfirm() } to { refill.refill() },
            { connectionRetry.needsToRetry() } to { connectionRetry.retry() },""")
print("Experimental blue-apple quantity setting and guarded confirmation applied.")

# v0.9.8: dockable portrait controls. Only the actual handle is touchable when folded.
# Keep the existing action handlers and capture/automation state untouched.
overlay_path = app+"runner/ScriptRunnerOverlay.kt"
replace(overlay_path, """                for (i in 0 until panel.childCount) {
                    (panel.getChildAt(i) as? SuzuneControlButton)?.characterSkin = skin
                }""", """                fun applySkin(view: android.view.View) {
                    if (view is SuzuneControlButton) view.characterSkin = skin
                    if (view is android.view.ViewGroup) {
                        for (i in 0 until view.childCount) applySkin(view.getChildAt(i))
                    }
                }
                applySkin(panel)""")
replace(overlay_path, """        drag.setOnTouchListener(object : android.view.View.OnTouchListener {
            private var sx = 0f
            private var sy = 0f
            private var px = 0
            private var py = 0
            override fun onTouch(v: android.view.View, event: android.view.MotionEvent): Boolean {
                when (event.actionMasked) {
                    android.view.MotionEvent.ACTION_DOWN -> {
                        sx = event.rawX; sy = event.rawY; px = params.x; py = params.y
                    }
                    android.view.MotionEvent.ACTION_MOVE -> {
                        val m = display.metrics
                        params.x = (px + (event.rawX-sx).roundToInt()).coerceIn(0, (m.widthPixels-panel.width).coerceAtLeast(0))
                        params.y = (py + (event.rawY-sy).roundToInt()).coerceIn(0, (m.heightPixels-panel.height).coerceAtLeast(0))
                        runCatching { manager.updateViewLayout(panel, params) }
                        panel.post { refreshPortraitBounds() }
                    }
                }
                return true
            }
        })""", """        // A GONE group shrinks the actual accessibility-overlay window rather
        // than leaving an invisible panel intercepting touches in other apps.
        val dockPrefs = service.getSharedPreferences("suzune_mini_bar", android.content.Context.MODE_PRIVATE)
        var folded = dockPrefs.getBoolean("folded", false)
        var rightDock = dockPrefs.getBoolean("right", true)
        var moving = false
        val controls = android.widget.LinearLayout(owner).apply {
            orientation = android.widget.LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val buttons = (0 until panel.childCount).map { panel.getChildAt(it) }.filter { it !== drag }
        for (button in buttons) {
            val lp = button.layoutParams
            panel.removeView(button)
            controls.addView(button, lp)
        }
        panel.addView(controls, android.widget.LinearLayout.LayoutParams(-2, -2))
        params.y = (dockPrefs.getFloat("y_fraction", 0.55f).coerceIn(0f, 1f) *
            (metrics.heightPixels-dp(48)).coerceAtLeast(0)).roundToInt()

        fun snapToEdge() {
            val m = display.metrics
            val atMost = android.view.View.MeasureSpec.makeMeasureSpec(m.widthPixels,
                android.view.View.MeasureSpec.AT_MOST)
            val unbounded = android.view.View.MeasureSpec.makeMeasureSpec(0,
                android.view.View.MeasureSpec.UNSPECIFIED)
            panel.measure(atMost, unbounded)
            val x = if (rightDock) (m.widthPixels-panel.measuredWidth).coerceAtLeast(0) else 0
            val y = params.y.coerceIn(0, (m.heightPixels-panel.measuredHeight).coerceAtLeast(0))
            if (params.x != x || params.y != y) {
                params.x = x
                params.y = y
                if (panel.isAttachedToWindow) {
                    runCatching { manager.updateViewLayout(panel, params) }
                    panel.post { refreshPortraitBounds() }
                }
            }
        }

        fun saveDock() {
            val m = display.metrics
            val fraction = params.y.toFloat() / (m.heightPixels-panel.height).coerceAtLeast(1)
            dockPrefs.edit().putBoolean("folded", folded).putBoolean("right", rightDock)
                .putFloat("y_fraction", fraction.coerceIn(0f, 1f)).apply()
        }

        fun renderDock() {
            val index = if (rightDock) 1 else 0
            if (panel.indexOfChild(drag) != index) {
                panel.removeView(drag)
                panel.addView(drag, index)
            }
            drag.layoutParams = android.widget.LinearLayout.LayoutParams(
                dp(if (folded) 20 else 32), dp(if (folded) 48 else 44))
            drag.text = if (folded) (if (rightDock) "‹" else "›") else "↕"
            drag.contentDescription = if (folded) "操作パネルを展開（ドラッグで移動）"
                else "操作パネルを収納（ドラッグで移動）"
            controls.visibility = if (folded) android.view.View.GONE else android.view.View.VISIBLE
            snapToEdge()
            if (panel.isAttachedToWindow) {
                runCatching { manager.updateViewLayout(panel, params) }
                panel.post { refreshPortraitBounds() }
            }
        }

        drag.setOnClickListener {
            folded = !folded
            renderDock()
            saveDock()
        }
        drag.setOnTouchListener(object : android.view.View.OnTouchListener {
            private var sx = 0f
            private var sy = 0f
            private var px = 0
            private var py = 0
            private val slop = android.view.ViewConfiguration.get(owner).scaledTouchSlop
            override fun onTouch(v: android.view.View, event: android.view.MotionEvent): Boolean {
                when (event.actionMasked) {
                    android.view.MotionEvent.ACTION_DOWN -> {
                        sx = event.rawX; sy = event.rawY; px = params.x; py = params.y
                        moving = false
                        v.isPressed = true
                    }
                    android.view.MotionEvent.ACTION_MOVE -> {
                        val dx = event.rawX-sx
                        val dy = event.rawY-sy
                        if (!moving && (kotlin.math.abs(dx) > slop || kotlin.math.abs(dy) > slop))
                            moving = true
                        if (moving) {
                            val m = display.metrics
                            params.x = (px + dx.roundToInt()).coerceIn(0, (m.widthPixels-panel.width).coerceAtLeast(0))
                            params.y = (py + dy.roundToInt()).coerceIn(0, (m.heightPixels-panel.height).coerceAtLeast(0))
                            runCatching { manager.updateViewLayout(panel, params) }
                            panel.post { refreshPortraitBounds() }
                        }
                    }
                    android.view.MotionEvent.ACTION_UP -> {
                        v.isPressed = false
                        if (moving) {
                            val m = display.metrics
                            rightDock = params.x + panel.width / 2 >= m.widthPixels / 2
                            moving = false
                            renderDock()
                            saveDock()
                        } else v.performClick()
                    }
                    android.view.MotionEvent.ACTION_CANCEL -> {
                        moving = false
                        v.isPressed = false
                        snapToEdge()
                    }
                }
                return true
            }
        })
        renderDock()
        panel.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
            if (!moving) panel.post { if (!moving && panel.isAttachedToWindow) snapToEdge() }
        }""")
print("v0.9.8 dockable portrait mini bar applied.")

# v0.9.9: independent, non-touchable mascot overlay. Only enable on a
# live, validated app-only projection. Never display over full-display capture.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneDance = maker.bool("suzune_dance", false)
    val suzuneDanceSide = maker.int("suzune_dance_side", 1)
    val suzuneDanceSize = maker.int("suzune_dance_size", 72)
    val storySkip = maker.bool("story_skip")''')
replace(app+"ui/more/BattleGroup.kt", """    item {
        prefs.storySkip.SwitchPreference(""", """    item {
        prefs.suzuneDance.SwitchPreference(
            title = "踊る涼音ちゃん（試験版）",
            summary = "縦分割・FGO単体キャプチャで周回中だけ表示します。タッチ判定なし。"
        )
    }
    item {
        prefs.suzuneDanceSide.SingleSelectChipPreference(
            title = "涼音ちゃんの位置",
            entries = mapOf(0 to "左側", 1 to "右側")
        )
    }
    item {
        prefs.suzuneDanceSize.SingleSelectChipPreference(
            title = "涼音ちゃんの大きさ",
            entries = mapOf(48 to "小", 72 to "中", 96 to "大")
        )
    }
    item {
        prefs.storySkip.SwitchPreference(""")
projection_path = app+"imaging/MediaProjectionScreenshotService.kt"
replace(projection_path, "    @Volatile private var capturedSize: Size? = null", """    @Volatile private var mascotFrameVerified = false
    val mascotCaptureReady: Boolean
        get() = appOnly && nativeScreen && !closed.get() &&
            mascotFrameVerified && capturedVisible != false
    @Volatile private var capturedSize: Size? = null""")
replace(projection_path, "            if (appOnly && width > 0 && height > 0) capturedSize = Size(width, height)", """            if (appOnly && width > 0 && height > 0) {
                val newSize = Size(width, height)
                if (capturedSize != newSize) mascotFrameVerified = false
                capturedSize = newSize
            }""")
replace(projection_path, """                frame.resize(splitPattern, Size(target.height, target.width))
                return@synchronized splitPattern""", """                frame.resize(splitPattern, Size(target.height, target.width))
                mascotFrameVerified = true
                return@synchronized splitPattern""")
replace(overlay_path, "    private var portraitSkinEnabled: Boolean? = null", """    private val dancingMascot = SuzuneDanceOverlay()
    private var portraitSkinEnabled: Boolean? = null""")
replace(overlay_path, """    private fun hidePortraitControls() {
        val panel = portraitPanel ?: return""", """    private fun hidePortraitControls() {
        dancingMascot.hide()
        val panel = portraitPanel ?: return""")
replace(overlay_path, """    private fun refreshPortraitButtons() {
        val panel = portraitPanel""", """    private fun mascotAllowed(): Boolean {
        val capture = screenshotServiceHolder.screenshotService as?
            io.github.fate_grand_automata.imaging.MediaProjectionScreenshotService
        return prefsCore.suzuneDance.get() &&
            uiStateHolder.uiState == io.github.fate_grand_automata.ui.runner.ScriptRunnerUIState.Running &&
            scriptManager.scriptState is ScriptState.Started &&
            capture?.mascotCaptureReady == true &&
            io.github.fate_grand_automata.accessibility.SplitTarget.active &&
            !io.github.fate_grand_automata.accessibility.SplitTarget.waitingForPane &&
            !io.github.fate_grand_automata.accessibility.SplitTarget.waitingForKeyboard
    }

    private fun refreshDancingMascot() {
        val owner = portraitOwner
        val m = display.metrics
        if (owner == null || m.widthPixels >= m.heightPixels || !mascotAllowed()) {
            dancingMascot.hide()
            return
        }
        val target = runCatching {
            io.github.fate_grand_automata.accessibility.SplitTarget.validate()
        }.getOrNull()
        if (target == null) {
            dancingMascot.hide()
            return
        }
        dancingMascot.show(owner, target.rect, prefsCore.suzuneDanceSize.get(),
            prefsCore.suzuneDanceSide.get() == 1, ::mascotAllowed)
    }

    private fun refreshPortraitButtons() {
        refreshDancingMascot()
        val panel = portraitPanel""")
add(app+"runner/SuzuneDanceOverlay.kt", r'''package io.github.fate_grand_automata.runner

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Path
import android.graphics.PixelFormat
import android.graphics.Rect
import android.graphics.RectF
import android.os.SystemClock
import android.view.Gravity
import android.view.View
import android.view.WindowManager
import kotlin.math.abs
import kotlin.math.roundToInt
import kotlin.math.sin
import timber.log.Timber

/** Independent accessibility overlay; it never accepts input or changes focus. */
internal class SuzuneDanceOverlay {
    private var view: SuzuneDanceView? = null
    private var manager: WindowManager? = null
    private var owner: Context? = null
    private var placed: Rect? = null

    fun show(context: Context, pane: Rect, sizeDp: Int, right: Boolean, allowed: () -> Boolean) {
        if (owner !== context) hide()
        val density = context.resources.displayMetrics.density
        val margin = (6 * density).roundToInt().coerceAtLeast(2)
        val size = minOf((sizeDp.coerceIn(48, 96) * density).roundToInt(),
            pane.width() - 2 * margin, pane.height() / 2)
        if (size < 24) { hide(); return }
        val x = if (right) pane.right - margin - size else pane.left + margin
        val y = (pane.centerY() - size / 2).coerceIn(pane.top, pane.bottom - size)
        val next = Rect(x, y, x + size, y + size)
        val existing = view
        if (existing != null && existing.isAttachedToWindow && placed == next) return
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        val params = WindowManager.LayoutParams(size, size,
            WindowManager.LayoutParams.TYPE_ACCESSIBILITY_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT).apply {
            gravity = Gravity.TOP or Gravity.LEFT
            this.x = x
            this.y = y
        }
        try {
            if (existing != null && existing.isAttachedToWindow) {
                wm.updateViewLayout(existing, params)
            } else {
                val fresh = SuzuneDanceView(context, allowed)
                wm.addView(fresh, params)
                view = fresh
            }
            manager = wm
            owner = context
            placed = next
        } catch (e: Exception) {
            Timber.w(e, "Suzune mascot overlay unavailable")
            hide()
        }
    }

    fun hide() {
        val old = view
        view = null
        placed = null
        owner = null
        if (old != null) {
            old.stopAnimation()
            runCatching { manager?.removeViewImmediate(old) }
        }
        manager = null
    }
}

/** Lightweight prototype vector sprite. No video decoder or per-frame bitmaps. */
private class SuzuneDanceView(context: Context, private val allowed: () -> Boolean) : View(context) {
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rect = RectF()
    private val path = Path()
    private var stopped = false
    private val start = SystemClock.uptimeMillis()
    private val tick = object : Runnable {
        override fun run() {
            if (stopped || !isAttachedToWindow) return
            invalidate()
            postDelayed(this, 83L) // about 12 fps
        }
    }
    init {
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        isClickable = false
        isFocusable = false
        setBackgroundColor(Color.TRANSPARENT)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        stopped = false
        post(tick)
    }
    fun stopAnimation() {
        stopped = true
        removeCallbacks(tick)
    }
    override fun onDetachedFromWindow() {
        stopAnimation()
        super.onDetachedFromWindow()
    }

    private fun oval(c: Canvas, l: Float, t: Float, r: Float, b: Float, color: Int) {
        paint.color = color
        rect.set(l,t,r,b)
        c.drawOval(rect,paint)
    }
    private fun line(c: Canvas, x: Float, y: Float, x2: Float, y2: Float, stroke: Float, color: Int) {
        paint.color = color
        paint.strokeWidth = stroke
        paint.strokeCap = Paint.Cap.ROUND
        c.drawLine(x,y,x2,y2,paint)
    }
    private fun polygon(c: Canvas, color: Int, vararg xy: Float) {
        path.reset()
        path.moveTo(xy[0],xy[1])
        var i=2
        while (i<xy.size) { path.lineTo(xy[i],xy[i+1]); i+=2 }
        path.close()
        paint.color=color
        c.drawPath(path,paint)
    }

    override fun onDraw(c: Canvas) {
        super.onDraw(c)
        if (stopped || !allowed()) return
        val phase = ((SystemClock.uptimeMillis()-start) % 1600L) / 1600.0 * Math.PI * 2
        val swing = sin(phase).toFloat()
        val bob = abs(sin(phase*2)).toFloat()
        val scale = minOf(width,height)/100f
        c.save()
        c.translate((width-100*scale)/2,(height-100*scale)/2)
        c.scale(scale,scale)
        c.translate(50f, 50f - bob*3f)
        c.rotate(swing*7f)
        c.translate(-50f,-50f)
        val ink = 0xFF303747.toInt()
        val dress = 0xFF3F4B68.toInt()
        val hair = 0xFFF1F2F7.toInt()
        val shade = 0xFFBBC5D6.toInt()
        val skin = 0xFFFFE4DC.toInt()
        val white = 0xFFFDFDFF.toInt()

        // Feet and alternating steps.
        val step = swing*5f
        line(c,43f,77f,41f-step,90f,7f,white)
        line(c,57f,77f,59f+step,90f,7f,white)
        oval(c,34f-step,87f,46f-step,94f,ink)
        oval(c,54f+step,87f,66f+step,94f,ink)

        // Arms sway in opposite directions.
        for (side in intArrayOf(-1,1)) {
            c.save()
            val shoulder = 50f+side*11f
            c.rotate(side*25f+swing*36f, shoulder,57f)
            line(c,shoulder,57f,shoulder+side*12f,69f,9f,dress)
            line(c,shoulder+side*12f,69f,shoulder+side*16f,70f,5f,skin)
            c.restore()
        }
        polygon(c,dress,40f,52f,60f,52f,66f,79f,34f,79f)
        polygon(c,white,42f,61f,58f,61f,61f,76f,39f,76f)
        line(c,35f,79f,65f,79f,3f,white)
        polygon(c,ink,45f,53f,50f,56f,55f,53f,55f,61f,50f,58f,45f,61f)

        // Silver-white bob, blue-grey eyes, small calm smile, maid headpiece.
        oval(c,22f,10f,78f,57f,shade)
        oval(c,27f,15f,73f,52f,skin)
        oval(c,22f,9f,78f,31f,hair)
        polygon(c,hair,23f,23f,34f,16f,34f,46f,26f,53f)
        polygon(c,hair,77f,23f,66f,16f,66f,46f,74f,53f)
        polygon(c,hair,31f,18f,50f,14f,45f,31f,40f,25f,35f,33f)
        polygon(c,hair,47f,15f,66f,17f,65f,30f,56f,24f,51f,30f)
        oval(c,31f,8f,69f,17f,ink)
        for (i in 0..4) {
            val left=30f+i*8f
            oval(c,left,6f,left+10f,15f,white)
        }
        val eye = 0xFF687F9F.toInt()
        oval(c,35f,33f,46f,39f,eye)
        oval(c,54f,33f,65f,39f,eye)
        oval(c,38f,33f,41f,35f,white)
        oval(c,57f,33f,60f,35f,white)
        oval(c,32f,40f,40f,43f,0xFFE9A9AC.toInt())
        oval(c,60f,40f,68f,43f,0xFFE9A9AC.toInt())
        line(c,48f,44f,50f,45f,1.2f,0xFFAA6C77.toInt())
        line(c,50f,45f,52f,44f,1.2f,0xFFAA6C77.toInt())
        c.restore()
    }
}''')
print("v0.9.9 opt-in dancing Suzune overlay applied.")

# v0.9.10: per-battle-config cumulative turn commands.
# Existing wave-mode commands and exports remain backward compatible.
replace(scripts+"prefs/IBattleConfig.kt", "    var skillCommand: String", """    var skillCommand: String
    val suzuneTurnSequence: Boolean get() = false""")
replace("prefs/src/main/java/io/github/fate_grand_automata/prefs/core/BattleConfigCore.kt",
    '    val skillCommand = maker.string("autoskill_cmd")',
    '''    val skillCommand = maker.string("autoskill_cmd")
    val suzuneTurnSequence = maker.bool("suzune_turn_sequence", false)''')
replace("prefs/src/main/java/io/github/fate_grand_automata/prefs/BattleConfig.kt",
    "    override var skillCommand by prefs.skillCommand",
    """    override var skillCommand by prefs.skillCommand
    override val suzuneTurnSequence by prefs.suzuneTurnSequence""")
replace(scripts+"models/battle/BattleState.kt", "    val turn get() = runState.turn",
    """    val turn get() = runState.turn
    val totalTurnsInRun get() = runState.totalTurns""")
replace(scripts+"models/AutoSkillCommand.kt", "    operator fun get(stage: Int, turn: Int): List<AutoSkillAction> {",
    """    // Keep every step (including empty turns) and ignore wave boundaries.
    private val sequentialTurns by lazy { stages.flatten() }

    fun atTotalTurn(index: Int): List<AutoSkillAction> =
        sequentialTurns.getOrNull(index).orEmpty()

    operator fun get(stage: Int, turn: Int): List<AutoSkillAction> {""")
replace(scripts+"modules/AutoSkill.kt", """    fun execute(stage: Int, turn: Int): NPUsage {
        val commandList = skillCommand[stage, turn]""",
    """    fun execute(stage: Int, turn: Int, totalTurnIndex: Int? = null): NPUsage {
        val commandList = if (totalTurnIndex != null) skillCommand.atTotalTurn(totalTurnIndex)
            else skillCommand[stage, turn]""")
replace(scripts+"modules/Battle.kt", "        val npUsage = autoSkill.execute(state.stage, state.turn)",
    """        val npUsage = autoSkill.execute(state.stage, state.turn,
            if (battleConfig.suzuneTurnSequence) state.totalTurnsInRun - 1 else null)""")
# Fail closed on an unconfirmed Attack transition in the sequential mode.
replace(scripts+"modules/Battle.kt", "if (original != null && !vanished && useSameSnapIn { check.find(template) != null })",
    "if ((original != null || battleConfig.suzuneTurnSequence) && !vanished && useSameSnapIn { check.find(template) != null })")
# Skill command uses sequential turns, and wave-indexed card preferences/shuffle
# use the same effective index. Keep actual wave tracking for enemy changes,
# actual-wave spam filters and statistics.
replace(scripts+"modules/Battle.kt", "        if (state.stage != (battleConfig.shuffleCardsWave - 1)) {",
    """        val commandIndex = if (battleConfig.suzuneTurnSequence) state.totalTurnsInRun - 1 else state.stage
        if (commandIndex != (battleConfig.shuffleCardsWave - 1)) {""")
card_path = scripts+"modules/Card.kt"
replace(card_path, "        fun <T> List<T>.inCurrentWave(default: T) =",
    """        val commandIndex = if (battleConfig.suzuneTurnSequence) state.totalTurnsInRun - 1 else state.stage
        fun <T> List<T>.inCurrentWave(default: T) =""")
replace(card_path, "this[state.stage.coerceIn(indices)]", "this[commandIndex.coerceIn(indices)]")
replace(card_path, "            state.stage,\n            useServantPriority", "            commandIndex,\n            useServantPriority")
replace(card_path, "battleConfig.chainPriority.enabledAtWave(state.stage)", "battleConfig.chainPriority.enabledAtWave(commandIndex)")
# Config UI switch is saved independently for each existing or new battle configuration.
cmd_ui = app+"ui/battle_config_item/SkillCommandGroup.kt"
replace(cmd_ui, "import io.github.fate_grand_automata.ui.prefs.remember",
    """import io.github.fate_grand_automata.ui.prefs.remember
import io.github.fate_grand_automata.ui.prefs.SwitchPreference""")
replace(cmd_ui, "    val invalidCommandMessage = stringResource(R.string.battle_config_cmd_invalid)",
    """    config.suzuneTurnSequence.SwitchPreference(
        title = stringResource(R.string.suzune_turn_sequence),
        summary = stringResource(R.string.suzune_turn_sequence_summary)
    )
    val invalidCommandMessage = stringResource(R.string.battle_config_cmd_invalid)""")
for lang in ["","-ja"]:
    ja=bool(lang)
    title="ターン順に実行（Wave無視）" if ja else "Run by total turn (ignore wave)"
    summary="1W・2W・3Wの行動を1・2・3ターン目に順番に実行します。カード優先・シャッフル指定もターン基準。OFFで従来通り。" if ja else "Play command steps in order each turn regardless of wave. Card priorities and shuffle also use the turn index. Off restores wave mode."
    add("app/src/main/res/values"+lang+"/suzune_turn_sequence.xml",
        '<resources>\n<string name="suzune_turn_sequence">'+title+'</string>\n<string name="suzune_turn_sequence_summary">'+summary+'</string>\n</resources>')
# Skill editor: in this mode only show the total turn and one advance action.
replace(app+"ui/skill_maker/SkillMakerMain.kt",
    "                Text(stringResource(R.string.skill_maker_main_wave, wave))",
    "                if (!vm.battleConfig.suzuneTurnSequence) Text(stringResource(R.string.skill_maker_main_wave, wave))")
replace(app+"ui/skill_maker/SkillMakerActivity.kt",
    "                    wave = wave,\n                    turn = turn,",
    "                    wave = wave,\n                    turn = turn,\n                    turnSequence = vm.battleConfig.suzuneTurnSequence,")
replace(app+"ui/skill_maker/SkillMakerAtk.kt",
    "    onNextTurn: (AutoSkillAction.Atk) -> Unit\n) {",
    "    onNextTurn: (AutoSkillAction.Atk) -> Unit,\n    turnSequence: Boolean = false\n) {")
replace(app+"ui/skill_maker/SkillMakerAtk.kt",
    "                Text(stringResource(R.string.skill_maker_main_wave, wave))",
    "                if (!turnSequence) Text(stringResource(R.string.skill_maker_main_wave, wave))")
replace(app+"ui/skill_maker/SkillMakerAtk.kt",
    """                ButtonWithIcon(
                    text = R.string.skill_maker_atk_next_wave,""",
    """                if (!turnSequence) ButtonWithIcon(
                    text = R.string.skill_maker_atk_next_wave,""")
print("v0.9.10 per-config total-turn command execution applied.")

# v0.9.11: suppress routine progress toasts without hiding errors or stop messages.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneQuietProgress = maker.bool("suzune_quiet_progress", true)
    val storySkip = maker.bool("story_skip")''')
replace("prefs/src/main/java/io/github/fate_grand_automata/prefs/Preferences.kt",
    "    override val storySkip by prefs.storySkip",
    """    override val suzuneQuietProgress by prefs.suzuneQuietProgress
    override val storySkip by prefs.storySkip""")
replace(scripts+"prefs/IPreferences.kt", "    val storySkip: Boolean",
    """    val suzuneQuietProgress: Boolean get() = true
    val storySkip: Boolean""")
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.debugMode.SwitchPreference(""", """    item {
        prefs.suzuneQuietProgress.SwitchPreference(
            title = stringResource(R.string.suzune_quiet_progress),
            summary = stringResource(R.string.suzune_quiet_progress_summary)
        )
    }

    item {
        prefs.debugMode.SwitchPreference(""")
for lang in ["","-ja"]:
    ja = bool(lang)
    title = "周回中の進捗トーストを非表示" if ja else "Hide routine farming toasts"
    summary = "リンゴ使用数・周回数・サポート更新待ち・AP回復待ちのポップアップを消します。エラー・停止通知は変更しません。" if ja else "Hide refill counts, run counts, support refresh and AP regeneration toasts. Error and stop messages are unchanged."
    add("app/src/main/res/values"+lang+"/suzune_quiet_progress.xml",
        '<resources>\n<string name="suzune_quiet_progress">'+title+'</string>\n<string name="suzune_quiet_progress_summary">'+summary+'</string>\n</resources>')
msg_path = app+"util/ScriptMessages.kt"
replace(msg_path, "    fun notify(message: String) = notification.message(message)",
    """    private fun progressToast(message: String) {
        if (message.isBlank()) return
        if (prefs.suzuneQuietProgress) {
            Timber.i("Farming progress: %s", message)
        } else {
            toast(message)
        }
    }

    fun notify(message: String) = notification.message(message)""")
replace(msg_path, """            is ScriptNotify.SupportListUpdatingIn -> {
                toast(""", """            is ScriptNotify.SupportListUpdatingIn -> {
                progressToast(""")
replace(msg_path, """            is ScriptNotify.WaitForAPRegen -> {
                toast(""", """            is ScriptNotify.WaitForAPRegen -> {
                progressToast(""")
replace(msg_path, """                toast(msg)
            }
            is ScriptNotify.BondLevelUp""", """                progressToast(msg)
            }
            is ScriptNotify.BondLevelUp""")
print("v0.9.11 quiet farming progress toasts applied.")

# v0.9.12: optional farming focus mode, owning only our dedicated DND rule.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")', '''    val suzuneFarmingFocus = maker.bool("suzune_farming_focus", false)
    val storySkip = maker.bool("story_skip")''')
replace("app/src/main/AndroidManifest.xml",
    '    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />',
    '''    <uses-permission android:name="android.permission.POST_NOTIFICATIONS" />
    <uses-permission android:name="android.permission.ACCESS_NOTIFICATION_POLICY" />''')
replace("app/src/main/AndroidManifest.xml",
    '        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />',
    '''        <receiver android:name=".runner.SuzuneFocusExpiryReceiver" android:exported="false" />
        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />''')
replace(app+"ui/more/AdvancedGroup.kt", """    item {
        prefs.suzuneQuietProgress.SwitchPreference(""", """    item {
        val context = androidx.compose.ui.platform.LocalContext.current
        prefs.suzuneFarmingFocus.SwitchPreference(
            title = "周回集中モード",
            summary = "周回中はLINEなどの通知・着信の割り込みを抑制。アラームは許可。停止・一時停止で解除します。",
            enabled = android.os.Build.VERSION.SDK_INT >= 29
        )
        Preference(
            title = { Text("集中モードの通知制御権限") },
            summary = { Text("初回だけAndroidのサイレントモードへのアクセスを許可してください。") },
            onClick = {
                context.startActivity(android.content.Intent(android.provider.Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS))
            }
        )
    }
    item {
        prefs.suzuneQuietProgress.SwitchPreference(""")
controller = app+"runner/ScriptRunnerServiceController.kt"
replace(controller, "    private val screenOffReceiver = ScreenOffReceiver()",
    """    private val screenOffReceiver = ScreenOffReceiver()
    private val farmingFocus = SuzuneFarmingFocus(context)""")
replace(controller, '        Timber.i("Script runner service created")',
    '''        Timber.i("Script runner service created")
        farmingFocus.clearStaleRule()''')
replace(controller, '        Timber.i("Script runner service destroyed")',
    '''        Timber.i("Script runner service destroyed")
        farmingFocus.close()''')
replace(controller, "    fun stopAll() {\n", "    fun stopAll() {\n        farmingFocus.close()\n")
replace(controller, """                delay(1.seconds)
                if (screenshotServiceHolder.screenshotService != null) {""", """                delay(1.seconds)
                val run = scriptManager.scriptState as? io.github.fate_grand_automata.util.ScriptState.Started
                farmingFocus.sync(prefsCore.suzuneFarmingFocus.get() && run != null && !run.paused)
                if (screenshotServiceHolder.screenshotService != null) {""")
add(app+"runner/SuzuneFarmingFocus.kt", r'''package io.github.fate_grand_automata.runner

import android.app.AlarmManager
import android.app.AutomaticZenRule
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.service.notification.Condition
import android.service.notification.ZenPolicy
import timber.log.Timber

/** Own only a dedicated DND rule. Do not read or cancel incoming notifications. */
internal class SuzuneFarmingFocus(private val context: Context) {
    private val nm = context.getSystemService(NotificationManager::class.java)
    private val storage = context.getSharedPreferences("suzune_focus_rule", Context.MODE_PRIVATE)
    private val uri = Uri.parse("condition://" + context.packageName + "/farming")
    private var requested = false
    private var ruleId: String? = null
    private var lastLease = 0L

    private fun permitted(): Boolean =
        Build.VERSION.SDK_INT >= 29 && nm.isNotificationPolicyAccessGranted

    private fun alarm(): PendingIntent = PendingIntent.getBroadcast(
        context, 9071, Intent(context, SuzuneFocusExpiryReceiver::class.java),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
    )

    private fun renewLease() {
        val now = SystemClock.elapsedRealtime()
        val deadline = now + 15 * 60_000L
        check(storage.edit().putLong("deadline", deadline).commit())
        context.getSystemService(AlarmManager::class.java)
            .setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, deadline, alarm())
        lastLease = now
    }

    fun clearStaleRule() {
        if (!permitted()) return
        runCatching {
            nm.automaticZenRules.filterValues { it.conditionId == uri }.keys.forEach { id ->
                nm.removeAutomaticZenRule(id)
            }
            storage.edit().remove("rule").remove("deadline").apply()
            context.getSystemService(AlarmManager::class.java).cancel(alarm())
        }.onFailure { Timber.w(it, "Focus cleanup failed") }
    }

    fun sync(wanted: Boolean) {
        if (!wanted) {
            if (requested || ruleId != null) close()
            return
        }
        if (!permitted()) {
            requested = false
            ruleId = null
            return
        }
        if (requested) {
            // Respect user intervention; never repeatedly reactivate a rule.
            if (ruleId != null && SystemClock.elapsedRealtime() - lastLease >= 5 * 60_000L) {
                runCatching { renewLease() }.onFailure { Timber.w(it, "Focus lease renewal failed") }
            }
            return
        }
        requested = true
        try {
            clearStaleRule()
            val policy = ZenPolicy.Builder().disallowAllSounds().allowAlarms(true)
                .allowMedia(true).hideAllVisualEffects().build()
            val activity = ComponentName(context, io.github.fate_grand_automata.ui.main.MainActivity::class.java)
            val rule = AutomaticZenRule(
                "鈴音FGA・周回集中モード", null, activity, uri, policy,
                NotificationManager.INTERRUPTION_FILTER_PRIORITY, true
            )
            val id = nm.addAutomaticZenRule(rule)
            ruleId = id
            check(storage.edit().putString("rule", id).commit())
            renewLease()
            nm.setAutomaticZenRuleState(id, Condition(uri, "FGA farming", Condition.STATE_TRUE))
        } catch (e: Exception) {
            Timber.w(e, "Unable to activate farming focus")
            close()
            requested = true
        }
    }

    fun close() {
        requested = false
        if (!permitted()) { ruleId = null; return }
        clearStaleRule()
        ruleId = null
    }

    fun expireIfNeeded() {
        if (!permitted()) return
        val deadline = storage.getLong("deadline", 0L)
        if (deadline <= SystemClock.elapsedRealtime()) clearStaleRule()
    }
}

class SuzuneFocusExpiryReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        SuzuneFarmingFocus(context.applicationContext).expireIfNeeded()
    }
}''')
print("v0.9.12 opt-in farming notification focus rule applied.")

# v0.9.13: home screen and launcher shortcuts for explicitly selected split pane.
# These select FGA's target pane, not privileged Android task placement.
main_screen = app+"ui/main/MainScreen.kt"
main_vm = app+"ui/main/MainScreenViewModel.kt"
main_activity = app+"ui/main/MainActivity.kt"
replace(main_vm, "    private val oncePerActivityStart = AtomicBoolean(false)",
    """    val splitLaunchRequest = androidx.compose.runtime.mutableStateOf<io.github.fate_grand_automata.prefs.core.GameAreaMode?>(null)

    private val oncePerActivityStart = AtomicBoolean(false)""")
replace(main_activity, "        setContent {\n            FgaApp(",
    """        if (savedInstanceState == null) acceptSplitShortcut(intent)
        setContent {
            FgaApp(""")
replace(main_activity, "    override fun onAttachedToWindow() {",
    """    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        acceptSplitShortcut(intent)
    }

    private fun acceptSplitShortcut(intent: Intent?) {
        val mode = when (intent?.action) {
            SuzuneSplitShortcuts.TOP -> io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitTop
            SuzuneSplitShortcuts.BOTTOM -> io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitBottom
            else -> return
        }
        vm.splitLaunchRequest.value = mode
        intent?.action = Intent.ACTION_MAIN
    }

    override fun onAttachedToWindow() {""")
replace(main_screen, "    OnResume {\n        if (toggling || vm.autoStartService) {",
    """    fun startInPane(mode: io.github.fate_grand_automata.prefs.core.GameAreaMode) {
        if (ScriptRunnerService.serviceStarted.value) {
            android.widget.Toast.makeText(context, "実行中のFGAを停止してから上下を変更してください。",
                android.widget.Toast.LENGTH_SHORT).show()
            return
        }
        vm.prefsCore.gameAreaMode.set(mode)
        toggleOverlayService()
    }

    val splitRequest by vm.splitLaunchRequest
    androidx.compose.runtime.LaunchedEffect(splitRequest) {
        val mode = splitRequest ?: return@LaunchedEffect
        vm.splitLaunchRequest.value = null
        // Consume auto-start for this activity start; avoid two simultaneous launch requests.
        vm.autoStartService
        startInPane(mode)
    }

    OnResume {
        if (vm.splitLaunchRequest.value == null && (toggling || vm.autoStartService)) {""")
replace(main_screen, "        languagePref = LanguagePref()\n    )",
    """        languagePref = LanguagePref(),
        startSplit = { top ->
            startInPane(if (top) io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitTop
                else io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitBottom)
        }
    )""")
replace(main_screen, "    languagePref: LanguagePref\n) {",
    """    languagePref: LanguagePref,
    startSplit: (Boolean) -> Unit
) {""")
replace(main_screen, """                    overlayServiceStarted = overlayServiceStarted
                )
            }
        }

        OverlayServiceToggleButton(""",
    """                    overlayServiceStarted = overlayServiceStarted
                )
            }

            item {
                val context = LocalContext.current
                Card(
                    modifier = Modifier.padding(16.dp).fillMaxWidth(),
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceVariant)
                ) {
                    Column(modifier = Modifier.padding(12.dp)) {
                        Text("分割画面クイック起動", style = MaterialTheme.typography.titleMedium)
                        Text("FGOを配置した側を選択して、FGAを起動します。",
                            style = MaterialTheme.typography.bodySmall)
                        Row(modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = androidx.compose.foundation.layout.Arrangement.spacedBy(8.dp)) {
                            androidx.compose.material3.Button(onClick = { startSplit(true) },
                                enabled = !overlayServiceStarted, modifier = Modifier.weight(1f)) {
                                Text("上画面で実行")
                            }
                            androidx.compose.material3.Button(onClick = { startSplit(false) },
                                enabled = !overlayServiceStarted, modifier = Modifier.weight(1f)) {
                                Text("下画面で実行")
                            }
                        }
                        TextButton(onClick = { SuzuneSplitShortcuts.pin(context, true) }) {
                            Text("上画面ショートカットを追加")
                        }
                        TextButton(onClick = { SuzuneSplitShortcuts.pin(context, false) }) {
                            Text("下画面ショートカットを追加")
                        }
                    }
                }
            }
            item { Box(modifier = Modifier.padding(bottom = 96.dp)) }
        }

        OverlayServiceToggleButton(""")
add(app+"ui/main/SuzuneSplitShortcuts.kt", r'''package io.github.fate_grand_automata.ui.main

import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.core.content.pm.ShortcutInfoCompat
import androidx.core.content.pm.ShortcutManagerCompat
import androidx.core.graphics.drawable.IconCompat
import io.github.fate_grand_automata.R

internal object SuzuneSplitShortcuts {
    const val TOP = "com.suzune.fga.split.START_TOP"
    const val BOTTOM = "com.suzune.fga.split.START_BOTTOM"

    fun pin(context: Context, top: Boolean) {
        if (!ShortcutManagerCompat.isRequestPinShortcutSupported(context)) {
            Toast.makeText(context, "このホームアプリはショートカット追加に対応していません。",
                Toast.LENGTH_LONG).show()
            return
        }
        val title = if (top) "FGA 上画面" else "FGA 下画面"
        val launch = Intent(context, MainActivity::class.java).apply {
            action = if (top) TOP else BOTTOM
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        }
        val shortcut = ShortcutInfoCompat.Builder(context, if (top) "suzune-split-top" else "suzune-split-bottom")
            .setShortLabel(title)
            .setLongLabel(title + "で実行")
            .setIcon(IconCompat.createWithResource(context, R.mipmap.ic_launcher))
            .setIntent(launch)
            .build()
        runCatching {
            ShortcutManagerCompat.requestPinShortcut(context, shortcut, null)
        }.onFailure {
            Toast.makeText(context, "ショートカットの追加に失敗しました。", Toast.LENGTH_SHORT).show()
        }
    }
}''')
print("v0.9.13 split-pane quick launch and pinned shortcuts applied.")

# v0.9.14: Suzune-themed home and an immediately visible dance preview.
# The in-game mascot remains gated on validated single-app capture.
replace(main_screen, "        languagePref = LanguagePref(),\n        startSplit =",
    "        languagePref = LanguagePref(),\n        prefsCore = vm.prefsCore,\n        startSplit =")
replace(main_screen, "    languagePref: LanguagePref,\n    startSplit:",
    "    languagePref: LanguagePref,\n    prefsCore: io.github.fate_grand_automata.prefs.core.PrefsCore,\n    startSplit:")
replace(main_screen, 'text = "Build: ${BuildConfig.VERSION_CODE}",',
    'text = "${BuildConfig.VERSION_NAME} / Build ${BuildConfig.VERSION_CODE}",')
replace(main_screen, "            item { Box(modifier = Modifier.padding(bottom = 96.dp)) }",
    """            item {
                SuzuneHomeCard(prefsCore, overlayServiceStarted)
            }
            item { Box(modifier = Modifier.padding(bottom = 96.dp)) }""")
replace(app+"runner/SuzuneDanceOverlay.kt",
    "private class SuzuneDanceView(context: Context, private val allowed: () -> Boolean)",
    "internal class SuzuneDanceView(context: Context, private val allowed: () -> Boolean)")
replace(app+"runner/SuzuneDanceOverlay.kt",
    """            invalidate()
            postDelayed(this, 83L) // about 12 fps""",
    """            val visible = windowVisibility == VISIBLE && isShown
            if (visible) invalidate()
            postDelayed(this, if (visible) 83L else 500L) // no redraw off screen""")
add(app+"ui/main/SuzuneHomeCard.kt", r'''package io.github.fate_grand_automata.ui.main

import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.os.Build
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import io.github.fate_grand_automata.R
import io.github.fate_grand_automata.prefs.core.PrefsCore
import io.github.fate_grand_automata.runner.SuzuneDanceView
import io.github.fate_grand_automata.ui.prefs.SwitchPreference
import io.github.fate_grand_automata.ui.prefs.remember

@Composable
internal fun SuzuneHomeCard(prefs: PrefsCore, runnerActive: Boolean) {
    val context = LocalContext.current
    val dance by prefs.suzuneDance.remember()
    val appOnly by prefs.suzuneAppOnlyProjection.remember()
    val portrait = remember(context) {
        val sheet = BitmapFactory.decodeResource(context.resources, R.drawable.suzune_control_strip)
        if (sheet != null && sheet.width >= 64 && sheet.height >= 64) {
            val tile = Bitmap.createBitmap(sheet, 0, 0, 64, 64)
            if (tile !== sheet) sheet.recycle()
            tile.asImageBitmap()
        } else {
            sheet?.recycle()
            null
        }
    }
    Card(
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp).fillMaxWidth(),
        colors = CardDefaults.cardColors(
            containerColor = MaterialTheme.colorScheme.secondaryContainer,
            contentColor = MaterialTheme.colorScheme.onSecondaryContainer
        ),
        shape = RoundedCornerShape(20.dp)
    ) {
        Column {
            Row(
                modifier = Modifier.fillMaxWidth().padding(12.dp),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                if (portrait != null) Image(
                    bitmap = portrait,
                    contentDescription = "涼音ちゃん",
                    modifier = Modifier.size(64.dp).clip(RoundedCornerShape(16.dp))
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text("涼音ちゃんと周回", style = MaterialTheme.typography.titleMedium)
                    Text("今日もご一緒します、ご主人様。", style = MaterialTheme.typography.bodySmall)
                }
            }
            Row(
                modifier = Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 4.dp),
                horizontalArrangement = Arrangement.spacedBy(12.dp),
                verticalAlignment = Alignment.CenterVertically
            ) {
                AndroidView(
                    factory = { SuzuneDanceView(it) { true } },
                    modifier = Modifier.size(84.dp)
                )
                Column(modifier = Modifier.weight(1f)) {
                    Text("ダンシング涼音", style = MaterialTheme.typography.titleMedium)
                    Text("左のアニメはプレビューです。", style = MaterialTheme.typography.bodySmall)
                    Text(
                        when {
                            Build.VERSION.SDK_INT < 34 -> "端末はFGO単体キャプチャ非対応"
                            !dance -> "ゲーム内表示：OFF"
                            !appOnly -> "FGO単体キャプチャをONにしてください"
                            runnerActive -> "実行中：キャプチャ条件を満たす場合に表示"
                            else -> "準備OK：FGOのみ共有して周回開始"
                        },
                        style = MaterialTheme.typography.bodySmall
                    )
                }
            }
            prefs.suzuneDance.SwitchPreference(
                title = "ゲーム画面に涼音ちゃんを表示",
                summary = "周回中だけ表示。タッチ透過。",
                enabled = Build.VERSION.SDK_INT >= 34
            )
            prefs.suzuneAppOnlyProjection.SwitchPreference(
                title = "FGO単体キャプチャ",
                summary = "サービス停止中に変更。共有画面でFGOだけを選択。",
                enabled = Build.VERSION.SDK_INT >= 34 && !runnerActive
            )
        }
    }
}''')
print("v0.9.14 Suzune home and dancing preview applied.")

# v0.9.15 approved crowned Suzune launcher art (128px WebP, optimized for launcher).
import base64, hashlib
royal_icon = base64.b64decode("UklGRl4QAABXRUJQVlA4IFIQAADQPACdASqAAIAAPs1Sn00npKKiN3zsOPAZiWwAu+fC7YeWKK244WuCnZI9Jv9r9KToleZ39jvWD9Mfk3dcR6IHnU+sT/nvxA9knAs+QuLXpR+kSeHEXUj7w8dvAPgHPQ9mj2FO/vgN6tHiDXa6Bf6h9HXRE9gewcOL/OfOJfhDNeU8udRStLLGTesAP047sEqm1sgltPFLkjVIxZzx292dAu9qnzCYLrkHFLb7KwK2qqwLhsE/1LR0hWBZHk9gg6DXghJJ0gaFxjxAfDhcHJj8WVrTapPv5KsZ2JNGLLafEHtcKhK/Asp2Yc8dindM3lK5dEOV+gfc9CgW/SK2ZYngjrPtayqrpaNh4bTXf9FBDw9eVfS0gS04vmTXdDz4ZAZgV/ztrGk4ZIFUt7rbwArjd28sQ1wRXJeSBhWqcm46P+U7tW0ety8VFSDTvqyIUi+6sQLLLRaVsPiHu0KIMWURuKpPeFQ922V98sCQv8I0i3QOz2KBsJs2+OZke8ou5M9dJerwZvugOg3lW7sLPDw+WnZHKv5dSi+vMBQiz1wEbm9uOvhlYb6d5geb+RmX6VdrvC5QUN4unjU+8gOG3ZoYHnT85F/4E7bAW6Byszd96zWB02nb/RvKNgbaHxdgNEhDhCKIFw1g5UfWNeJvcgAA/vd19kRp1Jl3iLw/IXfYvn1bS4vpQYPbUDr0T4kV4XXtPyjpcQGa5VTxh7fHOclM3Hv9o4EZccjp4vW+nGc82yeyt5KRCWgfGw1p+CYQYUm1hyEsr3U/VKeD3vPrKDJQ+Cfuv5TafoR7+u+MjLNtPtUFTTyPMBlEYSfkAASj1h6MKD0DYl3es7tgiFFZY2nmP+W7eCfsBaVdEN4dHmPuT6/cI9GswiX/2TOgyEhn1L0ao0pM5O6AGTP0n8eryCGaDwHUVpd+BCMAXwgSnc62j9gQGSfUJVfG+wlKsSEz5qhwHHP2IWzHJE5E5VnECGtEPnJRjxVTExhZ2tj61gE/G7MK06txuC+4d2nXptvB5cb2Bslrbct8VU2WdaENDtnB/3gm+Ho3YkcIRrJXFznIvkYrE347GNghI342btne3bSLdMr/281sTERZbAbvlbLqvbD5/gIwVUqCOLMYA7RBqWLT1+d6G4q1qEAC7l2NtwWUO45UvdU/ZhkryIf5g+MnCrl/s7k/qVqe8Ih13NsWnmbHV6CxvpFTiF4+BHwdt8/cc+gINXYDoco0Qy1VVt4dHAY5tjIcyTGXzHGmzjiQtu+NuHe+KQraUjuSFIqqiGslGtsq12wr1D9r9oYuX3QGkkPBiUWIXKPP9qZurSr0mLH7B+ctU+G1LCYR7T4xTLL1YmDmz9FL84kvLcfnZ3iQ0XZTzgnOys6D1y8uzocq6ShlNWZdb/fxA6KuGqNoC//ZXfyd5N8Df+fELabliBmTjl/oXW+BJu3M+/mXcAIP1/LxOxrS6mU6qiUzek23EmKTycxtxK4B8nxh6+B31ekJphub+ungZA5E/hJWoKbPTwi32dLl3C3PDsCjME0XUbR8SiIrsH3NsxhWgI+jtSwEsuGVQzPMBi0reYObwQK/QaFFFQsC6QDy+ZsDrCzFNO1O70efNs27b3wZkormVWlT3l4y03wXfp/+mmUHLb/1LE/jwXfDJ4xtttb09CCR80JkFh4XWBhsptNAZ7TXAVJX4ahzEjgL725e13X9iGhK+5FplS/SicMbz9FnwoYhrpBrOwaU6As3SDjDZKD41gR+tCgPci6S9qQ96XFTOGIujj9hiWe2yr7Y9LYZ0C/Lgn3JCgj5YhL3tE3A31sLp7Lm7Uc5PrwohbIMplUqnqDt/8B00a2YABCIu/KqeFzkfYyRQi4xHINK5vk/+iYn7ePmAdAVjuiztW2m3sRvzk+03se33/jIQ7zson/Hqhn7T/4f/mtxgfoCPD5Qy55SXSX5mPeSkbVRrDbxDR3zpYKXxi4ZzrjExEyHwObjLM+eAFZkmB2IeIe9eaA197XO0QDZknuwmLSvYE8vuXpAo00sTfRG1vRzX5di0FfHfGh0Yu5NKP22QTwKAQx++DMw8x2PZbgAmNi7+n0zB+YWKd5AInJwIBLtBY0DE8/rX8gp0kNX3ZRVPPWSbQ9DCZk+ePxmLWTRfn1Uuz77Hx23KYMwBuSsO2jLJI85mpoUvjSJhOKWMf9C4mSOx6V4n15xhCqEys5AAtRr2O8aVJaUYWM0Vr9qTmUP0HPED4p1hfW2qOemAU+YXrft/gLiAI2tHTE1ze6lHgll6mvzj7PzCQdcg3reKAr82bgFlv2wyuSE8IdO46Vcg3k8JCQtB6BywUpM81K/e2aOJAYwmBe3Amoo4/NgPU0pSD0SV29q8zNARfiJqFnpWHSYBXETCFLwQ4icXjOODkvC4UEpOqJhRKm3CQsU2vr6WfWskgiUNiRxYevOlpfiY5flRO7pQCbSZPZPRkNQi1ZPoSPhyFFMN7kT90YjLgGA7YiuDMhh0MfPE501LT6RM5bFvkaTZBUInvUQFnScnAzXXo2gGN1ysBLwnoZNuKHrGF80cKpE6/Y6bb2Gb5LCysJJW5ewBkNL8Rje/fJcoLyjdLSWYlaBVuqGq8cL1n4fGcOafYhNwq0lY4cke3Dc1TXI5mOPsKNqZAvPiHnxr1YZpudYHz+PMCY/23HyQyI8WsUGeb6Z0SnRe3OyGN8XOKwFl3//fDm36DafQG8bZa4+mDagF77z2ehIRzpau/kBpe/1fvxnxdPABAYvHmOLWKVg3MtZo2GbvWO9KSe4GM/99JZ3GjUB/L7pi4LLANl125ai3qnzcG9l7MevYWeIIW6aP4r1VxbxqD3b9cc+K0MuUHO822DG9W/SuebIXalkko1ELdS20OY7+TxGBYVvld1sorkF1MSzxL0L3Pe7djtI0bSpYH074cgf/kIS6islf0zCZBSyYfhX63ncNkA4EFfXw/kMpkkSpYV1bnkamXyjNPn55TKYNkviLUX6xRGVpBjQGHmTxIj8H0EAfeMTL6POmWYXbUb7nc31CNYqO56ufraBslAudV9uiirXg/TBkGkgGMqe/ZArxf5SQrzWfZ97QS6Qp+xeOMdNO7Z7E1JznOA4AVXAdVb6o6mTZBn8HiBqjH/AKNvit3CPupwqHuceVPUBrsXuz9+EzIc07/0J+eAIN5+kKa5pVaK5oxwVTu+/E3QMtd6taNqj7TouETlohubc+QhdVo6hSgvjxKz/CXLdUyuxFUwSvACpADGcX23zV3vBgnUQ0YYQ+1qmmLslNOtXFoF2KQIwoBxfuPqk57scFmNKWOZLfhER6icZFyNzrWpxoJoC3QO/4Z0JIgDL5Js3Ki3eWbc9+8gVmwhfU4NzcP33ABs1MrHN8Omj403IxPs8x0rfBK+OobAcsex03C2z28WY2NHzm7S81PHbKPOxbd4IUsuOiXPY6vbPNmu0RN58HiXbzNW9J7WtlnmgbektCfpS+38ml7BKPs5thFcyUkEruerjccmHTlnQ+zfvD0QrjOF2YYNIsCqZFstnpTkq/O6PuwR8lSo+2IR1Xh4S9PzTXujjKXezSHLtq0tis/tYM/r9Xw/d1dv9RsJWE0gJCupD7FKejp6lWNUTYLe2WUaIT5wpRtLOm2bzc1m5B0BQFZA4OinnY8hSx4iWdteTzlj3cGZsCQMDtOfWkTN9OhSFEC1ixivNWYei5DAnso3DYeZeBlG3vOmjytZ85tG/K/RBgA6V+m4t49f3bxQPfQbbdki3suIgI3eWnykpmAtkjiXLHTLtOdXGCVOW288hU2cXJ60EgFSGO8MQRgDD1Zyp9xFbdm5vn6J03hfnvU+oOsiuxaiAs9Y66LrTs2AU/a+6BAr/Zj8xYX6Ter/YP8q8va4VUhdVbtLpxAmC8aU4+rvTKjvgpoi86sDNeACQTenXnrCp8O/S0Qu7Lht1TFx7fNpnN3d8y94Kxv2ZkoPJX91vF2FpObvYLZMQHPalqZPjqdK/NNl5vnNNvDALPFZzBSPAf6vkXb02a9YmanUoQPueEe08SnvFhkSkUNf1ef5w0fIvWuJL3x5avRIDZ6TFbPwU1S8L2SIWi3z491vXD/5sr4ZYmjiibxMzEB6buTlNOAtzP7/b4njSKmshVUCoQY11y0XeId3vJc56zlm1utg62jxsIp3yrbsJyt/VANsZzzFwLA7zY/kDZ6HKjEWrSPZP7HaxEHGaxjnS1A9soOctHirFyWXomR/vfwpYCnyUgACP/mY1qwxpNx6fmfcTrwwc3eEuKl1N14H8faDV4jlZULkyzcycWT2Ak8vhBHik/q3vbl0Da39kXfgNdLpVmEQr9gmnll+It1b2mtjyciPVsI4IFEq9E4Kvb+/vLL7Tb8yh8EdSSSB56JG+JHPrICwY/a7JVwe+dTN+SdDbA9rJb0h7Yj8ctsdC5Id1kSDS3q2JhCUMWTU1h4IjfZCbwO57D++vcC848Z4vovBWhBwJI48q7zws3fPcfLYpVktUbwv/mFy0XCEhs4/Lw1jT1D1RU4rDk8Jn9+Mm/mEndP4z6gptmqexENmORLis/A53Z2r1pi1nUZOfAlMhuMLgb6xQA07CWdUmeYvwQt3weVU//2kN568R2s++zZVHI8eW/NNy6eTAB2dip29ulnPYIWptrcarGrV1rfc4mO+k0qlhKWZfLSie81EpOaq0qUEfU1lS2K7UuMyCXyda5YWGsMb3YTSukJhQr9KROO6Vb4A2F9I0ovduTt8ZFzBDOELeJWW3dGCGOdOn0oBhx3XuNzWKO76j8diQb7QSouYNxHlP/qoCHFJAx1iyxyaGPlIbOVM9L546+c5hwuVELx9w1q/OY7dSUAaT4Jy+/mfpLw+FOZ4tQnfbx+1qvHnrSLPX7AKWdKfEv/yyJcnrydNRrRO4oLKXjbQHPFqiJCDLt4wKDBZn8jg0Le+bPyHteDNkFoiJwxzUZkFK9zo0pfS4braJax8rpVVxqmVheiNkPWDoxU3x4e6e/qRVfqUMopAXzk3tkuEP38SOkV3/GjX/qbwXrFkxYCs7/yGJHMvASlF1ParsN0/ozSfzabm63DFg5MMmoCSa5iN7Efi6KK2zyZ90ayThvnH5Xg4cG3PSps2snqhfDtNMKfMS8I4Uwz5iAb7pv/mP10y9KOtT46lVifzipGU15S8qgbesoClT4JOQ+e7C5gw6Op2kOQAMbXfvek3ITjanz5cWKi3XNDpGr3JER0zSd8zj2OwDm4+Hu0bI6qQn9bOWHl2IM8/PXXViPQfK7FaLXFK7gEuU31P6jNx6kjTGAdzasaG7hQMNrylwje01/QuiunPH5uCAHHAL/Gc8dhTUjlbNMwmPdteH502CqjMCLkz0BxGDj+W49CD3ttUAxkr/+a0ZI+H/ZIyGl612efK9joq/e4TU1nEXbs6LNwWPtEIB5lcwFYHHNAW7kS3yORKYe5i8N+s14eyopUfOOkc08GVH75RFhSIZvPJgETr9iT2PU3c55wJPEKA/0dzIl3r1MVKdnSgjQK504SmnYzA2zhz01eRdKFPPIFphjg+uBSDfomh83xCtHAsJduAAAA==", validate=True)
assert hashlib.sha256(royal_icon).hexdigest() == "62e7fa76f5cecc2520ad7dea51d0fdcb1b23764d5c0f1e208dca84b33a758a56", "Royal icon asset integrity"
royal_asset = root / "app/src/main/res/drawable-nodpi/suzune_royal_icon.webp"
royal_asset.parent.mkdir(parents=True, exist_ok=True)
royal_asset.write_bytes(royal_icon)
replace("app/src/main/AndroidManifest.xml", 'android:icon="@mipmap/ic_launcher"', 'android:icon="@drawable/suzune_royal_icon"')
replace("app/src/main/AndroidManifest.xml", 'android:roundIcon="@mipmap/ic_launcher_round"', 'android:roundIcon="@drawable/suzune_royal_icon"')
replace(app+"ui/main/SuzuneSplitShortcuts.kt", "R.mipmap.ic_launcher", "R.drawable.suzune_royal_icon")
print("v0.9.15 approved Suzune launcher art applied.")

# v0.9.16: compact Suzune controls in landscape, with independent dock state.
# Reuse the real existing start/pause/stop/full-stop handlers, not a second runner.
replace(overlay_path, "    private var portraitPanel: android.widget.LinearLayout? = null",
    """    private var portraitPanel: android.widget.LinearLayout? = null
    private var panelLandscape: Boolean? = null""")
replace(overlay_path, "        portraitPanel = null\n        portraitSkinEnabled = null",
    "        portraitPanel = null\n        panelLandscape = null\n        portraitSkinEnabled = null")
replace(overlay_path, "        if (portraitOwner !== owner) hidePortraitControls()",
    """        val landscape = display.metrics.let { it.widthPixels >= it.heightPixels }
        if (portraitOwner !== owner || panelLandscape != landscape) hidePortraitControls()""")
replace(overlay_path, "            portraitPanel = panel\n            portraitPlay = play",
    "            portraitPanel = panel\n            panelLandscape = landscape\n            portraitPlay = play")
replace(overlay_path,
    "        if (portrait && io.github.fate_grand_automata.accessibility.SplitTarget.nativeMode(prefsCore.gameAreaMode.get())) {",
    """        if ((portrait && io.github.fate_grand_automata.accessibility.SplitTarget.nativeMode(prefsCore.gameAreaMode.get())) ||
            (!portrait && prefsCore.suzuneCharacterControls.get())) {""")
replace(overlay_path,
    '        val dockPrefs = service.getSharedPreferences("suzune_mini_bar", android.content.Context.MODE_PRIVATE)',
    '''        val dockPrefs = service.getSharedPreferences(
            if (landscape) "suzune_mini_bar_landscape" else "suzune_mini_bar",
            android.content.Context.MODE_PRIVATE)''')
replace(overlay_path, '        var folded = dockPrefs.getBoolean("folded", false)',
    '        var folded = dockPrefs.getBoolean("folded", landscape)')
replace(overlay_path, '        var rightDock = dockPrefs.getBoolean("right", true)',
    '        var rightDock = dockPrefs.getBoolean("right", !landscape)')
replace(overlay_path, """            val lp = button.layoutParams
            panel.removeView(button)""",
    """            val lp = button.layoutParams
            if (landscape && lp is android.widget.LinearLayout.LayoutParams) {
                lp.width = dp(36)
                lp.height = dp(36)
            }
            panel.removeView(button)""")
replace(overlay_path, """            drag.layoutParams = android.widget.LinearLayout.LayoutParams(
                dp(if (folded) 20 else 32), dp(if (folded) 48 else 44))""",
    """            drag.layoutParams = android.widget.LinearLayout.LayoutParams(
                dp(if (landscape) 34 else if (folded) 20 else 32),
                dp(if (landscape) 36 else if (folded) 48 else 44))""")
replace(app+"runner/SuzuneControlButton.kt", '            "↕", "▶" -> 0',
    '            "↕", "▶", "‹", "›" -> 0')
# Poll the custom landscape panel so the icons reflect running/paused state.
replace(controller, "                    if (portrait && shouldDisplayPlayButton()) overlay.show()",
    "                    if (shouldDisplayPlayButton()) overlay.show()")
# The existing preference chooses the themed panel on landscape; turning it off
# restores the upstream UI. Portrait remains usable with ordinary symbols.
for lang in ["","-ja"]:
    old = "分割画面の操作ボタンを涼音ちゃんのイラストに変更。OFFで従来の記号表示に戻ります。" if lang else "Use Suzune character icons on the split-screen controls. Turn off to restore the original symbols."
    new = "縦・横画面の操作ボタンを涼音ちゃんに変更。横画面は小型収納バー。OFFで横画面は標準FGAに戻ります。" if lang else "Use Suzune controls in portrait and landscape. Landscape uses a compact dock; off restores standard FGA controls."
    replace("app/src/main/res/values"+lang+"/suzune_character_controls.xml",old,new)
print("v0.9.16 compact landscape Suzune controls applied.")

# v0.9.17: W-mode prerequisites; validate independent FGO panes before dual execution.
# This is a read-only connection test, not a second automation engine.
replace(prefs+"PrefsCore.kt", '    val storySkip = maker.bool("story_skip")',
    '''    val suzuneDualPaneProbe = maker.bool("suzune_dual_pane_probe", false)
    val storySkip = maker.bool("story_skip")''')
replace(app+"accessibility/SplitTarget.kt", "    private fun candidates(): List<Target> {",
    """    data class DualPanes(val top: Target, val bottom: Target)

    /** Detect both windows without modifying the active single-script target. */
    fun inspectDualPanes(): DualPanes {
        val all = candidates()
        val top = all.filter { it.rect.top <= it.height - it.rect.bottom }
        val bottom = all.filter { it.rect.top > it.height - it.rect.bottom }
        check(top.size == 1 && bottom.size == 1) { "上下にFGOが1画面ずつ必要です" }
        val a = top.single()
        val b = bottom.single()
        check(a.id != b.id && a.rect.bottom <= b.rect.top &&
            a.width == b.width && a.height == b.height) { "上下の画面範囲が重複しています" }
        return DualPanes(a.copy(rect = Rect(a.rect)), b.copy(rect = Rect(b.rect)))
    }

    fun dualPaneStillPresent(expected: Target): Boolean = candidates().any {
        it.id == expected.id && it.pkg == expected.pkg &&
            it.rect == expected.rect && it.width == expected.width && it.height == expected.height
    }

    private fun candidates(): List<Target> {""")
replace(app+"ui/main/SuzuneHomeCard.kt",
    "            prefs.suzuneDance.SwitchPreference(",
    """            prefs.suzuneDualPaneProbe.SwitchPreference(
                title = "Wモード準備（接続テスト）",
                summary = "上下にFGOを配置し、ミニバーのWを押すと2画面を別々に撮影できるか確認します。同時周回は開発中。",
                enabled = Build.VERSION.SDK_INT >= 34 && !runnerActive
            )
            prefs.suzuneDance.SwitchPreference(""")
replace(overlay_path, "    private var portraitCapture: android.widget.Button? = null",
    """    private var portraitCapture: android.widget.Button? = null
    private var portraitWCheck: android.widget.Button? = null""")
replace(overlay_path, "        portraitCapture = null",
    """        portraitCapture = null
        portraitWCheck = null""")
replace(overlay_path, "        refreshDancingMascot()\n        val panel = portraitPanel",
    """        refreshDancingMascot()
        portraitWCheck?.apply {
            visibility = if (prefsCore.suzuneDualPaneProbe.get() &&
                android.os.Build.VERSION.SDK_INT >= 34 &&
                this@ScriptRunnerOverlay.display.metrics.let { it.widthPixels < it.heightPixels } &&
                scriptManager.scriptState is ScriptState.Stopped)
                android.view.View.VISIBLE else android.view.View.GONE
            isEnabled = uiStateHolder.isPlayButtonEnabled &&
                !io.github.fate_grand_automata.accessibility.DualPaneProbe.busy
        }
        val panel = portraitPanel""")
replace(overlay_path, "        // A GONE group shrinks the actual accessibility-overlay window rather",
    """        val wCheck = makeButton("W").apply {
            contentDescription = "Wモード接続テスト（自動操作なし）"
            visibility = android.view.View.GONE
            setOnClickListener {
                if (scriptManager.scriptState is ScriptState.Stopped &&
                    uiStateHolder.isPlayButtonEnabled) {
                    io.github.fate_grand_automata.accessibility.DualPaneProbe.run {
                        refreshPortraitButtons()
                    }
                    refreshPortraitButtons()
                }
            }
        }
        panel.addView(wCheck, android.widget.LinearLayout.LayoutParams(dp(44), dp(44)))
        // A GONE group shrinks the actual accessibility-overlay window rather""")
replace(overlay_path, "            portraitCapture = capture",
    """            portraitCapture = capture
            portraitWCheck = wCheck""")
add(app+"accessibility/DualPaneProbe.kt", r'''package io.github.fate_grand_automata.accessibility

import android.accessibilityservice.AccessibilityService
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.annotation.RequiresApi
import java.util.concurrent.atomic.AtomicBoolean
import timber.log.Timber

/** Read-only, user-initiated window capture test. No taps, no saved images. */
internal object DualPaneProbe {
    private val testing = AtomicBoolean(false)
    val busy: Boolean get() = testing.get()

    fun run(onFinished: () -> Unit) {
        val service = TapperService.instance ?: return
        if (Build.VERSION.SDK_INT < 34 || !testing.compareAndSet(false, true)) return
        captureBoth(service, onFinished)
    }

    @RequiresApi(34)
    private fun captureBoth(service: AccessibilityService, onFinished: () -> Unit) {
        val handler = Handler(Looper.getMainLooper())
        val finished = AtomicBoolean(false)
        fun finish(message: String) {
            if (!finished.compareAndSet(false, true)) return
            testing.set(false)
            Timber.i("W pane test: %s", message)
            Toast.makeText(service, message, Toast.LENGTH_LONG).show()
            onFinished()
        }
        val pair = runCatching { SplitTarget.inspectDualPanes() }.getOrElse {
            finish("Wテスト失敗： " + (it.message ?: "2画面を確認できません"))
            return
        }
        handler.postDelayed({ finish("Wテスト：撮影応答がありません") }, 8000L)
        fun capture(target: SplitTarget.Target, label: String, next: () -> Unit) {
            if (finished.get()) return
            if (!SplitTarget.dualPaneStillPresent(target)) {
                finish("Wテスト失敗：" + label + "画面が移動しました")
                return
            }
            try {
                service.takeScreenshotOfWindow(target.id, service.mainExecutor,
                    object : AccessibilityService.TakeScreenshotCallback {
                        override fun onFailure(errorCode: Int) {
                            finish("Wテスト失敗：" + label + "撮影エラー " + errorCode)
                        }
                        override fun onSuccess(result: AccessibilityService.ScreenshotResult) {
                            val buffer = result.hardwareBuffer
                            val valid = try {
                                SplitTarget.dualPaneStillPresent(target) &&
                                    buffer.width == target.rect.width() &&
                                    buffer.height == target.rect.height()
                            } catch (_: Exception) { false } finally { buffer.close() }
                            if (finished.get()) return
                            if (valid) next()
                            else finish("Wテスト失敗：" + label + "画面の範囲が不一致")
                        }
                    })
            } catch (e: Exception) {
                finish("Wテスト失敗：" + label + " " + (e.message ?: e.javaClass.simpleName))
            }
        }
        capture(pair.top, "上") {
            // Accessibility screenshots have an OS rate limit; do not issue them at once.
            handler.postDelayed({
                capture(pair.bottom, "下") {
                    if (SplitTarget.dualPaneStillPresent(pair.top) &&
                        SplitTarget.dualPaneStillPresent(pair.bottom)) {
                        finish("Wテスト成功：上下のFGOを別々に撮影できました")
                    } else finish("Wテスト失敗：画面配置が変化しました")
                }
            }, 700L)
        }
    }
}''')
print("v0.9.17 dual-pane detection and read-only window capture probe applied.")

# v0.9.18: make split shortcuts start-only, survive navigation and permission flows.
# A shortcut must never accidentally toggle an already started service off.
replace(main_vm, "    private val oncePerActivityStart = AtomicBoolean(false)",
    """    var splitStartOnly = false

    private val oncePerActivityStart = AtomicBoolean(false)""")
replace(main_activity, "        vm.splitLaunchRequest.value = mode",
    """        vm.splitStartOnly = true
        vm.splitLaunchRequest.value = mode""")
replace(app+"ui/main/FgaApp.kt", """    /*
     * Anything above the start destination""",
    """    val splitRequest = vm.splitLaunchRequest.value
    androidx.compose.runtime.LaunchedEffect(splitRequest) {
        if (splitRequest != null && !vm.prefs.isOnboardingRequired() &&
            backStack.lastOrNull() != Route.Home) {
            backStack.clear()
            backStack.add(Route.Home)
        }
    }

    /*
     * Anything above the start destination""")
replace(main_screen, "            startMediaProjection = { startMediaProjection.launch() }",
    """            startMediaProjection = { startMediaProjection.launch() },
            startOnly = vm.splitStartOnly""")
replace(main_screen, """    startMediaProjection: () -> Unit
) {""",
    """    startMediaProjection: () -> Unit,
    startOnly: Boolean = false
) {""")
replace(main_screen, """    if (ScriptRunnerService.serviceStarted.value) {
        ScriptRunnerService.stopService(context)
    } else {""",
    """    if (ScriptRunnerService.serviceStarted.value) {
        if (!startOnly) ScriptRunnerService.stopService(context)
    } else {""")
replace(main_screen, """        if (ScriptRunnerService.serviceStarted.value) {
            android.widget.Toast.makeText(context, "実行中のFGAを停止してから上下を変更してください。",
                android.widget.Toast.LENGTH_SHORT).show()
            return
        }
        vm.prefsCore.gameAreaMode.set(mode)
        toggleOverlayService()""",
    """        vm.splitStartOnly = true
        if (ScriptRunnerService.serviceStarted.value) {
            if (vm.prefsCore.gameAreaMode.get() != mode) {
                android.widget.Toast.makeText(context, "FGAサービスを停止してから上下を変更してください。",
                    android.widget.Toast.LENGTH_LONG).show()
            }
            return
        }
        vm.prefsCore.gameAreaMode.set(mode)
        toggleOverlayService()""")
replace(main_screen, """        if (vm.splitLaunchRequest.value == null && (toggling || vm.autoStartService)) {
            toggleOverlayService()
        }""",
    """        if (vm.splitLaunchRequest.value == null &&
            (toggling || (!vm.splitStartOnly && vm.autoStartService))) {
            toggleOverlayService()
        }""")
replace(main_screen, "        toggleOverlayService = { toggleOverlayService() },",
    """        toggleOverlayService = {
            vm.splitStartOnly = false
            toggleOverlayService()
        },""")
replace(app+"ui/main/SuzuneSplitShortcuts.kt",
    "            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK",
    "            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP")
print("v0.9.18 start-only split shortcuts and navigation recovery applied.")

# v0.9.19: request actual Android split-screen placement from quick launch.
# LAUNCH_ADJACENT requests a split but cannot dictate the primary/secondary stage.
# Existing target validation remains authoritative. No privileged shell or blind UI taps.
replace("app/src/main/AndroidManifest.xml", "    <application\n",
    '''    <queries>
        <package android:name="com.aniplex.fategrandorder" />
    </queries>

    <application
''')
replace(main_vm, "    var splitStartOnly = false",
    """    var splitStartOnly = false
    val pendingAdjacentLaunch = androidx.compose.runtime.mutableStateOf<io.github.fate_grand_automata.prefs.core.GameAreaMode?>(null)""")
replace(main_screen, """        vm.prefsCore.gameAreaMode.set(mode)
        toggleOverlayService()""",
    """        vm.prefsCore.gameAreaMode.set(mode)
        vm.pendingAdjacentLaunch.value = mode
        toggleOverlayService()""")
replace(main_screen, """        vm.onStartMediaProjectionResult(context, it)
    }""",
    """        if (it == null) vm.pendingAdjacentLaunch.value = null
        vm.onStartMediaProjectionResult(context, it)
    }""")
replace(main_screen, """    val overlayServiceStarted by ScriptRunnerService.serviceStarted
    val accessibilityServiceStarted by TapperService.serviceStarted""",
    """    val overlayServiceStarted by ScriptRunnerService.serviceStarted
    val accessibilityServiceStarted by TapperService.serviceStarted
    val adjacentRequest by vm.pendingAdjacentLaunch
    androidx.compose.runtime.LaunchedEffect(overlayServiceStarted, adjacentRequest) {
        val mode = adjacentRequest ?: return@LaunchedEffect
        if (!overlayServiceStarted) return@LaunchedEffect
        kotlinx.coroutines.delay(500)
        if (!ScriptRunnerService.serviceStarted.value || vm.pendingAdjacentLaunch.value != mode)
            return@LaunchedEffect
        vm.pendingAdjacentLaunch.value = null
        SuzuneAdjacentLaunch.request(context, mode)
    }""")
replace(main_screen, """            vm.splitStartOnly = false
            toggleOverlayService()""",
    """            vm.splitStartOnly = false
            vm.pendingAdjacentLaunch.value = null
            toggleOverlayService()""")
replace(main_screen, 'Text("FGOを配置した側を選択して、FGAを起動します。",',
    'Text("FGAを起動してFGOの分割配置を要求します。上下の位置は端末によって入れ替えが必要です。",')
add(app+"ui/main/SuzuneAdjacentLaunch.kt", r'''package io.github.fate_grand_automata.ui.main

import android.app.Activity
import android.content.Context
import android.content.ContextWrapper
import android.content.Intent
import android.os.Build
import android.widget.Toast
import io.github.fate_grand_automata.prefs.core.GameAreaMode
import timber.log.Timber

internal object SuzuneAdjacentLaunch {
    private fun activity(context: Context): Activity? {
        var current = context
        while (current is ContextWrapper) {
            if (current is Activity) return current
            val base = current.baseContext
            if (base === current) return null
            current = base
        }
        return current as? Activity
    }

    fun request(context: Context, mode: GameAreaMode) {
        val host = activity(context) ?: return
        if (host.isFinishing || host.isDestroyed) return
        if (host.isInMultiWindowMode) {
            // Do not tear down an already split task.
            Toast.makeText(host, "分割画面のFGOを指定した側に配置してください。", Toast.LENGTH_LONG).show()
            return
        }
        if (Build.VERSION.SDK_INT < 32) {
            Toast.makeText(host, "端末の分割画面メニューからFGOを配置してください。", Toast.LENGTH_LONG).show()
            return
        }
        val launch = host.packageManager.getLaunchIntentForPackage("com.aniplex.fategrandorder")
        if (launch == null) {
            Toast.makeText(host, "日本版FGOを確認できません。手動で分割してください。", Toast.LENGTH_LONG).show()
            return
        }
        try {
            launch.flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_LAUNCH_ADJACENT
            host.startActivity(launch)
            val side = if (mode == GameAreaMode.SplitTop) "上" else "下"
            Toast.makeText(host, "分割起動を要求しました。FGOが" + side +
                "側でなければ上下を入れ替えてから周回を開始してください。", Toast.LENGTH_LONG).show()
        } catch (e: Exception) {
            Timber.w(e, "Adjacent FGO launch unavailable")
            Toast.makeText(host, "分割起動に失敗しました。端末の分割メニューを利用してください。", Toast.LENGTH_LONG).show()
        }
    }
}''')
print("v0.9.19 actual adjacent FGO launch request applied.")

# v0.9.20: portrait dock is a vertical column; landscape stays horizontal.
# Keep the existing window, real action listeners and saved orientation-specific state.
replace(overlay_path, """        val panel = android.widget.LinearLayout(owner).apply {
            orientation = android.widget.LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(2), 0, dp(2), 0)""",
    """        val panel = android.widget.LinearLayout(owner).apply {
            orientation = if (landscape) android.widget.LinearLayout.HORIZONTAL else android.widget.LinearLayout.VERTICAL
            gravity = if (landscape) Gravity.CENTER_VERTICAL else Gravity.CENTER_HORIZONTAL
            if (landscape) setPadding(dp(2), 0, dp(2), 0)
            else setPadding(0, dp(2), 0, dp(2))""")
replace(overlay_path, """        val controls = android.widget.LinearLayout(owner).apply {
            orientation = android.widget.LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }""",
    """        val controls = android.widget.LinearLayout(owner).apply {
            orientation = if (landscape) android.widget.LinearLayout.HORIZONTAL else android.widget.LinearLayout.VERTICAL
            gravity = if (landscape) Gravity.CENTER_VERTICAL else Gravity.CENTER_HORIZONTAL
        }""")
replace(overlay_path, """            if (landscape && lp is android.widget.LinearLayout.LayoutParams) {
                lp.width = dp(36)
                lp.height = dp(36)
            }""",
    """            if (lp is android.widget.LinearLayout.LayoutParams) {
                lp.width = dp(if (landscape) 36 else 44)
                lp.height = dp(if (landscape) 36 else 44)
            }""")
replace(overlay_path, """                dp(if (landscape) 34 else if (folded) 20 else 32),
                dp(if (landscape) 36 else if (folded) 48 else 44))""",
    """                dp(if (landscape) 34 else if (folded) 24 else 44),
                dp(if (landscape) 36 else if (folded) 48 else 32))""")
replace(overlay_path, "            val index = if (rightDock) 1 else 0",
    "            val index = if (!landscape || rightDock) 1 else 0")
# Re-snap when optional focus/capture/W controls change the panel height.
replace(overlay_path, "            panel.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ -> refreshPortraitBounds() }",
    """            panel.addOnLayoutChangeListener { _, _, _, _, _, _, _, _, _ ->
                refreshPortraitBounds()
                panel.post {
                    if (panel.isAttachedToWindow && !moving) snapToEdge()
                }
            }""")
print("v0.9.20 vertical portrait Suzune dock applied.")

# v0.9.21: actual alternating W farming, using one complete battle per pane.
# Never run two script threads against the singleton SplitTarget. Rebuild the
# script component at each verified run boundary. A failed leg stops both.
replace(scripts+"modules/Battle.kt", "    init {\n        prefs.stopAfterThisRun = false",
    """    var suzuneYieldAfterOneRun = false
    var suzuneYielded = false
        private set

    init {
        prefs.stopAfterThisRun = false""")
replace(scripts+"modules/Battle.kt", """            throw AutoBattle.BattleExitException(AutoBattle.ExitReason.LimitRuns(state.runs))
        }
    }""",
    """            throw AutoBattle.BattleExitException(AutoBattle.ExitReason.LimitRuns(state.runs))
        }

        if (suzuneYieldAfterOneRun && state.runs >= 1) {
            suzuneYielded = true
            throw AutoBattle.BattleExitException(AutoBattle.ExitReason.StopAfterThisRun)
        }
    }""")
replace(scripts+"entrypoints/AutoBattle.kt", "    private var isContinuing = false",
    """    fun enableSuzuneWLeg() { battle.suzuneYieldAfterOneRun = true }
    val suzuneWLegFinished: Boolean get() = battle.suzuneYielded

    // Only enter W mode from a recognized quest menu or repeat confirmation.
    fun suzuneWReady(): Boolean = useSameSnapIn {
        isInMenu() || isRepeatScreen()
    }

    private var isContinuing = false""")
replace(projection_path, "    val mascotCaptureReady: Boolean",
    """    val suzuneDualCaptureReady: Boolean
        get() = nativeScreen && !appOnly && !closed.get()

    val mascotCaptureReady: Boolean""")
manager_path = app+"runner/ScriptManager.kt"
replace(manager_path, "    val canStartScript: Boolean\n        get() = scriptState is ScriptState.Stopped && uiStateHolder.isPlayButtonEnabled",
    """    private class WSession(
        val capture: io.github.fate_grand_automata.imaging.MediaProjectionScreenshotService,
        val builder: ScriptComponentBuilder,
        val panes: io.github.fate_grand_automata.accessibility.SplitTarget.DualPanes
    ) {
        var top = true
        var topRuns = 0
        var bottomRuns = 0
        var battle: AutoBattle? = null
    }

    @Volatile private var wSession: WSession? = null

    val canStartScript: Boolean
        get() = wSession == null && scriptState is ScriptState.Stopped && uiStateHolder.isPlayButtonEnabled

    fun startSuzuneW(
        capture: ScreenshotService?,
        builder: ScriptComponentBuilder
    ) {
        if (!canStartScript) return
        val projection = capture as? io.github.fate_grand_automata.imaging.MediaProjectionScreenshotService
        val target = io.github.fate_grand_automata.accessibility.SplitTarget
        val panes = try {
            check(projection?.suzuneDualCaptureReady == true) {
                "W周回はFGO単体キャプチャをOFFにして、画面全体の共有を選んでください"
            }
            check(!preferences.recordScreen) { "W周回では録画をOFFにしてください" }
            val pair = target.inspectDualPanes()
            val server = GameServers.fromPackageName(pair.top.pkg)
            check(server != null && server == GameServers.fromPackageName(pair.bottom.pkg)) {
                "W周回は同じサーバー・同じ種類のFGOを上下に配置してください"
            }
            preferences.gameServer = checkNotNull(server)
            check(!preferences.selectedServerConfigPref.shouldLimitRuns) {
                "W周回では通常の周回数制限をOFFにしてください"
            }
            pair
        } catch (e: Exception) {
            Toast.makeText(service, e.message ?: "W周回を開始できません", Toast.LENGTH_LONG).show()
            return
        }
        val session = WSession(checkNotNull(projection), builder, panes)
        wSession = session
        uiStateHolder.isPlayButtonEnabled = false
        scope.launch { startWLeg(session) }
    }

    private suspend fun startWLeg(session: WSession) {
        val target = io.github.fate_grand_automata.accessibility.SplitTarget
        try {
            check(wSession === session && session.capture.suzuneDualCaptureReady) {
                "W周回の画面共有が終了しました"
            }
            check(target.dualPaneStillPresent(session.panes.top) &&
                target.dualPaneStillPresent(session.panes.bottom)) { "FGOの上下配置が変わりました" }
            val mode = if (session.top)
                io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitTop
            else io.github.fate_grand_automata.prefs.core.GameAreaMode.SplitBottom
            target.bind(mode)
            val expected = if (session.top) session.panes.top else session.panes.bottom
            check(target.validate() == expected) { "対象FGOが切り替わりました" }
            val component = session.builder.screenshotService(session.capture).build()
            val entry = EntryPoints.get(component, ScriptEntryPoint::class.java)
            releaseOcrService()
            ocrService = entry.ocrService()
            val battle = entry.battle()
            check(withContext(Dispatchers.Default) { battle.suzuneWReady() }) {
                "上下とも周回するクエスト一覧または連続出撃確認画面にしてください"
            }
            check(wSession === session) { "W周回を停止しました" }
            session.battle = battle
            target.exitManager = entry.exitManager()
            target.typingPriority = prefsCore.suzuneTypingPriority.get()
            battle.enableSuzuneWLeg()
            Timber.i("W farming: %s; top=%d bottom=%d", if (session.top) "top" else "bottom",
                session.topRuns, session.bottomRuns)
            runEntryPoint(session.capture) { battle }
            uiStateHolder.isPlayButtonEnabled = true
        } catch (e: Exception) {
            if (wSession === session) wSession = null
            target.clear()
            imageLoader.clearSupportCache()
            releaseOcrService()
            scriptState = ScriptState.Stopped
            uiStateHolder.uiState = ScriptRunnerUIState.Idle
            uiStateHolder.isPlayButtonEnabled = true
            Timber.w(e, "W farming stopped")
            if (e !is kotlinx.coroutines.CancellationException)
                messageBox.show("W周回停止", e.message ?: e.javaClass.simpleName)
        }
    }""")
replace(manager_path, """    private fun onScriptExit(e: Exception) = scope.launch {
        uiStateHolder.uiState = ScriptRunnerUIState.Idle""",
    """    private fun onScriptExit(e: Exception) = scope.launch {
        val session = wSession
        if (session != null && session.battle?.suzuneWLegFinished == true &&
            e is AutoBattle.ExitException && e.reason is AutoBattle.ExitReason.StopAfterThisRun &&
            scriptState is ScriptState.Started) {
            if (session.top) session.topRuns++ else session.bottomRuns++
            session.top = !session.top
            session.battle = null
            uiStateHolder.isPlayButtonEnabled = false
            imageLoader.clearSupportCache()
            releaseOcrService()
            io.github.fate_grand_automata.accessibility.SplitTarget.clear()
            val old = scriptState as? ScriptState.Started
            if (old != null) scriptState = ScriptState.Stopping(old)
            delay(250.milliseconds)
            scriptState = ScriptState.Stopped
            if (wSession === session) {
                startWLeg(session)
            } else {
                uiStateHolder.uiState = ScriptRunnerUIState.Idle
                uiStateHolder.isPlayButtonEnabled = true
            }
            return@launch
        }
        wSession = null
        uiStateHolder.uiState = ScriptRunnerUIState.Idle""")
replace(manager_path, """    fun stopScript() {
        scriptState.let""",
    """    fun stopScript() {
        wSession = null
        scriptState.let""")
replace(overlay_path, """            contentDescription = "Wモード接続テスト（自動操作なし）"
            visibility = android.view.View.GONE
            setOnClickListener {
                if (scriptManager.scriptState is ScriptState.Stopped &&
                    uiStateHolder.isPlayButtonEnabled) {
                    io.github.fate_grand_automata.accessibility.DualPaneProbe.run {
                        refreshPortraitButtons()
                    }
                    refreshPortraitButtons()
                }
            }""",
    """            contentDescription = "W周回開始（上下1戦ずつ交互・長押しで接続テスト）"
            visibility = android.view.View.GONE
            setOnClickListener {
                scriptManager.startSuzuneW(screenshotServiceHolder.screenshotService, scriptComponentBuilder)
                refreshPortraitButtons()
            }
            setOnLongClickListener {
                if (scriptManager.canStartScript) {
                    io.github.fate_grand_automata.accessibility.DualPaneProbe.run {
                        refreshPortraitButtons()
                    }
                    refreshPortraitButtons()
                }
                true
            }""")
replace(overlay_path, """            isEnabled = uiStateHolder.isPlayButtonEnabled &&
                !io.github.fate_grand_automata.accessibility.DualPaneProbe.busy""",
    """            isEnabled = scriptManager.canStartScript &&
                !io.github.fate_grand_automata.accessibility.DualPaneProbe.busy""")
replace(app+"ui/main/SuzuneHomeCard.kt", 'title = "Wモード準備（接続テスト）",',
    'title = "W周回（上下交互・試験版）",')
replace(app+"ui/main/SuzuneHomeCard.kt",
    'summary = "上下にFGOを配置し、ミニバーのWを押すと2画面を別々に撮影できるか確認します。同時周回は開発中。",',
    'summary = "同じ種類のFGOを上下に配置し、同じバトル設定で1戦ずつ交互に周回。単体キャプチャ・録画・周回数制限はOFF。W長押しで接続テスト。",')
print("v0.9.21 alternating W farming implemented (not parallel).")

# v0.9.22: reference-art mascot with selectable frame rate.
# Sprite pixels are copied from the approved dance reference, not redrawn.
dance_payload = base64.b64decode((Path(__file__).parent/"dance.webp.b64").read_text().strip(), validate=True)
assert hashlib.sha256(dance_payload).hexdigest() == "bc0ce28172e8a90fada3f5fbb6204c7a09ef2de1f27116f83d6bc31864e30735", "Dance sprite integrity"
dance_asset = root/"app/src/main/res/drawable-nodpi/suzune_dance_sprite.webp"
dance_asset.write_bytes(dance_payload)

replace(prefs+"PrefsCore.kt", '    val suzuneDanceSize = maker.int("suzune_dance_size", 72)',
    '''    val suzuneDanceSize = maker.int("suzune_dance_size", 72)
    val suzuneDanceQuality = maker.int("suzune_dance_quality", 2)''')
replace(app+"ui/more/BattleGroup.kt", """    item {
        prefs.suzuneDanceSide.SingleSelectChipPreference(""",
    """    item {
        prefs.suzuneDanceQuality.SingleSelectChipPreference(
            title = "ダンスの画質・動き",
            entries = mapOf(0 to "軽量", 1 to "標準", 2 to "高品質")
        )
    }
    item {
        prefs.suzuneDanceSide.SingleSelectChipPreference(""")
replace(overlay_path, "            prefsCore.suzuneDanceSide.get() == 1, ::mascotAllowed)",
    "            prefsCore.suzuneDanceSide.get() == 1, prefsCore.suzuneDanceQuality.get(), ::mascotAllowed)")
dance_path = app+"runner/SuzuneDanceOverlay.kt"
replace(dance_path, "fun show(context: Context, pane: Rect, sizeDp: Int, right: Boolean, allowed: () -> Boolean)",
    "fun show(context: Context, pane: Rect, sizeDp: Int, right: Boolean, quality: Int, allowed: () -> Boolean)")
replace(dance_path, "        val existing = view\n        if (existing != null",
    "        val existing = view\n        existing?.quality = quality\n        if (existing != null")
replace(dance_path, "                val fresh = SuzuneDanceView(context, allowed)",
    "                val fresh = SuzuneDanceView(context, allowed).apply { this.quality = quality }")
# Replace only the old prototype drawing class; leave the window lifecycle untouched.
p = root/dance_path
s = p.read_text(encoding="utf-8")
marker = "internal class SuzuneDanceView(context: Context, private val allowed: () -> Boolean) : View(context) {"
assert s.count(marker) == 1
s = s[:s.index(marker)] + r'''internal class SuzuneDanceView(context: Context, private val allowed: () -> Boolean) : View(context) {
    private val sprite = android.graphics.BitmapFactory.decodeResource(
        resources, io.github.fate_grand_automata.R.drawable.suzune_dance_sprite
    )
    private val paint = Paint(Paint.ANTI_ALIAS_FLAG or Paint.FILTER_BITMAP_FLAG)
    private val source = Rect()
    private val dest = RectF()
    private val start = SystemClock.uptimeMillis()
    private var stopped = false
    var quality = 2
        set(value) {
            val next = value.coerceIn(0, 2)
            if (field == next) return
            field = next
            if (isAttachedToWindow && !stopped) {
                removeCallbacks(tick)
                post(tick)
            }
        }

    private val tick = object : Runnable {
        override fun run() {
            if (stopped || !isAttachedToWindow) return
            val visible = windowVisibility == VISIBLE && isShown
            if (visible) invalidate()
            postDelayed(this, if (!visible) 500L else when (quality) {
                0 -> 250L
                1 -> 83L
                else -> 33L
            })
        }
    }

    init {
        importantForAccessibility = IMPORTANT_FOR_ACCESSIBILITY_NO
        isClickable = false
        isFocusable = false
        setBackgroundColor(Color.TRANSPARENT)
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        stopped = false
        removeCallbacks(tick)
        post(tick)
    }
    fun stopAnimation() {
        stopped = true
        removeCallbacks(tick)
    }
    override fun onDetachedFromWindow() {
        stopAnimation()
        super.onDetachedFromWindow()
    }

    override fun onDraw(c: Canvas) {
        super.onDraw(c)
        if (stopped || !allowed()) return
        val image = sprite ?: return
        val fw = image.width / 2
        if (fw < 1 || image.height < 1) return
        val elapsed = SystemClock.uptimeMillis() - start
        val cycle = (elapsed % 1200L).toFloat() / 1200f
        val phase = cycle * 2.0 * Math.PI
        val swing = sin(phase).toFloat()
        val bounce = abs(sin(phase * 2)).toFloat()
        val frame = if (cycle < 0.5f) 0 else 1
        source.set(frame * fw, 0, (frame + 1) * fw, image.height)

        val size = minOf(width.toFloat() / fw, height.toFloat() / image.height) * 0.88f
        val dw = fw * size
        val dh = image.height * size
        val cx = width / 2f
        val cy = height / 2f
        dest.set(cx - dw / 2, cy - dh / 2, cx + dw / 2, cy + dh / 2)
        val motion = if (quality == 0) 0.35f else 1f
        c.save()
        c.translate(swing * width * 0.025f * motion, -bounce * height * 0.045f * motion)
        c.rotate(swing * 7f * motion, cx, cy)
        c.scale(1f + bounce * 0.018f * motion, 1f - bounce * 0.018f * motion, cx, cy)
        c.drawBitmap(image, source, dest, paint)
        c.restore()
        if (quality == 2) {
            paint.color = 0xFFE8B9E9.toInt()
            paint.alpha = (100 + 120 * bounce).toInt().coerceIn(0, 255)
            paint.textSize = width * 0.16f
            c.drawText("♪", width * 0.05f, height * (0.28f - bounce * 0.06f), paint)
            paint.alpha = 255
        }
    }
}
'''
p.write_text(s, encoding="utf-8")
replace(app+"ui/main/SuzuneHomeCard.kt", "    val dance by prefs.suzuneDance.remember()",
    """    val dance by prefs.suzuneDance.remember()
    val quality by prefs.suzuneDanceQuality.remember()""")
replace(app+"ui/main/SuzuneHomeCard.kt", "                    factory = { SuzuneDanceView(it) { true } },",
    """                    factory = { SuzuneDanceView(it) { true } },
                    update = { it.quality = quality },""")
print("Reference-art Suzune dance sprite and quality selector applied.")

# v0.9.23: SHARK 9 compatibility for letterboxed landscape FGO in portrait split.
# Keep window identity checks, but use the actual 16:9 content rectangle for
# recognition and input on this model. Do not stretch the status/letterbox area.
split_path = app+"accessibility/SplitTarget.kt"
replace(split_path, "    val active get() = target != null",
    """    val active get() = target != null
    val boundServer get() = target?.pkg?.let { GameServers.fromPackageName(it) }
    val sharkCompat: Boolean
        get() = android.os.Build.MODEL.replace(" ", "").replace("-", "")
            .equals("SHARK9", ignoreCase = true)
    @Volatile private var sharkContent: Rect? = null
    val sharkContentDebug: String
        get() = sharkContent?.toShortString() ?: "unresolved"

    fun logicalWidth(t: Target) = if (sharkCompat) 1280 else t.height
    fun logicalHeight(t: Target) = if (sharkCompat) 720 else t.width

    // Resolve the content only once per binding. A black loading frame must
    // never be mistaken for a letterbox. Subsequent recognition uses the same
    // rectangle as the gesture mapping.
    @Synchronized
    fun resolveSharkContent(t: Target, dark: (Int, Int, Int) -> Boolean): Rect {
        if (!sharkCompat) return Rect(t.rect)
        sharkContent?.let { return Rect(it) }
        val r = t.rect
        val expected = (r.width() * 9 + 8) / 16
        val tolerance = maxOf(4, r.width() / 70)
        if (kotlin.math.abs(r.height() - expected) <= tolerance) {
            return Rect(r).also { sharkContent = Rect(it) }
        }
        check(r.height() >= expected && r.height() - expected <= r.height() / 2) {
            "SHARK 9: FGOの16:9表示範囲を確認できません"
        }
        val left = r.left + r.width() * 3 / 10
        val right = r.right - r.width() * 3 / 10
        var top = r.top
        var bottom = r.bottom
        while (top < bottom && dark(top, left, right)) top++
        while (bottom > top && dark(bottom - 1, left, right)) bottom--
        // Doke OS may also expand the landscape surface to the entire pane,
        // leaving the status bar superimposed. Support both initial layouts.
        val fullPane = top - r.top <= tolerance &&
            r.bottom - bottom <= tolerance &&
            r.height() in expected..(expected * 125 / 100)
        val letterboxed = kotlin.math.abs(bottom - top - expected) <= tolerance
        // Permit small residual navigation/status insets on Doke OS, but
        // never extend beyond the verified FGO accessibility window.
        val measured = bottom - top
        val plausible = measured in (expected * 90 / 100)..(expected * 125 / 100)
        check(letterboxed || fullPane || plausible) {
            "SHARK 9: 描画範囲不一致 window=" + r.toShortString() +
                " top=" + top + " bottom=" + bottom + " expected=" + expected
        }
        val content = if (fullPane) Rect(r) else Rect(r.left, top, r.right, bottom)
        check(r.contains(content))
        sharkContent = Rect(content)
        timber.log.Timber.i("SHARK 9 verified game content: %s within %s", content, r)
        return content
    }""")
replace(split_path, "        target = null\n        exitManager = null",
    "        target = null\n        sharkContent = null\n        exitManager = null")
replace(split_path, "        return Region(0, 0, t.height, t.width)",
    "        return Region(0, 0, logicalWidth(t), logicalHeight(t))")
replace(split_path, """        check(p.x in 0 until t.height && p.y in 0 until t.width) {
            "Logical input outside game area"
        }
        return Location(
            t.rect.left + (p.x.toLong() * t.rect.width() / t.height).toInt(),
            t.rect.top + (p.y.toLong() * t.rect.height() / t.width).toInt()
        )""",
    """        val w = logicalWidth(t)
        val h = logicalHeight(t)
        val rect = if (sharkCompat) checkNotNull(sharkContent) {
            "SHARK 9: FGO描画範囲が未確認です"
        } else t.rect
        check(t.rect.contains(rect) && p.x in 0 until w && p.y in 0 until h) {
            "Logical input outside game area"
        }
        val physical = Location(
            rect.left + (p.x.toLong() * rect.width() / w).toInt(),
            rect.top + (p.y.toLong() * rect.height() / h).toInt()
        )
        if (sharkCompat) {
            timber.log.Timber.d("SHARK 9 map logical=%s -> physical=%s content=%s", p, physical, rect)
        }
        return physical""")
# Prefer the server from the actually bound FGO rather than a stale foreground event.
replace(manager_path, """            val detected = TapperService.instance?.detectedFgoServer""",
    """            val detected = io.github.fate_grand_automata.accessibility.SplitTarget.boundServer
                ?: TapperService.instance?.detectedFgoServer""")
replace(projection_path, """                frame.resize(splitPattern, Size(target.height, target.width))
                mascotFrameVerified = true""",
    """                if (splitTarget.sharkCompat) {
                    val content = sharkContent(target, true)
                    val local = io.github.lib_automata.Region(content.left - r.left,
                        content.top - r.top, content.width(), content.height())
                    frame.crop(local).use { it.resize(splitPattern,
                        Size(splitTarget.logicalWidth(target), splitTarget.logicalHeight(target))) }
                } else frame.resize(splitPattern, Size(target.height, target.width))
                mascotFrameVerified = true""")
replace(projection_path, """            val pane = io.github.lib_automata.Region(r.left, r.top, r.width(), r.height())""",
    """            val game = if (splitTarget.sharkCompat) sharkContent(target, false) else r
            val pane = io.github.lib_automata.Region(game.left, game.top, game.width(), game.height())""")
replace(projection_path, """            frame.crop(pane).use { it.resize(splitPattern, Size(target.height, target.width)) }""",
    """            frame.crop(pane).use { it.resize(splitPattern,
                Size(splitTarget.logicalWidth(target), splitTarget.logicalHeight(target))) }""")
replace(projection_path, "    private fun resizeNativeScreen() {",
    """    private fun sharkContent(
        t: io.github.fate_grand_automata.accessibility.SplitTarget.Target,
        local: Boolean
    ): android.graphics.Rect {
        val split = io.github.fate_grand_automata.accessibility.SplitTarget
        val dx = if (local) t.rect.left else 0
        val dy = if (local) t.rect.top else 0
        return split.resolveSharkContent(t) { y, left, right ->
            var dark = 0
            var count = 0
            val row = y - dy
            val step = maxOf(1, (right - left) / 20)
            for (x in left until right step step) {
                val col = x - dx
                if (row in 0 until bufferMat.rows() && col in 0 until bufferMat.cols()) {
                    val px = bufferMat.get(row, col)
                    if (px != null && px.size >= 3) {
                        count++
                        if (maxOf(px[0], px[1], px[2]) < 32.0) dark++
                    }
                }
            }
            count >= 8 && dark * 10 >= count * 9
        }
    }

    private fun resizeNativeScreen() {""")
# Japanese, actionable diagnostic on unsupported ROM window enumeration.
replace(split_path, '        check(matches.size == 1) { "FGO split window not uniquely detected. Select upper/lower pane and retry." }',
    '''        check(matches.size == 1) {
            val known = candidates().joinToString { it.pkg + " " + it.rect.toShortString() }
            "FGOの分割画面を特定できません。上下設定・ユーザー補助を確認してください。検出: " +
                (known.ifBlank { "なし" })
        }''')
print("v0.9.23 SHARK 9 letterbox and bound-server compatibility applied.")

# v0.9.25: responsive battle picker, based on actual available dialog width.
# The landscape layout remains unchanged; narrow dialogs stack configuration
# selection above the scrolling AP/limit settings.
picker_path = app+"ui/launcher/BattleLauncher.kt"
replace(picker_path, "import androidx.compose.foundation.layout.Box\n",
    """import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.height
""")
replace(picker_path, """    Row(
        modifier = modifier
            .padding(start = 5.dp, end = 5.dp, top = 5.dp)
    ) {
        if (configs.isNotEmpty()) {""",
    """    val configPanel: @Composable (Modifier) -> Unit = { panelModifier ->
        if (configs.isNotEmpty()) {""")
replace(picker_path, """            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .scrollbar(""",
    """            LazyColumn(
                modifier = panelModifier
                    .scrollbar(""")
replace(picker_path, """                modifier = Modifier
                    .weight(1f)
                    .padding(16.dp)""",
    """                modifier = panelModifier
                    .padding(16.dp)""")
replace(picker_path, """        Box(
            modifier = Modifier
                .fillMaxHeight()
                .padding(5.dp, 2.dp)
                .background(MaterialTheme.colorScheme.onSurface.copy(alpha = 0.12f))
                .width(1.dp)
        ) { }

        val mainConfigState = rememberLazyListState()
        LazyColumn(
            modifier = Modifier
                .weight(1.5f)
                .scrollbar(""",
    """    }

    val settingsPanel: @Composable (Modifier) -> Unit = { panelModifier ->
        val mainConfigState = rememberLazyListState()
        LazyColumn(
            modifier = panelModifier
                .scrollbar(""")
replace(picker_path, """    return ScriptLauncherResponseBuilder(
        canBuild = { selectedConfigIndex != -1 },""",
    """    BoxWithConstraints(
        modifier = modifier.padding(start = 5.dp, end = 5.dp, top = 5.dp)
    ) {
        if (maxWidth < 560.dp) {
            val listHeight = (maxHeight * 0.25f).coerceIn(64.dp, 144.dp)
            Column(modifier = Modifier.fillMaxWidth().fillMaxHeight()) {
                Text("戦闘設定", style = MaterialTheme.typography.labelMedium,
                    modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp))
                configPanel(Modifier.fillMaxWidth().height(listHeight))
                HorizontalDivider(modifier = Modifier.padding(vertical = 6.dp))
                settingsPanel(Modifier.fillMaxWidth().weight(1f))
            }
        } else {
            Row(modifier = Modifier.fillMaxWidth().fillMaxHeight()) {
                configPanel(Modifier.weight(1f))
                Box(
                    modifier = Modifier
                        .fillMaxHeight()
                        .padding(5.dp, 2.dp)
                        .background(MaterialTheme.colorScheme.onSurface.copy(alpha = 0.12f))
                        .width(1.dp)
                ) { }
                settingsPanel(Modifier.weight(1.5f))
            }
        }
    }

    return ScriptLauncherResponseBuilder(
        canBuild = { selectedConfigIndex != -1 },""")
print("v0.9.25 responsive battle launcher applied.")

# v0.9.27: explicit diagnostic export of the last actual capture.
replace(projection_path, "    private fun resizeNativeScreen() {", """    fun shareSuzuneDiagnostics() {
        val appContext = context.applicationContext
        Thread {
            try {
                val dir = java.io.File(appContext.cacheDir, "suzune_diagnostics").apply { mkdirs() }
                val zip = java.io.File(dir, "shark-diagnostic.zip")
                synchronized(lock) {
                    java.util.zip.ZipOutputStream(zip.outputStream()).use { out ->
                        fun entry(name: String, write: () -> Unit) {
                            out.putNextEntry(java.util.zip.ZipEntry(name))
                            write()
                            out.closeEntry()
                        }
                        val split = io.github.fate_grand_automata.accessibility.SplitTarget
                        val geometry = runCatching { split.validate().rect.toShortString() }.getOrElse { it.toString() }
                        entry("geometry.txt") {
                            out.write(("model=" + android.os.Build.MODEL +
                                "\\\\n native=" + nativeScreen + " appOnly=" + appOnly +
                                "\\\\n active=" + split.active + " window=" + geometry +
                                "\\\\n content=" + split.sharkContentDebug +
                                "\\\\n raw=" + bufferMat.cols() + "x" + bufferMat.rows() +
                                "\\\\n normalized=" + splitPattern.width + "x" + splitPattern.height +
                                "\\\\n captureSize=" + capturedSize).toByteArray())
                        }
                        if (!bufferMat.empty()) {
                            entry("raw.png") {
                                val bitmap = android.graphics.Bitmap.createBitmap(bufferMat.cols(), bufferMat.rows(), android.graphics.Bitmap.Config.ARGB_8888)
                                try {
                                    org.opencv.android.Utils.matToBitmap(bufferMat, bitmap)
                                    bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, out)
                                } finally { bitmap.recycle() }
                            }
                        }
                        if (splitPattern.width > 0 && splitPattern.height > 0) {
                            entry("normalized.png") { splitPattern.save(out) }
                        }
                    }
                }
                val uri = androidx.core.content.FileProvider.getUriForFile(appContext,
                    appContext.packageName + ".suzune.diagnostics", zip)
                val share = android.content.Intent(android.content.Intent.ACTION_SEND).apply {
                    type = "application/zip"
                    putExtra(android.content.Intent.EXTRA_STREAM, uri)
                    addFlags(android.content.Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }
                appContext.mainExecutor.execute {
                    appContext.startActivity(android.content.Intent.createChooser(share, "診断ZIPを共有（画面画像を含みます）")
                        .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
                }
            } catch (e: Exception) {
                appContext.mainExecutor.execute {
                    android.widget.Toast.makeText(appContext, "診断出力失敗: " + e.message, android.widget.Toast.LENGTH_LONG).show()
                }
            }
        }.start()
    }

    private fun resizeNativeScreen() {""")
replace(overlay_path, """            setOnLongClickListener {
                service.startActivity(android.content.Intent(service,
                    io.github.fate_grand_automata.accessibility.GameScreenshotGallery::class.java)
                    .addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK))
                true
            }""", """            setOnLongClickListener {
                val capture = screenshotServiceHolder.screenshotService as?
                    io.github.fate_grand_automata.imaging.MediaProjectionScreenshotService
                if (capture != null) capture.shareSuzuneDiagnostics()
                else android.widget.Toast.makeText(service, "画面共有を開始してください", android.widget.Toast.LENGTH_LONG).show()
                true
            }""")
replace(overlay_path, """            isEnabled = showCapture &&
                io.github.fate_grand_automata.accessibility.SplitTarget.active &&
                !io.github.fate_grand_automata.accessibility.GameWindowScreenshot.busy""", """            isEnabled = showCapture &&
                !io.github.fate_grand_automata.accessibility.GameWindowScreenshot.busy""")
replace("app/src/main/AndroidManifest.xml", '        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />', '''        <provider android:name="androidx.core.content.FileProvider"
            android:authorities="\${applicationId}.suzune.diagnostics"
            android:exported="false" android:grantUriPermissions="true">
            <meta-data android:name="android.support.FILE_PROVIDER_PATHS"
                android:resource="@xml/suzune_diagnostic_paths" />
        </provider>
        <receiver android:name=".runner.ScriptRunnerNotification$NotificationReceiver" />'''.replace("\\$", "$"))
add("app/src/main/res/xml/suzune_diagnostic_paths.xml", '<paths xmlns:android="http://schemas.android.com/apk/res/android"><cache-path name="diagnostics" path="suzune_diagnostics/" /></paths>')
print("Diagnostic export added.")
