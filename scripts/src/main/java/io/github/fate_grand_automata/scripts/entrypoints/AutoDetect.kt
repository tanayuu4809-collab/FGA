package io.github.fate_grand_automata.scripts.entrypoints

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.SharkRecognition
import io.github.fate_grand_automata.scripts.enums.ScriptModeEnum
import io.github.fate_grand_automata.scripts.modules.AutoSkillSetup
import io.github.fate_grand_automata.scripts.modules.EnhancementScreen
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject

@ScriptScope
class AutoDetect @Inject constructor(
    api: IFgoAutomataApi,
    private val autoSkillSetup: AutoSkillSetup,
    private val enhancementScreen: EnhancementScreen,
) : IFgoAutomataApi by api {
    fun get(): ScriptModeEnum {
        val mode = useSameSnapIn { detectMode() }
        SharkRecognition.screen(mode.name)

        if (mode == ScriptModeEnum.Skill) {
            autoSkillSetup.readSkillScreen()
        }

        return mode
    }

    private fun detectMode(): ScriptModeEnum {
        val emberSearchRegion = locations.scriptArea.let {
            it.copy(width = it.width / 3)
        }
        val supportFallbackRegion = locations.scriptArea.let {
            val width = it.width / 3
            it.copy(x = it.right - width, width = width)
        }

        return when {
            images[Images.FriendSummon] in locations.fp.summonCheck ||
                    findImage(locations.fp.continueSummonRegion, Images.FPSummonContinue) ||
                    images[Images.FriendSummon] in locations.fp.initialSummonCheck ->
                ScriptModeEnum.FP

            images[Images.LotteryBoxFinished] in locations.lottery.checkRegion || images[Images.LotteryBoxFinished] in locations.lottery.finishedRegion ->
                ScriptModeEnum.Lottery

            listOf(images[Images.GoldXP], images[Images.SilverXP], images[Images.Gold5StarXP]) in emberSearchRegion ->
                ScriptModeEnum.PresentBox

            // SHARK 9 split-screen: the window crop can include system insets.
            // Search the expected right-hand strip first; fall back to the full
            // FGO script area so a shifted support button still selects the
            // native Support Image Maker flow instead of generic Battle.
            (locations.support.confirmSetupButtonRegion.exists(images[Images.SupportConfirmSetupButton], similarity = 0.75) ||
                    supportFallbackRegion.exists(images[Images.SupportConfirmSetupButton], similarity = 0.70)) ->
                ScriptModeEnum.SupportImageMaker

            enhancementScreen.isSkillEnhancementMenu() ->
                ScriptModeEnum.Skill

            mapOf(
                images[Images.ServantAutoSelect] to locations.servant.servantAutoSelectRegion,
                images[Images.ServantAutoSelectOff] to locations.servant.servantAutoSelectRegion,
                images[Images.ServantAscensionBanner] to locations.enhancementBannerRegion
            ).exists()->
                ScriptModeEnum.ServantLevel

            enhancementScreen.isNothingSelected() ->
                ScriptModeEnum.CEBomb

            else -> ScriptModeEnum.Battle
        }
    }
}