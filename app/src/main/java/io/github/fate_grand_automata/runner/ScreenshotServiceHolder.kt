package io.github.fate_grand_automata.runner

import dagger.hilt.android.scopes.ServiceScoped
import io.github.fate_grand_automata.imaging.SharkScreenshotService
import io.github.lib_automata.ColorManager
import io.github.lib_automata.ScreenshotService
import javax.inject.Inject

@ServiceScoped
class ScreenshotServiceHolder @Inject constructor(
    private val colorManager: ColorManager
) : AutoCloseable {
    var screenshotService: ScreenshotService? = null
        private set

    fun prepareScreenshotService() {
        close()
        screenshotService = SharkScreenshotService(colorManager)
    }

    override fun close() {
        screenshotService?.close()
        screenshotService = null
    }
}
