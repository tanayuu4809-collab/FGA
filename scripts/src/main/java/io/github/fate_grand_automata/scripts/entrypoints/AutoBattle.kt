package io.github.fate_grand_automata.scripts.entrypoints

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.ScriptNotify
import io.github.fate_grand_automata.scripts.enums.GameServer
import io.github.fate_grand_automata.scripts.enums.GameServers
import io.github.fate_grand_automata.scripts.enums.MaterialEnum
import io.github.fate_grand_automata.scripts.models.BoostItem
import io.github.fate_grand_automata.scripts.models.FieldSlot
import io.github.fate_grand_automata.scripts.models.battle.BattleState
import io.github.fate_grand_automata.scripts.modules.Battle
import io.github.fate_grand_automata.scripts.modules.CEDropsTracker
import io.github.fate_grand_automata.scripts.modules.ConnectionRetry
import io.github.fate_grand_automata.scripts.modules.MaterialsTracker
import io.github.fate_grand_automata.scripts.modules.PartySelection
import io.github.fate_grand_automata.scripts.modules.Refill
import io.github.fate_grand_automata.scripts.modules.ScreenshotDrops
import io.github.fate_grand_automata.scripts.modules.Support
import io.github.fate_grand_automata.scripts.modules.Withdraw
import io.github.fate_grand_automata.scripts.prefs.IPreferences
import io.github.lib_automata.EntryPoint
import io.github.lib_automata.ExitManager
import io.github.lib_automata.Match
import io.github.lib_automata.Location
import io.github.lib_automata.ScriptAbortException
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject
import kotlin.time.Duration
import kotlin.time.Duration.Companion.milliseconds
import kotlin.time.Duration.Companion.seconds

/**
 * Checks if Support Selection menu is up
 */
fun IFgoAutomataApi.isInSupport(): Boolean {
    return locations.support.screenCheckRegion.exists(images[Images.SupportScreen], similarity = 0.85)
}

fun IFgoAutomataApi.isInventoryFull() =
    images[Images.InventoryFull] in locations.inventoryFullRegion

/**
 * Script for starting quests, selecting the support and doing battles.
 */
