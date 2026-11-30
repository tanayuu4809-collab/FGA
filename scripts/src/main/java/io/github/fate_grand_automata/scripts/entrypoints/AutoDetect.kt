package io.github.fate_grand_automata.scripts.entrypoints

import io.github.fate_grand_automata.scripts.IFgoAutomataApi
import io.github.fate_grand_automata.scripts.Images
import io.github.fate_grand_automata.scripts.SharkRecognition
import io.github.fate_grand_automata.scripts.enums.ScriptModeEnum
import io.github.fate_grand_automata.scripts.modules.AutoSkillSetup
import io.github.fate_grand_automata.scripts.modules.EnhancementScreen
import io.github.lib_automata.Size
import io.github.lib_automata.dagger.ScriptScope
import kotlin.math.abs
import kotlin.math.roundToInt
import javax.inject.Inject

@ScriptScope
class AutoDetect @Inject constructor(
    api: IFgoAutomataApi,
    private val autoSkillSetup: AutoSkillSetup,
    private val enhancementScreen: EnhancementScreen,
) : IFgoAutomataApi by api {
    fun get(): ScriptModeEnum {
        var mode = useSameSnapIn { detectMode() }
        // On SHARK 9's narrow split-screen FGO surface the support button is
        // rendered smaller than the standard 720p FGA image. Try a color,
        // multi-scale match only when ordinary detection yielded Battle.
        if (mode == ScriptModeEnum.Battle && useColor { useSameSnapIn { isSmallSupportPicker() } }) {
            mode = ScriptModeEnum.SupportImageMaker
        }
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

        return when {
            images[Images.FriendSummon] in locations.fp.summonCheck ||
                    findImage(locations.fp.continueSummonRegion, Images.FPSummonContinue) ||
                    images[Images.FriendSummon] in locations.fp.initialSummonCheck ->
                ScriptModeEnum.FP

            images[Images.LotteryBoxFinished] in locations.lottery.checkRegion || images[Images.LotteryBoxFinished] in locations.lottery.finishedRegion ->
                ScriptModeEnum.Lottery

            listOf(images[Images.GoldXP], images[Images.SilverXP], images[Images.Gold5StarXP]) in emberSearchRegion ->
                ScriptModeEnum.PresentBox

            locations.support.confirmSetupButtonRegion.exists(images[Images.SupportConfirmSetupButton], similarity = 0.75) ->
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

    /**
     * A split-screen-only fallback. The stock grayscale template is about 15-20%
     * larger than the actual support row button on SHARK 9. A single low-scoring
     * color match would be unsafe, so require two vertically separated matches
     * in the right third of FGO's viewport, where these buttons repeat per row.
     * This does not synthesize success if the screenshot is blank or unrelated.
     */
    private fun isSmallSupportPicker(): Boolean {
        val area = locations.scriptArea
        val rightThird = area.copy(
            x = area.right - area.width / 3,
            width = area.width / 3
        )
        val original = images[Images.SupportConfirmSetupButton]
        for (ratio in doubleArrayOf(0.80, 0.85, 0.75, 0.90)) {
            val width = (original.width * ratio).roundToInt().coerceAtLeast(1)
            val height = (original.height * ratio).roundToInt().coerceAtLeast(1)
            val scaled = original.resize(Size(width, height))
            val matches = try {
                rightThird.findAll(scaled, similarity = 0.65)
            } finally {
                scaled.close()
            }
            for (i in matches.indices) {
                for (j in i + 1 until matches.size) {
                    val a = matches[i].region.center
                    val b = matches[j].region.center
                    if (abs(a.x - b.x) <= width && abs(a.y - b.y) >= height * 2) {
                        return true
                    }
                }
            }
        }
        return false
    }

}