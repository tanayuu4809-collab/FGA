package io.github.fate_grand_automata.scripts.modules

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.enums.SupportClass
import io.github.lib_automata.Swiper
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject
import kotlin.time.Duration
import kotlin.time.Duration.Companion.seconds

interface SupportScreen {
    fun scrollDown()
    fun scrollToTop()
    fun click(supportClass: SupportClass)
    fun delay(duration: Duration)
    fun refresh()
    fun refreshAvailable(): Boolean
    fun isAnyDialogOpen(): Boolean
    fun noSupportsPresent(): Boolean
    fun someSupportsPresent(): Boolean
    fun isListLoaded(): Boolean
}

@ScriptScope
class RealSupportScreen @Inject constructor(
    api: IFgoAutomataApi,
    private val swipe: Swiper
) : IFgoAutomataApi by api, SupportScreen {
    override fun scrollDown() {
        swipe(
            locations.support.listSwipeStart,
            locations.support.listSwipeEnd
        )
    }

    override fun scrollToTop() {
        locations.support.listTopClick.click()
    }

    /**
     * Some support screens add a "Recommended" tab left of the class tabs, which shrinks them
     * to 0.9x and moves them one slot right. The Extra tab tells the two layouts apart: on the
     * usual layout the compact template only reaches 0.76.
     */
    private fun hasCompactClassTabs() =
        locations.support.extraRegion.exists(images[Images.SupportExtraCompact], similarity = 0.85)

    override fun click(supportClass: SupportClass) =
        (if (hasCompactClassTabs()) locations.support.locateCompact(supportClass)
        else locations.support.locate(supportClass))
            .click()

    override fun delay(duration: Duration) = duration.wait(false)

    override fun refresh() {
        locations.support.updateClick.click()
        1.seconds.wait()

        locations.support.updateYesClick.click()
    }
    override fun refreshAvailable() =
        images[Images.SupportRefresh] in locations.support.refreshRegion

    override fun isAnyDialogOpen() = useSameSnapIn {
        images[Images.SupportExtra] !in locations.support.extraRegion &&
                !hasCompactClassTabs()
    }

    override fun noSupportsPresent() = findImage(locations.support.notFoundRegion, Images.SupportNotFound)

    override fun someSupportsPresent() =
        locations.support.confirmSetupButtonRegion.exists(
            images[Images.SupportConfirmSetupButton],
            similarity = Support.supportRegionToolSimilarity
        ) || images[Images.Guest] in locations.support.friendRegion

    override fun isListLoaded() =
        useSameSnapIn { noSupportsPresent() || someSupportsPresent() }
}