@ScriptScope
class AutoBattle @Inject constructor(
    exitManager: ExitManager,
    api: IFgoAutomataApi,
    private val state: BattleState,
    private val battle: Battle,
    private val support: Support,
    private val withdraw: Withdraw,
    private val partySelection: PartySelection,
    private val screenshotDrops: ScreenshotDrops,
    private val connectionRetry: ConnectionRetry,
    private val refill: Refill,
    private val matTracker: MaterialsTracker,
    private val ceDropsTracker: CEDropsTracker
) : EntryPoint(exitManager), IFgoAutomataApi by api {
    sealed class ExitReason(val cause: Exception? = null) {
        data object Abort : ExitReason()
        class Unexpected(cause: Exception) : ExitReason(cause)
        data object CEGet : ExitReason()
        class LimitCEs(val count: Int) : ExitReason()
        data object FirstClearRewards : ExitReason()
        class LimitMaterials(val count: Int) : ExitReason()
        data object WithdrawDisabled : ExitReason()
        data object APRanOut : ExitReason()
        data object InventoryFull : ExitReason()
        class LimitRuns(val count: Int) : ExitReason()
        data object SupportSelectionManual : ExitReason()
        data object SupportSelectionPreferredNotSet : ExitReason()
        class SkillCommandParseError(cause: Exception) : ExitReason(cause)
        class CardPriorityParseError(val msg: String) : ExitReason()
        data object Paused : ExitReason()
        data object StopAfterThisRun : ExitReason()
        data object OutOfCommandSpells: ExitReason()
    }

    internal class BattleExitException(val reason: ExitReason) : Exception(reason.cause)

    class ExitException(val reason: ExitReason, val state: ExitState) : Exception(reason.cause)

    private var isContinuing = false

    // for tracking whether the story skip button could be visible in the current screen
    private var storySkipPossible = true

    // for tracking whether to check for servant death and wave transition animations
    private var isInBattle = false


    private var canScreenshotBondCE = false

    private var isQuestClose = false

    // Only engage recovery if the stock FGA validators found no known screen.
    private var unknownPollCount = 0
    private var recoveryCandidate: String? = null
    private var recoveryMatches = 0
    private var lastRecoveryTapAt = 0L

    override fun script(): Nothing {
        try {
            loop()
        } catch (e: BattleExitException) {
            throw ExitException(e.reason, makeExitState())
        } catch (_: ScriptAbortException) {
            throw ExitException(ExitReason.Abort, makeExitState())
        } catch (e: Exception) {
            val reason = ExitReason.Unexpected(e)

            throw ExitException(reason, makeExitState())
        } finally {
            refill.autoDecrement()
            matTracker.autoDecrement()
            ceDropsTracker.autoDecrement()

            val perServerConfigPref = prefs.selectedServerConfigPref

            // Auto-decrement runs
            if (perServerConfigPref.shouldLimitRuns) {
                perServerConfigPref.limitRuns -= state.runs

                // Turn off run limit when done
                if (perServerConfigPref.limitRuns <= 0) {
                    perServerConfigPref.limitRuns = 1
                    perServerConfigPref.shouldLimitRuns = false
                }
            }
        }
    }

    override fun pausedStatus() =
        ExitException(ExitReason.Paused, makeExitState())

    private fun useBoostItem() {
        val boostItem = BoostItem.of(prefs.boostItemSelectionMode)
        if (boostItem is BoostItem.Enabled) {
            locations.locate(boostItem).click()

            // in case you run out of items
            if (boostItem !is BoostItem.Enabled.Skip) {
                locations.locate(BoostItem.Enabled.Skip).click()
            }
        }
    }

    class ExitState(
        val timesRan: Int,
        val runLimit: Int?,
        val timesRefilled: Int,
        val refillLimit: Int,
        val ceDropCount: Int,
        val materials: Map<MaterialEnum, Int>,
        val withdrawCount: Int,
        val totalTime: Duration,
        val averageTimePerRun: Duration,
        val minTurnsPerRun: Int,
        val maxTurnsPerRun: Int,
        val averageTurnsPerRun: Double
    )

    private fun makeExitState(): ExitState {
        return ExitState(
            timesRan = state.runs,
            runLimit = if (prefs.selectedServerConfigPref.shouldLimitRuns) prefs.selectedServerConfigPref.limitRuns else null,
            timesRefilled = refill.timesRefilled,
            refillLimit = prefs.selectedServerConfigPref.currentAppleCount,
            ceDropCount = ceDropsTracker.count,
            materials = matTracker.farmed,
            withdrawCount = withdraw.count,
            totalTime = state.totalBattleTime,
            averageTimePerRun = state.averageTimePerRun,
            minTurnsPerRun = state.minTurnsPerRun,
            maxTurnsPerRun = state.maxTurnsPerRun,
            averageTurnsPerRun = state.averageTurnsPerRun
        )
    }

    private fun loop(): Nothing {
        // a map of validators and associated actions
        // if the validator function evaluates to true, the associated action function is called
        val screens: Map<() -> Boolean, () -> Unit> = mapOf(
            { connectionRetry.needsToRetry() } to { connectionRetry.retry() },
            { battle.isIdle() } to {
                storySkipPossible = false
                isInBattle = true
                battle.performBattle()
            },
            { isInMenu() } to { menu() },
            { isStartingNp() } to { skipNp() },
            { isInBondScreen() } to { handleBondScreen() },
            { isInResult() } to { result() },
            { isInDropsScreen() } to { dropScreen() },
            { isInQuestRewardScreen() } to { questReward() },
            { isInSupport() } to { support() },
            { isRepeatScreen() } to { repeatQuest() },
            { isInOrdealCallOutOfPodsScreen() } to { ordealCallOutOfPods() },
            { isInInterludeEndScreen() } to { locations.interludeCloseClick.click() },
            { withdraw.needsToWithdraw() } to { withdraw.withdraw() },
            { needsToStorySkip() } to { skipStory() },
            { isFriendRequestScreen() } to { skipFriendRequestScreen() },
            { isBond10CEReward() } to { bond10CEReward() },
            { isCeRewardDetails() } to { ceRewardDetails() },
            { isDeathAnimation() } to { locations.battle.battleSafeMiddleOfScreenClick.click() },
            { isRankUp() } to { locations.middleOfScreenClick.click() },
            { isBetweenWaves() } to { locations.battle.battleSafeMiddleOfScreenClick.click() },
        )

        // Original FGA gets first refusal on every frame, especially result
        // handling. Only unmatched frames are eligible for safe story recovery.
        while (true) {
            val actor = useSameSnapIn {
                screens.asSequence()
                    .filter { (validator, _) -> validator() }
                    .map { (_, action) -> action }
                    .firstOrNull()
            }

            if (actor != null) {
                unknownPollCount = 0
                recoveryCandidate = null
                recoveryMatches = 0
                actor.invoke()
            } else {
                recoverUnrecognizedScreen()
            }
            0.5.seconds.wait()
        }
    }

    private data class RecoveryTarget(val kind: String, val point: Location)

    // Never use arbitrary "tap to advance" fallbacks. Match real visible controls
    // twice using independent captures; FGA result/quest handlers take priority.
    private fun recoverUnrecognizedScreen(): Boolean {
        unknownPollCount++
        if (unknownPollCount % 3 != 0) return false

        val target = useSameSnapIn {
            val close = locations.storyCloseRecoveryRegion
                .find(images[Images.Close], similarity = 0.93)
            if (close != null) {
                RecoveryTarget("CLOSE", close.region.center)
            } else {
                val text = runCatching {
                    locations.storyNextRecoveryRegion.detectText(upscale = true)
                }.getOrDefault("")
                if (Regex("""\bNEXT\b""", RegexOption.IGNORE_CASE).containsMatchIn(text))
                    RecoveryTarget("NEXT", locations.storyNextRecoveryRegion.center)
                else null
            }
        }

        if (target == null) {
            recoveryCandidate = null
            recoveryMatches = 0
            if (unknownPollCount % 30 == 0) println("FGA-BLUESTACKS: unrecognized screen for " + unknownPollCount / 2 + "s")
            return false
        }

        recoveryMatches = if (target.kind == recoveryCandidate) recoveryMatches + 1 else 1
        recoveryCandidate = target.kind
        if (recoveryMatches < 2) {
            println("FGA-BLUESTACKS: candidate " + target.kind)
            return false
        }
        val now = System.nanoTime()
        if (now - lastRecoveryTapAt < 2_500_000_000L) return false

        println("FGA-BLUESTACKS: verified " + target.kind + " -> tap " + target.point)
        target.point.click()
        lastRecoveryTapAt = System.nanoTime()
        recoveryMatches = 0
        recoveryCandidate = null
        unknownPollCount = 0
        return true
    }

    // ---- Pre-party popup handling: timing diagnostics + faster polling ----
    // Set to false to silence the per-frame "timing" lines.
    private val timingLog = true
    private val timing = StringBuilder()
    private var lastPartyOcrAt = 0L

    private fun elapsedMs(since: Long) = (System.nanoTime() - since) / 1_000_000

    private inline fun <T> stage(label: String, block: () -> T): T {
        val t0 = System.nanoTime()
        try {
            return block()
        } finally {
            if (timingLog) timing.append(label).append('=').append(elapsedMs(t0)).append("ms ")
        }
    }

    // true = party screen, false = not, null = SelectedParty was not found and the
    // (slow) OCR fallback was skipped on this frame, so there is no information.
    private fun partyScreenVisible(allowOcr: Boolean = true): Boolean? {
        if (stage("support") { isInSupport() }) return false
        if (stage("selParty") {
                locations.selectedPartyRegion.exists(images[Images.SelectedParty], similarity = 0.74)
            }
        ) return true
        if (!allowOcr) return null
        // Event party screens can show LIMITED. OCR is only a fallback.
        lastPartyOcrAt = System.nanoTime()
        val header = stage("ocr") {
            runCatching {
                locations.partyHeaderRecoveryRegion.detectText(upscale = true)
            }.getOrDefault("")
        }
        return Regex("""L[1I]M[1I]TED""", RegexOption.IGNORE_CASE).containsMatchIn(header)
    }

    private enum class PrePartyScreen { STORY_SKIP, PARTY, SPECIAL, CLOSE, OTHER, SKIPPED }

    // A modal can leave LIMITED/the selected party dot visible underneath.
    // Search the actual close button before accepting the background as ready.
    // Also accepts the 自動編成の実行確認 dialog by pressing "自動編成する".
    private var lastPopupWideAt = 0L
    private var lastPopupFromWide = false
    // Special (Mictlan-style) party screens: the bottom-row 自動編成 button is pressed at
    // most once per quest start (reset in support()).
    private var specialAutoPartyDone = false

    // STARTING ONLY / SOLO / PAIR banners only exist on special party screens, which have
    // no party-number dots and no LIMITED header, so the normal party checks never match.
    private fun specialPartyBanner(): Boolean =
        locations.specialPartyBannerRegion.find(
            listOf(
                images[Images.PartyBannerStartingOnly],
                images[Images.PartyBannerSolo],
                images[Images.PartyBannerPair]
            ),
            similarity = 0.90
        ) != null

    // Fast path: both buttons sit at fixed positions, so only a small window around
    // each expected position is matched every frame. The old wide search for 閉じる
    // (unknown modal layouts) is kept, but only about once per 1.5 s.
    private fun prePartyPopupButton(allowWide: Boolean = false): Match? {
        lastPopupFromWide = false
        stage("closeFixed") {
            locations.prePartyCloseFixedRegion.find(images[Images.Close], similarity = 0.90)
        }?.let { return it }
        stage("autoParty") {
            locations.autoPartyConfirmRegion
                .find(images[Images.AutoPartyConfirm], similarity = 0.85)
        }?.let { return it }
        stage("autoRun") {
            locations.autoPartyRunRegion.find(images[Images.AutoPartyRun], similarity = 0.90)
        }?.let { return it }
        if (!allowWide) return null
        lastPopupWideAt = System.nanoTime()
        return stage("closeWide") {
            locations.prePartyPopupRegion.find(images[Images.Close], similarity = 0.90)
        }?.also { lastPopupFromWide = true }
    }

    /**
     * After tapping a modal button: return as soon as a fresh frame no longer shows
     * a modal button, instead of always sleeping a fixed 0.8 s. Gives up after 0.8 s,
     * after which the caller re-detects exactly as before.
     * @return ms until the modal was gone, or -1 on timeout
     */
    private fun waitPopupGone(): Long {
        val t0 = System.nanoTime()
        // A modal that was only found by the wide search is also checked by it.
        val wide = lastPopupFromWide
        while (elapsedMs(t0) < 800) {
            0.12.seconds.wait(false)
            if (useSameSnapIn { prePartyPopupButton(allowWide = wide) } == null) {
                timing.setLength(0)
                return elapsedMs(t0)
            }
        }
        timing.setLength(0)
        return -1
    }

    private fun awaitPartyScreen() {
        // A support selection may be followed by a story/dialogue rather than the
        // party screen. Reuse the normal story handlers during this transition.
        var popupTaps = 0
        val startedAt = System.nanoTime()
        var idleSince = startedAt
        val deadline = startedAt + 120_000_000_000L
        // Party screen must be seen on >= 2 frames spanning >= 0.8 s (the window the
        // old 2 x (0.6 s sleep + scan) loop gave a late modal to appear), but the
        // popup itself is now polled much faster than that.
        var partySince = 0L
        var partyFrames = 0
        var lastRecoverAt = 0L
        var autoPressedAt = 0L
        lastPartyOcrAt = 0L
        lastPopupWideAt = 0L
        unknownPollCount = 0
        recoveryCandidate = null
        recoveryMatches = 0

        while (System.nanoTime() < deadline &&
            System.nanoTime() - idleSince < 30_000_000_000L) {
            val loopStart = System.nanoTime()
            timing.setLength(0)
            // OCR fallback runs at most every 0.6 s; popup/party-dot checks run every frame.
            val allowOcr = lastPartyOcrAt == 0L || loopStart - lastPartyOcrAt >= 600_000_000L
            val allowWide = lastPopupWideAt == 0L || loopStart - lastPopupWideAt >= 1_500_000_000L
            var autoBtn: Match? = null
            val (popup, screen) = useSameSnapIn {
                if (timingLog) timing.append("snap=").append(elapsedMs(loopStart)).append("ms ")
                val close = prePartyPopupButton(allowWide)
                close to when {
                    close != null -> PrePartyScreen.CLOSE
                    stage("skip") { needsToStorySkip() } -> PrePartyScreen.STORY_SKIP
                    stage("banner") { specialPartyBanner() } -> {
                        // Enabled (blue) 自動編成 button; the greyed-out one scores ~0.76-0.84.
                        if (!specialAutoPartyDone) {
                            autoBtn = stage("autoBtn") {
                                locations.autoPartyButtonRegion
                                    .find(images[Images.AutoPartyButton], similarity = 0.93)
                            }
                        }
                        PrePartyScreen.SPECIAL
                    }
                    else -> {
                        val party = partyScreenVisible(allowOcr)
                        when {
                            party == true -> PrePartyScreen.PARTY
                            stage("interlude") { isInInterludeEndScreen() } -> PrePartyScreen.CLOSE
                            party == null -> PrePartyScreen.SKIPPED
                            else -> PrePartyScreen.OTHER
                        }
                    }
                }
            }
            if (timingLog) {
                println("FGA-BLUESTACKS: timing await=+${elapsedMs(startedAt)}ms " +
                    "screen=${if (popup != null) "POPUP" else screen}" +
                    "${if (screen == PrePartyScreen.SPECIAL) " autoBtn=" + (if (autoBtn != null) "ENABLED" else "none/greyed/done") else ""} loop=${elapsedMs(loopStart)}ms $timing")
            }
            if (popup != null) {
                partySince = 0L
                partyFrames = 0
                // 編成条件 + 実行確認 + (自動編成 button's) 自動編成 dialog = up to 3 per start.
                if (popupTaps >= 5) {
                    error("BLUESTACKS: pre-party popup remains after 5 close attempts")
                }
                popupTaps++
                println("FGA-BLUESTACKS: pre-party popup close attempt $popupTaps at ${popup.region.center} " +
                    "(first seen +${elapsedMs(startedAt)}ms after await start; that scan took ${elapsedMs(loopStart)}ms)")
                popup.region.center.click()
                idleSince = System.nanoTime()
                unknownPollCount = 0
                recoveryCandidate = null
                recoveryMatches = 0
                // A fresh frame must show that the modal disappeared. Never tap
                // the party dots or Start while the detected modal remains.
                val gone = waitPopupGone()
                println("FGA-BLUESTACKS: popup gone after ${if (gone >= 0) "${gone}ms" else "timeout(800ms)"}")
                continue
            }

            var advanced = false
            when (screen) {
                PrePartyScreen.PARTY, PrePartyScreen.SPECIAL -> {
                    val btn = autoBtn
                    if (screen == PrePartyScreen.SPECIAL && btn != null && !specialAutoPartyDone) {
                        // Enabled 自動編成 button: press it once; the dialog that follows is
                        // handled by the popup branch above. Never confirm the party meanwhile.
                        specialAutoPartyDone = true
                        autoPressedAt = System.nanoTime()
                        // Button centre is (+114, +30) script units from the template's top-left.
                        val tap = Location(btn.region.x + 114, btn.region.y + 30)
                        println("FGA-BLUESTACKS: special party: tap 自動編成 button at $tap")
                        tap.click()
                        partySince = 0L
                        partyFrames = 0
                        idleSince = System.nanoTime()
                        advanced = true
                    } else {
                        if (partySince == 0L) partySince = loopStart
                        partyFrames++
                        val autoSettled = autoPressedAt == 0L || elapsedMs(autoPressedAt) >= 1500
                        if (partyFrames >= 2 && elapsedMs(partySince) >= 800 && autoSettled) {
                            println("FGA-BLUESTACKS: party confirmed +${elapsedMs(startedAt)}ms after await start")
                            return
                        }
                    }
                }
                // No information this frame (OCR throttled): keep the hold state.
                PrePartyScreen.SKIPPED -> {}
                else -> {
                    partySince = 0L
                    partyFrames = 0
                    advanced = when (screen) {
                        PrePartyScreen.STORY_SKIP -> {
                            println("FGA-BLUESTACKS: pre-party STORY_SKIP")
                            skipStory()
                            true
                        }
                        PrePartyScreen.CLOSE -> {
                            println("FGA-BLUESTACKS: pre-party CLOSE")
                            locations.interludeCloseClick.click()
                            true
                        }
                        // Same NEXT/CLOSE recovery as before, at its original ~0.6 s cadence.
                        PrePartyScreen.OTHER -> {
                            val now = System.nanoTime()
                            if (now - lastRecoverAt >= 600_000_000L) {
                                lastRecoverAt = now
                                recoverUnrecognizedScreen()
                            } else false
                        }
                        else -> false
                    }
                    if (advanced) {
                        idleSince = System.nanoTime()
                        unknownPollCount = 0
                        recoveryCandidate = null
                        recoveryMatches = 0
                    }
                }
            }

            if (advanced) {
                // After story skip / interlude close / recovery tap keep the original pause.
                0.6.seconds.wait()
            } else {
                // Short poll so a modal that pops up is noticed quickly (not multiplied).
                val pauseMs = (300 - elapsedMs(loopStart)).coerceAtLeast(50)
                pauseMs.milliseconds.wait(false)
            }
        }
        error("BLUESTACKS: party not confirmed after story recovery; no blind Start Quest tap")
    }

    /**
     *  Checks if in menu.png is on the screen, indicating that a quest can be chosen.
     */
    private fun isInMenu() = images[Images.Menu] in locations.menuScreenRegion

    /**
     * Resets the battle state, clicks on the quest and refills the AP if needed.
     */
    private fun menu() {
        // In case the repeat loop breaks and we end up in menu (like withdrawing from quests)
        isContinuing = false

        if (isQuestClose){
            // Ordeal Call
            isQuestClose = false
            throw BattleExitException(ExitReason.LimitRuns(state.runs))
        }

        battle.resetState()

        showRefillsAndRunsMessage()

        // Click uppermost quest
        locations.menuSelectQuestClick.click()

        afterSelectingQuest()
    }

    /**
     * Checks if the Quest Completed screen is up. This can be one of many screens:
     * - Bond point distribution
     * - Bond level up
     * - Master EXP gains
     * - Dropped materials
     * - Master Level or Mystic Codes level ups
     *
     * All screens need to be included in case of getting stuck in one of them because of lags or
     * too few clicks.
     */
    private fun isInResult(): Boolean {
        val cases = sequenceOf(
            images[Images.Result] to locations.resultScreenRegion,
            images[Images.MasterLevelUp] to locations.resultMasterLvlUpRegion,
            images[Images.MasterExp] to locations.resultMasterExpRegion
        )

        return cases.any { (image, region) -> image in region }
    }

    private fun isInBondScreen() = images[Images.Bond] in locations.resultBondRegion

    private fun handleBondScreen(){
        canScreenshotBondCE = true

        if (prefs.screenshotBond){
            screenshotDrops.screenshotBond()
            messages.notify(ScriptNotify.BondLevelUp)
            0.5.seconds.wait()
        }

        result()
    }

    private fun isBond10CEReward() =
        locations.resultCeRewardRegion.exists(images[Images.Bond10Reward], similarity = 0.75)

    /**
     * It seems like we need to click on CE (center of screen) to accept them
     */
    private fun bond10CEReward(){
        if (prefs.screenshotBond && canScreenshotBondCE){
            screenshotDrops.screenshotBond()
            0.5.seconds.wait()
            canScreenshotBondCE = false
        }

        locations.scriptArea.center.click()
    }

    private fun isCeRewardDetails() =
        images[Images.CEDetails] in locations.resultCeRewardDetailsRegion

    private fun isDeathAnimation() =
        isInBattle && FieldSlot.list
            .map { locations.battle.servantPresentRegion(it) }
            .count { it.exists(images[Images.ServantExist], similarity = 0.70) } in 1..2

    private fun ceRewardDetails() {
        if (prefs.stopOnCEGet) {
            // Count the current run
            state.nextRun()

            throw BattleExitException(ExitReason.CEGet)
        } else messages.notify(ScriptNotify.CEGet)

        locations.resultCeRewardCloseClick.click()
    }

    /**
     * Clicks through the reward screens.
     */
    private fun result() {
        isInBattle = false
        locations.resultClick.click(
            times = if (prefs.screenshotBond) 5 else 15
        )
        storySkipPossible = true
    }

    private fun isInDropsScreen() =
        images[Images.MatRewards] in locations.resultMatRewardsRegion

    private fun dropScreen() {
        canScreenshotBondCE = false

        ceDropsTracker.lookForCEDrops()
        matTracker.parseMaterials()
        screenshotDrops.screenshotDrops()

        locations.resultMatRewardsRegion.click()
    }

    private fun isInOrdealCallConfirmPodUseScreen(): Boolean {
        return findImage(locations.ordealCallConfirmPodUseRegion, Images.StartQuest)
    }

    private fun isInOrdealCallOutOfPodsScreen(): Boolean {
        return findImage(locations.ordealCallOutOfPodsRegion, Images.Close)
    }

    private fun ordealCallOutOfPods() {
        locations.ordealCallOutOfPodsClick.click()

        isQuestClose = true
        // Count the current run
        state.nextRun()
    }

    private fun findRepeatButton(): Match? {
        var match = locations.continueRegion.find(images[Images.Repeat])

        // for TranslateFGO where the Repeat button is in English
        if (match == null && prefs.gameServer is GameServer.Jp) {
            match = locations.continueRegion.find(images[Images.Repeat, GameServers.default])
        }
        return match
    }

    private fun isRepeatScreen() = findRepeatButton() != null

    private fun repeatQuest() {
        // Needed to show we don't need to enter the "StartQuest" function
        isContinuing = true
        storySkipPossible = false

        // Pressing Continue option after completing a quest, resetting the state as would occur in "Menu" function
        battle.resetState()

        val continueButtonRegion = findRepeatButton()?.region
            ?: return

        // If Boost items are usable, Continue button shifts to the right
        val useBoost = if (continueButtonRegion.x > locations.scriptArea.center.x + 350) {
            val boost = BoostItem.of(prefs.boostItemSelectionMode)

            boost is BoostItem.Enabled && boost != BoostItem.Enabled.Skip
        } else false

        if (useBoost) {
            locations.continueBoostClick.click()
            useBoostItem()
        } else continueButtonRegion.click()

        showRefillsAndRunsMessage()

        // If Stamina is empty, follow same protocol as is in "Menu" function Auto refill.
        afterSelectingQuest()
    }

    private fun isFriendRequestScreen() =
        images[Images.SupportExtra] in locations.resultFriendRequestRegion

    private fun skipFriendRequestScreen() {
        // Friend request dialogue. Appears when non-friend support was selected this battle. Ofc it's defaulted not sending request.
        locations.resultFriendRequestRejectClick.click()
    }

    private fun isInInterludeEndScreen() =
        images[Images.Close] in locations.interludeEndScreenClose

    /**
     * Checks if FGO is on the quest reward screen for Mana Prisms, SQ, ...
     */
    private fun isInQuestRewardScreen() =
        images[Images.QuestReward] in locations.resultQuestRewardRegion

    /**
     * Handles the quest rewards screen.
     */
    private fun questReward() {
        if (prefs.stopOnFirstClearRewards) {
            // Count the current run
            state.nextRun()

            throw BattleExitException(ExitReason.FirstClearRewards)
        }

        locations.resultClick.click()
    }

    // Selections Support option
    private fun support() {
        canScreenshotBondCE = false

        support.selectSupport()

        if (!isContinuing) {
            // A new quest can have story screens before party confirmation.
            storySkipPossible = true
            specialAutoPartyDone = false
            awaitPartyScreen()
            startQuest()
            // Short settle time; the main loop will recognize post-battle screens.
            0.5.seconds.wait()
        }
    }

    /**
     * Checks if the SKIP button exists on the screen.
     */
    private fun needsToStorySkip() =
        prefs.storySkip && storySkipPossible &&
                locations.menuStorySkipRegion.exists(images[Images.StorySkip], similarity = 0.7)

    private fun skipStory() {
        locations.menuStorySkipClick.click()
        0.5.seconds.wait()
        locations.menuStorySkipYesClick.click()
    }

    /**
     * Checks if BetterFGO is running and an NP is starting.
     */
    private fun isStartingNp() =
        prefs.gameServer.betterFgo && locations.npStartedRegion.isWhite()

    /**
     * Black screen probably means we're between waves.
     */
    private fun isBetweenWaves() =
        isInBattle && locations.npStartedRegion.isBlack()

    /**
     * Taps in the center a few times to trigger NP skip in BetterFGO.
     */
    private fun skipNp() {
        0.6.seconds.wait()
        locations.battle.battleSafeMiddleOfScreenClick.click(10)
    }

    private fun isRankUp() =
        images[Images.RankUp] in locations.rankUpRegion

    /**
     * Starts the quest after the support has already been selected. The following features are done optionally:
     * 1. The configured party is selected if it is set in the selected AutoSkill config
     * 2. A boost item is selected if [IPreferences.boostItemSelectionMode] is set (needed in some events)
     * 3. The story is skipped if [IPreferences.storySkip] is activated
     */
    private fun startQuest() {
        // support() has already confirmed two popup-free party frames.
        // A modal can also appear when changing party; confirm again before Start.
        partySelection.selectParty()
        awaitPartyScreen()
        locations.menuStartQuestClick.click()

        2.seconds.wait()

        useBoostItem()
        storySkipPossible = true
    }

    /**
     * Will show a toast informing the user of number of runs and how many apples have been used so far.
     * Also shows CE drop count (if any have dropped).
     */
    private fun showRefillsAndRunsMessage() {
        if (state.runs < 1) return
        
        messages.notify(
            ScriptNotify.BetweenRuns(
                refills = refill.timesRefilled,
                runs = state.runs,
                ceDrops = ceDropsTracker.count
            )
        )
    }

    private fun afterSelectingQuest() {
        // delay so refill with copper is not disturbed
        2.5.seconds.wait()

        var closeScreen = false
        var inventoryFull = false
        var confirmPodUsage = false

        useSameSnapIn {
            closeScreen = isInOrdealCallOutOfPodsScreen()
            inventoryFull = isInventoryFull()
            confirmPodUsage = isInOrdealCallConfirmPodUseScreen()
        }

        when {
            closeScreen -> throw BattleExitException(ExitReason.LimitRuns(state.runs))
            inventoryFull -> throw BattleExitException(ExitReason.InventoryFull)
            confirmPodUsage -> locations.ordealCallConfirmPodUseRegion.center.click()
        }

        refill.refill()
    }
}
