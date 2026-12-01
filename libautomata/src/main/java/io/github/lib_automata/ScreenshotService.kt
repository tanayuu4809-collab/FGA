package io.github.lib_automata

/**
 * Interface for classes which can take screenshots.
 */
interface ScreenshotService : AutoCloseable {
    /**
     * Takes a screenshot.
     *
     * @return an [Pattern] with the image data
     */
    fun takeScreenshot(): Pattern

    /**
     * How the screenshots are scaled relative to the screen, when they are taken at a scale of
     * their own. [ScreenshotManager] then crops the game area at this scale and resizes it to the
     * image scale itself.
     *
     * Null when the screenshots are already at the image scale, i.e. scaled so the game area is
     * 720p tall, which is how a full screen game is captured.
     */
    val screenScale: Double? get() = null

    /**
     * Starts recording
     *
     * @return [AutoCloseable] which can be closed to stop recording, or null if recording is not supported
     */
    fun startRecording(): AutoCloseable?
}