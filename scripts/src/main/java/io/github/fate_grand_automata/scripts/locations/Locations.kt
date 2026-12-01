package io.github.fate_grand_automata.scripts.locations

import io.github.fate_grand_automata.scripts.enums.RefillResourceEnum
import io.github.fate_grand_automata.scripts.models.BoostItem
import io.github.lib_automata.Location
import io.github.lib_automata.Region
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject

@ScriptScope
class Locations @Inject constructor(
    scriptAreaTransforms: IScriptAreaTransforms,
    val fp: FPLocations,
    val lottery: LotteryLocations,
    val support: SupportScreenLocations,
    val attack: AttackScreenLocations,
    val battle: BattleScreenLocations,
    val servant: ServantLevelLocations,
    val skill: SkillLocations,
) : IScriptAreaTransforms by scriptAreaTransforms {

    val continueRegion = Region(120, 1000, 800, 300).xFromCenter()

    val continueBoostClick = Location(-20, 1120).xFromCenter()

    val inventoryFullRegion = Region(-280, 860, 560, 190).xFromCenter()

    val ordealCallConfirmPodUseRegion = Region(190, 1096, 420, 62).xFromCenter()

    val ordealCallOutOfPodsRegion = Region(-112, 1088, 219, 72).xFromCenter()

    val ordealCallOutOfPodsClick = Location(-2, 1124).xFromCenter()

    val interludeCloseClick = Location(-399, 1125).xFromCenter()
    val interludeEndScreenClose = Region(-515, 1080, 230, 90).xFromCenter()

    val menuScreenRegion =
        (if (isWide)
            Region(-600, 1200, 600, 240)
        else Region(-460, 1200, 460, 240))
            .xFromRight()

    val menuSelectQuestClick =
        (if (isWide)
            Location(-460, 440)
        else Location(-270, 440))
            .xFromRight()

    val menuStartQuestClick =
        (if (isWide)
            Location(-350, -160)
        else Location(-160, -90))
            .xFromRight()
            .yFromBottom()

    val menuStorySkipYesClick = Location(320, 1100).xFromCenter()

    /**
     * Story mode: the uppermost quest's title row. [menuSelectQuestClick] lands on the reward
     * item icon of story quest banners, which shows the item instead of picking the quest.
     */
    val storyQuestPickClick = Location(-693, 280).xFromRight()

    val retryRegion = Region(20, 1000, 700, 300).xFromCenter()

    val staminaScreenRegion = Region(-680, 200, 300, 300).xFromCenter()
    val staminaOkClick = Location(370, 1120).xFromCenter()
    val staminaCloseClick = Location(0, 1240).xFromCenter()

    val withdrawRegion = Region(-880, 540, 1800, 333).xFromCenter()
    val withdrawAcceptClick = Location(485, 720).xFromCenter()
    val withdrawCloseClick = Location(-10, 1140).xFromCenter()

    fun locate(refillResource: RefillResourceEnum): List<Location> {
        //scroll bar click location
        val scrollBarLoc = when (refillResource) {
            RefillResourceEnum.Copper -> 1040
            else -> 300
        }.let { y -> Location(750, y).xFromCenter() }

        val resourceLoc = when (refillResource) {
            RefillResourceEnum.Copper -> 980
            RefillResourceEnum.Bronze -> 1140
            RefillResourceEnum.Silver -> 922
            RefillResourceEnum.Gold -> 634
            RefillResourceEnum.SQ -> 345
        }.let { y -> Location(-530, y).xFromCenter() }
        return listOf(scrollBarLoc, resourceLoc)
    }

    fun locate(boost: BoostItem.Enabled) = when (boost) {
        BoostItem.Enabled.Skip -> Location(1652, 1304)
        BoostItem.Enabled.BoostItem1 -> Location(1280, 418)
        BoostItem.Enabled.BoostItem2 -> Location(1280, 726)
        BoostItem.Enabled.BoostItem3 -> Location(1280, 1000)
    }.xFromCenter()

    val selectedPartyRegion = Region(-370, 62, 740, 72).xFromCenter()
    
    val partySelectionArray: List<Location> = (0..14).map {
        // Party 8 is on the center
        Location(((it - 7) * 50), 100).xFromCenter()
    }

    val menuStorySkipRegion = Region(960, 20, 300, 120).xFromCenter()

    /**
     * Story mode: the NEXT label floats above the next main-story node on the chapter map.
     */
    // The node is drawn below NEXT, so a NEXT in the bottom fifth would point off screen
    val storyNextSearchRegion = scriptArea.copy(height = scriptArea.height * 4 / 5)

    /**
     * Story mode: "Start" / "Start Quest" on the confirmation that some story quests show
     * after being selected ("party is formed right before the battle", "no battle").
     */
    val storyQuestStartRegion = Region(120, 1050, 560, 150).xFromCenter()
    val storyQuestStartClick = Location(400, 1124).xFromCenter()

    /**
     * Story mode, party screen of special quests: "Auto-form" on the auto formation prompts,
     * and "Close" on notices (formation conditions or restrictions, battle hints). Dialog
     * heights differ, so both buttons are searched over a tall band and tapped where found:
     * the prompt opened from the toolbar is shorter, putting its Auto-form about 90px higher,
     * and the hint dialog's Close sits about 76px higher than the other notices'.
     */
    val storyAutoFormationRegion = Region(240, 1000, 680, 320).xFromCenter()
    val storyPartyCloseRegion = Region(-200, 1020, 400, 300).xFromCenter()

    /**
     * Story mode: the bottom-right button of the party edit screen (Decide) and of the party
     * confirmation screen (Battle Start). Both sit where [menuStartQuestClick] taps.
     */
    val storyPartyButtonRegion = Region(-700, -200, 700, 190).xFromRight().yFromBottom()

    /**
     * Story mode: "Auto-form" in the party screen's bottom toolbar (third button), measured on
     * 16:9 screenshots only.
     */
    val storyAutoFormationToolbarClick = Location(600, 1365)

    /**
     * Story mode: "Auto-form" on the dialog the toolbar's Auto-form opens, as measured on three
     * photos of it (y 1122-1138 at 1440p; the button is about 70 high).
     */
    val storyToolbarAutoFormationAcceptClick = Location(565, 1132).xFromCenter()

    /**
     * Story mode: where to look for Close / OK on a screen none of the handlers knows.
     */
    val storyRecoverRegion = Region(-700, 700, 1400, 700).xFromCenter()

    /**
     * Story mode: the diamond X closing large notices (feature unlocks, chapter openings,
     * tutorials) in the top-right corner.
     */
    val storyNoticeCloseRegion = Region(-200, 0, 200, 180).xFromRight()

    /**
     * Story mode: the top-left back button of the chapter map or its quest list.
     */
    val storyBackRegion = Region(0, 0, 800, 280)

    /**
     * Story mode: "Next" on paged notices (e.g. the Grand Battle introduction).
     */
    val storyNoticeNextRegion = Region(-560, -180, 560, 180).xFromRight().yFromBottom()

    /**
     * Story mode: "Close" on the repeat dialog, mirrored from [continueRegion].
     */
    val storyRepeatCloseRegion = Region(-920, 1000, 800, 300).xFromCenter()
    val menuStorySkipClick = Location(1080, 80).xFromCenter()

    /**
     * Story mode: a story choice. Choices are centred bars; this hits the second of two, or the
     * middle one of three.
     */
    val storyChoiceClick = Location(0, 690).xFromCenter()

    val resultFriendRequestRegion = Region(600, 150, 100, 94).xFromCenter()
    val resultFriendRequestRejectClick = Location(-680, 1200).xFromCenter()
    val resultMatRewardsRegion = Region(800, 1220, 280, 130).xFromCenter()
    // In a split screen, taps this low land on the window divider's handle just below FGO
    val resultClick = Location(320, if (isSplitScreen) 1250 else 1350).xFromCenter()
    val resultQuestRewardRegion = Region(350, 140, 370, 250).xFromCenter()
    val resultDropScrollbarRegion = Region(980, 167, 100, 88).xFromCenter()
    val resultDropScrollEndClick = Location(1030, 968).xFromCenter()
    val resultMasterExpRegion = Region(0, 350, 400, 110).xFromCenter()
    val resultMasterLvlUpRegion = Region(710, 160, 250, 270).xFromCenter()
    val resultScreenRegion = Region(-1180, 300, 700, 200).xFromCenter()
    val resultBondRegion = Region(720, 600, 120, 400).xFromCenter()

    val resultCeRewardRegion = Region(-230, 1216, 33, 28).xFromCenter()
    val resultCeRewardDetailsRegion = Region(if (isWide) 193 else 0, 512, 135, 115)
    val resultCeRewardCloseClick = Location(if (isWide) 265 else 80, 60)

    val giftBoxSwipeStart = Location(120, if (canLongSwipe) 1200 else 1050).xFromCenter()
    val giftBoxSwipeEnd = Location(120, if (canLongSwipe) 350 else 575).xFromCenter()

    val emptyEnhanceRegion = when (isWide) {
        true -> Region(-1100, 600, 400, 400).xFromCenter()
        false -> Region(200, 600, 400, 400)
    }
    val ceEnhanceClick = Location(200, 600)
    val levelOneCERegion = Region(160, 380, 1840, 900)

    val npStartedRegion = Region(-400, 500, 800, 400).xFromCenter()

    val rankUpRegion = Region(270, 730, 220, 340).xFromCenter()

    val middleOfScreenClick = Location(0, 720).xFromCenter()

    /**
     * The following region are used for the various enhancement screen listed below:
     * Skill Upgrade, Ascension, Append Upgrade and Grail
     */
    val enhancementBannerRegion = when(isWide) {
        true -> Region(-412, 282, 241, 37).xFromCenter()
        false -> Region(-413, 324, 241, 37).xFromCenter()
    }

    val enhancementClick = when (isWide) {
        false -> Location(-281, 1343).xFromRight()
        true -> Location(-396, 1284).xFromRight()
    }

    val tempServantEnhancementRegion = Region(176, 1080, 480, 104).xFromCenter()

    val enhancementSkipRapidClick = Location(0, 1400).xFromCenter()

    val tempServantEnhancementLocation = Location(402, 1124).xFromCenter()
}
