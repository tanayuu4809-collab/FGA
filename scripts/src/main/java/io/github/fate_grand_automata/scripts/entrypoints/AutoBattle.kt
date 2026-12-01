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
import io.github.lib_automata.Location
import io.github.lib_automata.Match
import io.github.lib_automata.Pattern
import io.github.lib_automata.ScriptAbortException
import io.github.lib_automata.dagger.ScriptScope
import io.github.lib_automata.size
import javax.inject.Inject
import kotlin.math.absoluteValue
import kotlin.math.roundToInt
import kotlin.time.Duration
import kotlin.time.TimeSource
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
        data object StoryNextNotFound : ExitReason()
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

    // Story mode: since when the chapter map has been showing without a NEXT label
    private var storyNextMissingSince: TimeSource.Monotonic.ValueTimeMark? = null
    private var storyNextLastMiss: TimeSource.Monotonic.ValueTimeMark? = null
    // Story mode: back presses since NEXT was last seen, and whether the last one reached the
    // Terminal
    private var storyBackPresses = 0
    private var storyAtTerminal = false
    // Story mode: when a quest was last picked from the list
    private var storyQuestSelectedAt: TimeSource.Monotonic.ValueTimeMark? = null
    // Story mode: since when no handler has recognised the screen
    private var storyUnknownSince: TimeSource.Monotonic.ValueTimeMark? = null
    // Story mode: when Battle Start was last pressed, and how often this quest was auto-formed
    private var storyBattleStartAt: TimeSource.Monotonic.ValueTimeMark? = null
    private var storyAutoFormations = 0
    // Story mode: a party screen dialog was dismissed, so Battle Start still has to be pressed
    private var storyPartyStartPending = false
    // Story mode: index into storyNextRungs of the size NEXT was last found at
    private var storyNextRung: Int? = null
    // Story mode: when all sizes were last tried
    private var storyNextFullScan: TimeSource.Monotonic.ValueTimeMark? = null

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
            { isStoryNotice() } to { closeStoryNotice() },
            // After the X: pages that have both are closed rather than paged through
            { isStoryNoticeNext() } to { nextStoryNoticePage() },
            // before isInMenu: the MENU button stays visible behind this dialog
            { isStoryQuestStartConfirm() } to {
                storyTrace("Start (main loop)")
                locations.storyQuestStartClick.click()
            },
            { storyPartyDialog() != null } to { handleStoryPartyDialogs() },
            // After the dialogs: Battle Start also matches dimmed behind them
            { storyPartyButton() != null } to { pressStoryPartyButton() },
            // A party dialog showed up after Battle Start was pressed; press it again
            { storyPartyStartPending } to {
                storyPartyStartPending = false
                // The same Close button also appears on map notices; there Battle Start's
                // spot is the MENU button
                if (!isInMenu()) {
                    locations.menuStartQuestClick.click()
                    storyBattleStartAt = TimeSource.Monotonic.markNow()
                    2.seconds.wait()
                }
            },
            { battle.isIdle() } to {
                storyPartyStartPending = false
                storySkipPossible = false
                isInBattle = true
                battle.performBattle()
            },
            { isInMenu() } to { if (prefs.storyMode) storyMap() else menu() },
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

        // Loop through SCREENS until a Validator returns true
        while (true) {
            val actor = useSameSnapIn {
                screens
                    .asSequence()
                    .filter { (validator, _) -> validator() }
                    .map { (_, actor) -> actor }
                    .firstOrNull()
            }

            if (actor != null) {
                storyUnknownSince = null
                actor()
            } else if (prefs.storyMode && !isInBattle) {
                recoverFromUnknownStoryScreen()
            }

            // Story mode trades reaction time for a lighter load: every pass takes a screenshot
            (if (prefs.storyMode) prefs.storyScanInterval else 0.5.seconds).wait()
        }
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
        // The upstream spot is the reward icon of story quest banners, and of every banner in a
        // split screen, where the banners sit further left
        if (prefs.storyMode || prefs.isSplitScreen) {
            storyTrace("Picking the uppermost quest")
            locations.storyQuestPickClick.click()
        } else locations.menuSelectQuestClick.click()

        // With fast start, awaitStoryQuestStart() covers these checks without the 2.5 s wait
        if (!(prefs.storyMode && prefs.storyFastStart)) {
            afterSelectingQuest()
        }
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
        if (prefs.storyMode) {
            closeRepeatForStory()
            return
        }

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
            4.seconds.wait()
            startQuest()

            // Wait timer till battle starts.
            // Uses less battery to wait than to search for images for a few seconds.
            // Adjust according to device.
            5.seconds.wait()
        }
    }

    /**
     * Checks if the SKIP button exists on the screen.
     */
    private fun needsToStorySkip() =
        (prefs.storySkip || prefs.storyMode) && storySkipPossible &&
                locations.menuStorySkipRegion.exists(images[Images.StorySkip], similarity = 0.7)

    // Story mode: when SKIP was last pressed, and how often in a row the story stayed put
    private var storyLastSkipAt: TimeSource.Monotonic.ValueTimeMark? = null
    private var storySkipsInARow = 0

    private fun skipStory() {
        // SKIP stays on screen while the story waits for a choice, but does nothing there. So a
        // story that is still there right after a skip is waiting for one: pick the middle one
        // (the second of two). Any choice moves the story on.
        if (prefs.storyMode) {
            val last = storyLastSkipAt
            storySkipsInARow = if (last != null && last.elapsedNow() < STORY_SKIP_REPEAT_WINDOW) storySkipsInARow + 1 else 0
            storyLastSkipAt = TimeSource.Monotonic.markNow()

            if (storySkipsInARow >= 1) {
                storyTrace("SKIP did nothing: picking a choice")
                storySkipsInARow = 0
                storyLastSkipAt = null
                locations.storyChoiceClick.click()
                1.seconds.wait()
                return
            }
        }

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
     * The NEXT label is drawn at different sizes: 3D chapter maps (e.g. Lostbelt 7) zoom out
     * to roughly half the size of flat maps, and a template only matches within about 5% of
     * its own size. So both templates are tried at a ladder of sizes ("rungs").
     */
    private val storyNextRungs: List<List<Pattern>> by lazy {
        val big = images[Images.StoryNext]
        val small = images[Images.StoryNextSmall]

        (0..16).map { step ->
            val scale = 0.44 + 0.04 * step
            listOfNotNull(
                small.resize(small.size * (scale / STORY_NEXT_SMALL_SCALE)),
                if (scale >= 0.9) big.resize(big.size * scale) else null
            )
        }
    }

    private fun findStoryNextAt(rungs: Iterable<Int>): Pair<Int, Match>? =
        rungs
            .flatMap { rung ->
                storyNextRungs[rung].flatMap { template ->
                    locations.storyNextSearchRegion
                        .findAll(template, STORY_NEXT_SIMILARITY)
                        .map { rung to it }
                }
            }
            .maxByOrNull { (_, match) -> match.score }

    /**
     * Trying every size is expensive, and the zoom rarely changes within a chapter. So only
     * the sizes around the last hit are tried, and the full ladder at most every few seconds.
     * All checks share one screenshot.
     */
    private fun findStoryNext(): Match? = useSameSnapIn {
        val last = storyNextRung
        val near = last?.let { findStoryNextAt((it - 1).coerceAtLeast(0)..(it + 1).coerceAtMost(storyNextRungs.lastIndex)) }
        val found = near ?: run {
            val lastFull = storyNextFullScan
            if (lastFull != null && lastFull.elapsedNow() < STORY_NEXT_FULL_SCAN_INTERVAL) {
                null
            } else {
                storyNextFullScan = TimeSource.Monotonic.markNow()
                findStoryNextAt(storyNextRungs.indices)
            }
        }

        found?.let { (rung, match) ->
            storyNextRung = rung
            match
        }
    }

    /**
     * The top-left back button of the chapter map ("Terminal") or of its open quest list
     * ("Close"). In a split screen it sits further right, so a wide band is searched.
     */
    private fun findStoryBack(): Pair<Images, Match>? = useSameSnapIn {
        listOf(Images.StoryBackClose, Images.StoryBackTerminal)
            .firstNotNullOfOrNull { image ->
                locations.storyBackRegion.find(images[image], STORY_BUTTON_SIMILARITY)
                    ?.let { image to it }
            }
    }

    private fun storyNodeTapLocation(next: Match): Location {
        // The node sits about 3.8 heights of the NEXT lettering below its centre, on flat
        // and 3D maps alike
        val below = (next.region.height * STORY_NEXT_TO_NODE_HEIGHTS).roundToInt()
        return next.region.center + Location(0, below)
    }

    /**
     * Story mode: on the chapter map, taps the node under the NEXT label and then the
     * uppermost quest in the list that opens. Stops when no NEXT label shows up for a while,
     * e.g. at the end of a chapter or when the map scrolled the label out of view.
     */
    private fun storyMap() {
        // Back on the map, e.g. after withdrawing, which skips result()
        isInBattle = false

        // Right after picking a quest, MENU is still visible behind the start confirmation,
        // and so is the quest list's own NEXT badge. Leave the screen to the dialog handlers.
        val selected = storyQuestSelectedAt
        if (selected != null && selected.elapsedNow() < STORY_QUEST_SELECT_GRACE) {
            0.5.seconds.wait()
            return
        }

        val next = findStoryNext()
        if (next == null) {
            // Misses only count while they are back to back: any other screen in between
            // (a popup, a quest) starts a new window
            val now = TimeSource.Monotonic.markNow()
            val lastMiss = storyNextLastMiss
            storyNextLastMiss = now
            val missingSince = storyNextMissingSince
                ?.takeIf { lastMiss != null && lastMiss.elapsedNow() <= STORY_NEXT_FULL_SCAN_INTERVAL * 2 }
                ?: now.also { storyNextMissingSince = it }

            // No NEXT on this screen (a cleared chapter's map, an open quest list, NEXT out of
            // view, or a chapter just finished): go back towards the Terminal, which shows
            // NEXT on the next chapter. Entering a chapter also centres its map on the player.
            if (missingSince.elapsedNow() > STORY_BACK_AFTER && storyBackPresses < STORY_MAX_BACK_PRESSES) {
                val back = findStoryBack()
                if (back != null) {
                    val (image, match) = back
                    storyBackPresses++
                    storyTrace("No NEXT: pressing $image ($storyBackPresses)")
                    match.region.click()
                    if (image == Images.StoryBackTerminal) storyAtTerminal = true
                    storyNextMissingSince = TimeSource.Monotonic.markNow()
                    // The next screen may draw NEXT at another size
                    storyNextRung = null
                    storyNextFullScan = null
                    2.seconds.wait()
                    return
                }
            }

            if (missingSince.elapsedNow() > STORY_NEXT_GIVE_UP) {
                throw BattleExitException(ExitReason.StoryNextNotFound)
            }
            // Nothing to tap yet; don't spin on the map
            0.5.seconds.wait()
            return
        }
        storyNextMissingSince = null
        storyBackPresses = 0

        // The map pans and the label bobs after returning from a quest; let it settle,
        // then re-read the position so the tap lands on the node.
        1.seconds.wait()
        val settled = findStoryNext() ?: return

        storyTrace("NEXT ${settled.score.fmt()} at ${settled.region.center}, tapping node")
        storyNodeTapLocation(settled).click()

        // On the Terminal, NEXT marks the next chapter: tapping it opens the chapter's map,
        // where the next pass finds the chapter's own NEXT. There is no quest list to pick from.
        if (storyAtTerminal) {
            storyAtTerminal = false
            storyTrace("Entering the chapter from the Terminal")
            3.seconds.wait()
            return
        }
        // The quest list slides in
        (if (prefs.storyFastStart) 1.5.seconds else 2.seconds).wait()

        menu()
        storyQuestSelectedAt = TimeSource.Monotonic.markNow()
        storyNextMissingSince = null
        storyAutoFormations = 0

        awaitStoryQuestStart()
    }

    /**
     * After a quest is picked, waits for its start confirmation and presses Start, touching
     * nothing else. Returns once Start was pressed or the screen left the map (story, support
     * or party screen), or after 10 s.
     *
     * Any other tap here would land outside the dialog and cancel it: the main loop's "pick
     * the uppermost quest" spot is the quest's reward icon, just outside the dialog.
     */
    private fun awaitStoryQuestStart() {
        val since = TimeSource.Monotonic.markNow()
        var best = 0.0

        while (since.elapsedNow() < STORY_QUEST_SELECT_GRACE + 2.seconds) {
            // Everything afterSelectingQuest() checks once after 2.5 s, polled from the start
            var start: Match? = null
            var onMap = false
            var outOfPods = false
            var inventoryFull = false
            var podConfirm = false
            var stamina = false
            useSameSnapIn {
                start = locations.storyQuestStartRegion.find(
                    images[Images.StoryQuestStart],
                    similarity = STORY_TRACE_SIMILARITY
                )
                onMap = isInMenu()
                outOfPods = isInOrdealCallOutOfPodsScreen()
                inventoryFull = isInventoryFull()
                podConfirm = isInOrdealCallConfirmPodUseScreen()
                stamina = images[Images.Stamina] in locations.staminaScreenRegion
            }
            val startScore = start?.score ?: 0.0
            best = maxOf(best, startScore)

            when {
                outOfPods -> throw BattleExitException(ExitReason.LimitRuns(state.runs))
                inventoryFull -> throw BattleExitException(ExitReason.InventoryFull)
                stamina -> {
                    storyTrace("AP refill screen")
                    refill.refill()
                }
                podConfirm -> {
                    storyTrace("Ordeal Call pod confirmation: pressing")
                    locations.ordealCallConfirmPodUseRegion.center.click()
                    1.seconds.wait()
                }
                startScore >= STORY_QUEST_START_SIMILARITY -> {
                    storyTrace("Start ${startScore.fmt()}, pressing")
                    locations.storyQuestStartClick.click()
                    1.5.seconds.wait()
                    return
                }
                !onMap -> {
                    storyTrace("Left the map after picking the quest (best Start ${best.fmt()})")
                    return
                }
                else -> (if (prefs.storyFastStart) 0.3.seconds else 0.5.seconds).wait()
            }
        }

        storyTrace("No Start within 10 s (best ${best.fmt()}), MENU still showing")
    }

    /**
     * Story mode: Decide on the party edit screen, or Battle Start on the party confirmation.
     * Some special quests open the edit screen, where Battle Start's spot is Decide; Decide
     * then leads to the confirmation, whose Battle Start has to be pressed as well.
     */
    private fun storyPartyButton(): Pair<Images, Match>? {
        if (!prefs.storyMode) return null

        // Some quests label the confirmation's button "Start Quest" (クエスト開始) instead of
        // "Battle Start" (バトル開始): the shared 開始, cut from the Battle Start template, finds
        // it (1.0 on every party confirmation, at most 0.52 elsewhere)
        return listOf(Images.PartyDecide, Images.PartyBattleStart, Images.PartyStartSuffix)
            .firstNotNullOfOrNull { image ->
                locations.storyPartyButtonRegion.find(images[image], STORY_BUTTON_SIMILARITY)
                    ?.let { image to it }
            }
    }

    /**
     * Presses Decide or Battle Start once the screen has settled, and checks it took.
     *
     * FGO ignores taps while a screen is still fading in or loading, even with the button
     * already drawn. So the button has to be found twice, in the same place, a moment apart.
     * A press that took makes the button go away; waiting for that also keeps a second press
     * from landing on the loading screen behind it. A press that didn't take leaves the button,
     * and the next pass presses again.
     *
     * @return whether a button was pressed
     */
    private fun pressStoryPartyButton(): Boolean {
        val (firstImage, first) = useSameSnapIn { storyPartyButton() } ?: return false

        STORY_BUTTON_SETTLE.wait()
        val (image, button) = useSameSnapIn { storyPartyButton() } ?: return false
        val moved = (button.region.center.x - first.region.center.x).absoluteValue +
                (button.region.center.y - first.region.center.y).absoluteValue
        if (image != firstImage || moved > STORY_BUTTON_MAX_MOVE) {
            storyTrace("$image still moving, waiting")
            return false
        }

        storyTrace("$image ${button.score.fmt()}, pressing")
        storyPartyStartPending = false
        button.region.click()
        if (image != Images.PartyDecide) {
            storyBattleStartAt = TimeSource.Monotonic.markNow()
        }

        val tookEffect = locations.storyPartyButtonRegion.waitVanish(
            images[image],
            STORY_BUTTON_TAKE_EFFECT,
            STORY_BUTTON_SIMILARITY
        )
        if (tookEffect) {
            // Let the next screen come up before anything else looks at it
            1.seconds.wait()
        } else {
            storyTrace("$image didn't take, pressing again next pass")
        }
        return true
    }

    private enum class StoryPartyDialog { AutoFormation, Notice }

    // Story mode: when FGA last pressed the toolbar's Auto-form, which opens a known dialog
    private var storyToolbarAutoFormAt: TimeSource.Monotonic.ValueTimeMark? = null

    /**
     * Right after FGA pressed the toolbar's Auto-form, its dialog is expected, so its button is
     * accepted at a lower score: the template was cut from the other auto formation prompt.
     */
    private fun autoFormationSimilarity(): Double {
        val pressed = storyToolbarAutoFormAt
        return if (pressed != null && pressed.elapsedNow() < 10.seconds) {
            STORY_EXPECTED_AUTO_FORM_SIMILARITY
        } else STORY_BUTTON_SIMILARITY
    }

    /**
     * How well the full "Battle Start" template fits, which drops when a dialog dims the screen.
     * Null on screens whose button says "Start Quest" instead, where that can't be told.
     */
    private fun battleStartScore(): Double? =
        locations.storyPartyButtonRegion.find(images[Images.PartyBattleStart], STORY_TRACE_SIMILARITY)
            ?.score
            ?.takeIf { it >= STORY_BUTTON_SIMILARITY }

    /**
     * The toolbar's auto formation dialog has defeated the template on the user's emulator
     * (photos only, no capture to cut a better one from). FGA opened it itself, so when the
     * template misses but the screen behind got dimmed, as dialogs do, its "Auto-form" button
     * is tapped where it sits in the three photos. Without that dimming nothing is tapped: the
     * spot is a party slot when no dialog is open.
     */
    private fun acceptToolbarAutoFormationBlind(undimmedBattleStart: Double?) {
        if (useSameSnapIn { storyPartyDialog() } == StoryPartyDialog.AutoFormation) return

        val dimmed = battleStartScore()
        // With a "Start Quest" button there is nothing to compare: FGA pressed the toolbar
        // button at its fixed spot, so the dialog is all but certainly up
        val dialogUp = undimmedBattleStart == null || dimmed == null ||
                undimmedBattleStart - dimmed >= STORY_DIMMED_DROP
        storyTrace("Toolbar Auto-form: template missed, Battle Start ${undimmedBattleStart?.fmt()} -> ${dimmed?.fmt()}, dialog ${if (dialogUp) "up" else "not seen"}")

        if (dialogUp) {
            locations.storyToolbarAutoFormationAcceptClick.click()
            storyToolbarAutoFormAt = null
            storyPartyStartPending = true
            2.seconds.wait()
        }
    }

    private fun traceAutoFormationScore() {
        val best = locations.storyAutoFormationRegion
            .find(images[Images.StoryAutoFormation], STORY_TRACE_SIMILARITY)
        storyTrace("Toolbar Auto-form dialog: best ${best?.score?.fmt() ?: "<0.40"} at ${best?.region?.center}")
    }

    /**
     * Special story quests can open dialogs on the party screen that block Battle Start.
     */
    private fun storyPartyDialog(): StoryPartyDialog? = when {
        !prefs.storyMode -> null
        locations.storyAutoFormationRegion.exists(images[Images.StoryAutoFormation], similarity = autoFormationSimilarity()) ->
            StoryPartyDialog.AutoFormation
        locations.storyPartyCloseRegion.exists(images[Images.Close]) ->
            StoryPartyDialog.Notice
        else -> null
    }

    /**
     * Answers party screen dialogs until none shows up for a moment. Auto formation is
     * accepted: these quests don't use the saved parties, and the default party can be empty.
     */
    private fun handleStoryPartyDialogs() {
        var quietSince = TimeSource.Monotonic.markNow()
        val giveUp = TimeSource.Monotonic.markNow()

        while (giveUp.elapsedNow() < 15.seconds) {
            when (useSameSnapIn { storyPartyDialog() }) {
                StoryPartyDialog.AutoFormation -> {
                    val button = locations.storyAutoFormationRegion.find(
                        images[Images.StoryAutoFormation],
                        autoFormationSimilarity()
                    )
                    storyToolbarAutoFormAt = null
                    storyTrace("Auto formation prompt: Auto-form at ${button?.region?.center}")
                    button?.region?.click()
                    storyPartyStartPending = true
                    2.seconds.wait()
                    quietSince = TimeSource.Monotonic.markNow()
                }
                StoryPartyDialog.Notice -> {
                    // Tap the button where it was found: its height depends on the dialog
                    val close = locations.storyPartyCloseRegion.find(images[Images.Close])
                    storyTrace("Party notice: Close at ${close?.region?.center}")
                    close?.region?.click()
                    storyPartyStartPending = true
                    1.seconds.wait()

                    // A notice answering Battle Start says the party breaks the quest's
                    // formation conditions: let the game build one that fits
                    val startedAt = storyBattleStartAt
                    if (startedAt != null && startedAt.elapsedNow() < STORY_UNMET_CONDITIONS_WINDOW &&
                        storyAutoFormations < STORY_MAX_AUTO_FORMATIONS
                    ) {
                        storyBattleStartAt = null
                        storyAutoFormations++
                        storyTrace("Conditions not met: toolbar Auto-form ($storyAutoFormations)")
                        val undimmed = battleStartScore()
                        locations.storyAutoFormationToolbarClick.click()
                        storyToolbarAutoFormAt = TimeSource.Monotonic.markNow()
                        2.seconds.wait()
                        traceAutoFormationScore()
                        acceptToolbarAutoFormationBlind(undimmed)
                    }

                    quietSince = TimeSource.Monotonic.markNow()
                }
                null -> {
                    if (quietSince.elapsedNow() > 1.5.seconds) return
                    0.5.seconds.wait()
                }
            }
        }
    }

    /**
     * Debug mode only: shows what story mode recognised and where it tapped.
     */
    private fun storyTrace(step: String) {
        if (prefs.storyMode) {
            // Always logged, so "Share log" shows what happened; a toast only in debug mode
            messages.notify(ScriptNotify.StoryStep(step, toast = prefs.platformPrefs.debugMode))
        }
    }

    private fun Double.fmt() = "%.2f".format(this)

    private fun isStoryNotice() =
        prefs.storyMode &&
                locations.storyNoticeCloseRegion.exists(images[Images.StoryNoticeClose], similarity = STORY_BUTTON_SIMILARITY)

    private fun closeStoryNotice() {
        val close = locations.storyNoticeCloseRegion.find(images[Images.StoryNoticeClose], STORY_BUTTON_SIMILARITY)
            ?: return
        storyTrace("Notice: X ${close.score.fmt()}")
        close.region.click()
        1.seconds.wait()
    }

    private fun isStoryNoticeNext() =
        prefs.storyMode &&
                locations.storyNoticeNextRegion.exists(images[Images.StoryNoticeNext], similarity = STORY_BUTTON_SIMILARITY)

    private fun nextStoryNoticePage() {
        val next = locations.storyNoticeNextRegion.find(images[Images.StoryNoticeNext], STORY_BUTTON_SIMILARITY)
            ?: return
        storyTrace("Notice: Next ${next.score.fmt()}")
        next.region.click()
        1.seconds.wait()
    }

    private fun isStoryQuestStartConfirm() =
        prefs.storyMode && locations.storyQuestStartRegion.exists(images[Images.StoryQuestStart], similarity = STORY_BUTTON_SIMILARITY)

    /**
     * Story mode is meant to run unattended through notices nobody wrote a handler for:
     * rewards, unlock announcements, tutorials, login bonuses. When no handler has recognised
     * the screen for a while, press Close or OK if one is showing, else tap the middle of the
     * screen once, then wait again. Never during a battle, whose animations are unrecognised
     * screens too.
     */
    private fun recoverFromUnknownStoryScreen() {
        val since = storyUnknownSince
            ?: TimeSource.Monotonic.markNow().also { storyUnknownSince = it }
        if (since.elapsedNow() < STORY_UNKNOWN_SCREEN_WAIT) return

        val button = useSameSnapIn {
            locations.storyRecoverRegion.find(images[Images.Close])
                ?: locations.storyRecoverRegion.find(images[Images.Ok])
        }

        if (button != null) {
            storyTrace("Unknown screen: button at ${button.region.center}")
            button.region.click()
        } else {
            storyTrace("Unknown screen: tapping the middle")
            locations.middleOfScreenClick.click()
        }

        storyUnknownSince = TimeSource.Monotonic.markNow()
    }

    /**
     * Story mode never repeats a quest: the next one is a different node on the map.
     */
    private fun closeRepeatForStory() {
        val close = locations.storyRepeatCloseRegion.find(images[Images.Close])
        if (close != null) {
            close.region.click()
        } else {
            val repeat = findRepeatButton()?.region ?: return
            // Close sits mirrored to Repeat around the screen centre
            Location(2 * locations.scriptArea.center.x - repeat.center.x, repeat.center.y).click()
        }
        storySkipPossible = true
    }

    /**
     * Starts the quest after the support has already been selected. The following features are done optionally:
     * 1. The configured party is selected if it is set in the selected AutoSkill config
     * 2. A boost item is selected if [IPreferences.boostItemSelectionMode] is set (needed in some events)
     * 3. The story is skipped if [IPreferences.storySkip] is activated
     */
    private

    fun startQuest() {
        if (prefs.storyMode) {
            handleStoryPartyDialogs()
            storyPartyStartPending = false
        }

        partySelection.selectParty()

        // Story mode presses the button it can see, once settled, and checks it took; the
        // main loop retries if it didn't. Elsewhere, the stock blind tap.
        if (!(prefs.storyMode && pressStoryPartyButton())) {
            locations.menuStartQuestClick.click()
            storyBattleStartAt = TimeSource.Monotonic.markNow()
        }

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
            confirmPodUsage -> {
                storyTrace("Ordeal Call pod confirmation: pressing")
                locations.ordealCallConfirmPodUseRegion.center.click()
            }
        }

        refill.refill()
    }

    private companion object {
        // Over docs/reference-images/Jp/story-map, the worst true match is 0.72 and the
        // best false match 0.47
        const val STORY_NEXT_SIMILARITY = 0.6
        // story_next_small.png was cut from a map drawn at 0.7x the size of story_next.png
        const val STORY_NEXT_SMALL_SCALE = 0.7
        const val STORY_NEXT_TO_NODE_HEIGHTS = 3.8
        val STORY_NEXT_FULL_SCAN_INTERVAL = 3.seconds
        val STORY_NEXT_GIVE_UP = 20.seconds
        val STORY_QUEST_SELECT_GRACE = 8.seconds
        val STORY_BACK_AFTER = 8.seconds
        val STORY_SKIP_REPEAT_WINDOW = 5.seconds
        // Decide / Battle Start: found twice this far apart, moved at most this much (1440p)
        val STORY_BUTTON_SETTLE = 0.8.seconds
        const val STORY_BUTTON_MAX_MOVE = 8
        val STORY_BUTTON_TAKE_EFFECT = 5.seconds
        const val STORY_MAX_BACK_PRESSES = 2
        val STORY_UNKNOWN_SCREEN_WAIT = 8.seconds
        // Battle Start can be pressed from startQuest(), which then waits ~7 s more
        val STORY_UNMET_CONDITIONS_WINDOW = 12.seconds
        const val STORY_MAX_AUTO_FORMATIONS = 3
        // Dialog buttons cut from 960x540 screenshots; device captures are sharper and score
        // lower. Their best false match over the reference screenshots is 0.5.
        const val STORY_BUTTON_SIMILARITY = 0.7
        // While waiting for the start confirmation only; the best false match there is 0.33
        const val STORY_QUEST_START_SIMILARITY = 0.6
        // Best false match of the Auto-form template over the reference screenshots is 0.50
        const val STORY_EXPECTED_AUTO_FORM_SIMILARITY = 0.6
        // Battle Start scores 1.0 on the bare party screen, 0.82-0.93 dimmed behind a dialog
        const val STORY_DIMMED_DROP = 0.04
        // Lowest score the trace reports
        const val STORY_TRACE_SIMILARITY = 0.4
    }
}
