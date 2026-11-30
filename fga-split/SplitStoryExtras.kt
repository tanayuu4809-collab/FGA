package io.github.fate_grand_automata.runner

import android.graphics.Bitmap
import android.os.SystemClock
import android.util.Base64
import io.github.fate_grand_automata.imaging.DroidCvPattern
import io.github.fate_grand_automata.scripts.IStoryExtras
import io.github.fate_grand_automata.scripts.enums.GameServer
import io.github.fate_grand_automata.scripts.prefs.IPreferences
import io.github.lib_automata.AutomataApi
import io.github.lib_automata.ColorManager
import io.github.lib_automata.Location
import io.github.lib_automata.ScreenshotManager
import io.github.lib_automata.dagger.ScriptScope
import javax.inject.Inject
import kotlin.math.*

/** Adapted from the user's v12R MapNextDetector, PairedAnchorDetector and StoryActionGate.
 * One FGA-owned capture and gesture path, no independent worker. */
@ScriptScope
class SplitStoryExtras @Inject constructor(
    @dagger.hilt.android.qualifiers.ApplicationContext private val context: android.content.Context,
    private val prefs: IPreferences,
    private val captures: ScreenshotManager,
    private val colors: ColorManager,
    private val api: AutomataApi
) : IStoryExtras {
    private data class Hit(val kind: Int, val x: Float, val y: Float, val score: Float, val stamp: IntArray? = null)
    private val chapterReader = lazy { ChapterPopupReader(context) }
    override fun close() { if(chapterReader.isInitialized()) chapterReader.value.close(); reset(); resetSpecial() }
    private var candidate: Hit? = null
    private var observed = 0
    private var absent = 0
    private var taps = 0
    private var lastTap = 0L
    private var nextTapStartedUnfocused = false
    private var specialCandidate: Hit? = null
    private var specialTaps = 0
    private var specialLastTap = 0L
    private var specialTapStartedUnfocused = false
    private var partyResume = false
    override fun resetSpecial() { specialCandidate=null; specialTaps=0; specialLastTap=0L; specialTapStartedUnfocused=false; partyResume=false }
    override fun inputFocusStatus(): Boolean? = io.github.fate_grand_automata.accessibility.SplitTarget.inputFocusStatus()
    override fun reset() { candidate=null; observed=0; absent=0; taps=0; lastTap=0L; nextTapStartedUnfocused=false }

    override fun handle(allowNext: Boolean): Boolean {
        val mask = if (!allowNext || !prefs.suzuneStoryNext) 0 else
            (if (prefs.suzuneNextCommon) 1 else 0) or
            (if (prefs.suzuneNextOrleans) 2 else 0) or
            (if (prefs.suzuneNextSeptem) 4 else 0)
        if (prefs.gameServer !is GameServer.Jp || (mask==0 && !prefs.suzuneStoryTutorial && !(allowNext && prefs.suzuneChapterPopup))) {
            reset()
            return false
        }
        val hit = colors.useColor {
            captures.useSameSnapIn {
                val source=(captures.getScreenshot() as DroidCvPattern).asBitmap()
                try {
                    if(source.width<500 || source.width<=source.height) null else {
                        val h=(source.height*768f/source.width).roundToInt()
                        if(h !in 240..550) null else {
                            val small=Bitmap.createScaledBitmap(source,768,h,true)
                            try {
                                val p=IntArray(768*h)
                                small.getPixels(p,0,768,0,0,768,h)
                                val frame=Frame(p,h)
                                val seen=(if(prefs.suzuneStoryTutorial) frame.tutorial() else null)
                                    ?: (if(mask!=0 && !frame.detailOpen()) frame.next(mask) else null)
                                    ?: (if(allowNext && prefs.suzuneChapterPopup && !frame.detailOpen()) {
                                        chapterReader.value.find(source)?.let { result ->
                                            if(result.x != null && result.y != null)
                                                Hit(result.kind,result.x*768f/source.width,result.y*h/source.height,.9f)
                                            else if(result.kind==4) frame.unlockX() else null
                                        }
                                    } else null)
                                seen?.copy(x=seen.x*source.width/768f*2f,
                                    y=seen.y*source.height/h*2f)
                            } finally { if(small!==source) small.recycle() }
                        }
                    }
                } finally { source.recycle() }
            }
        }
        if(hit==null) {
            if(++absent>=2 || taps==0) reset()
            return false
        }
        val old=candidate
        val moved=old==null || old.kind!=hit.kind || abs(old.x-hit.x)>100 || abs(old.y-hit.y)>100
        if(moved) { reset(); candidate=hit; observed=1; return true }
        absent=0
        val elapsed = SystemClock.elapsedRealtime() - lastTap
        // A new, independently recognized NEXT with the same stable location is
        // required; a focus change by itself never authorizes a second tap.
        val quickRetry = taps==1 && prefs.suzuneFocusRetry &&
            nextTapStartedUnfocused && elapsed>=400L &&
            old != null && abs(old.x-hit.x)<=24 && abs(old.y-hit.y)<=24 &&
            inputFocusStatus()==true
        if(taps==0 && ++observed>=2 ||
            (hit.kind==1 && taps==1 && elapsed>=6500L || quickRetry)) {
            nextTapStartedUnfocused = taps==0 && prefs.suzuneFocusRetry && inputFocusStatus()==false
            taps++
            lastTap=SystemClock.elapsedRealtime()
            with(api) { Location(hit.x.roundToInt(),hit.y.roundToInt()).click() }
        }
        return true
    }

    override fun handleSpecial(allowChoice: Boolean, allowParty: Boolean): Boolean {
        val choice = allowChoice && prefs.suzuneStoryChoice
        val conditions = allowParty && prefs.suzunePartyConditions
        val autoParty = allowParty && prefs.suzuneAutoPartyNo
        if (prefs.gameServer !is GameServer.Jp || !(choice || conditions || autoParty || partyResume)) return false
        val hit = colors.useColor {
            captures.useSameSnapIn {
                val source=(captures.getScreenshot() as DroidCvPattern).asBitmap()
                try {
                    if(source.width<320 || source.width<=source.height) null else {
                        val h=(source.height*768f/source.width).roundToInt()
                        if(h !in 220..600) null else {
                            val small=Bitmap.createScaledBitmap(source,768,h,true)
                            try {
                                val p=IntArray(768*h)
                                small.getPixels(p,0,768,0,0,768,h)
                                Frame(p,h).special(conditions,autoParty,choice,allowParty && partyResume)
                                    ?.let { it.copy(x=it.x*source.width/768f*2f,y=it.y*source.height/h*2f) }
                            } finally { if(small!==source) small.recycle() }
                        }
                    }
                } finally { source.recycle() }
            }
        }
        if(hit==null) {
            if(specialCandidate?.kind==13 && specialTaps>0) partyResume=false
            specialCandidate=null; specialTaps=0; specialLastTap=0L; specialTapStartedUnfocused=false
            return false
        }
        val previous=specialCandidate
        val changedChoice = hit.kind==12 && previous?.stamp?.let { old ->
            hit.stamp?.let { fresh ->
                old.size!=fresh.size || old.indices.count { abs(old[it]-fresh[it])>50 } > old.size*.12
            }
        } == true
        if(previous==null || previous.kind!=hit.kind || abs(previous.x-hit.x)>24 || abs(previous.y-hit.y)>24 || changedChoice) {
            specialCandidate=hit;specialTaps=0;specialLastTap=0L;specialTapStartedUnfocused=false
            return true
        }
        val now=SystemClock.elapsedRealtime()
        // The ordinary intended action remains the only tap target.
        // A fresh match of the same dialog/choice is required before retrying.
        val quickRetry = specialTaps==1 && prefs.suzuneFocusRetry &&
            specialTapStartedUnfocused && now-specialLastTap>=400L &&
            inputFocusStatus()==true
        if(specialTaps==0 || (specialTaps==1 && (now-specialLastTap>=1000L || quickRetry))) {
            specialTapStartedUnfocused = specialTaps==0 && prefs.suzuneFocusRetry &&
                inputFocusStatus()==false
            specialTaps++;specialLastTap=now
            if(hit.kind==10 || hit.kind==11) partyResume=true
            // Keep a pending start until its screen disappears; a missed first tap
            // must not erase the ability to verify and retry that same button.
            with(api) { Location(hit.x.roundToInt(),hit.y.roundToInt()).click() }
        }
        return true
    }

    private data class Glyph(val w:Int,val h:Int,val ref:Int,val group:Int,val encoded:String) {
        val bits by lazy {
            val data=Base64.decode(encoded,Base64.DEFAULT)
            BooleanArray(416){ i -> ((data[i/8].toInt() and 255) shr (7-i%8) and 1)!=0 }
        }
        val positives by lazy { bits.count { it } }
    }
    private data class Anchor(val w:Int,val h:Int,val x:Int,val y:Int,val encoded:String) {
        val values by lazy { Base64.decode(encoded,Base64.DEFAULT).map { it.toInt() and 255 }.toIntArray() }
    }
    private class Frame(val p:IntArray,val h:Int) {
        private val w=768
        private fun pixel(x:Int,y:Int)=p[y*w+x]
        private fun gray(c:Int)=((c shr 16 and 255)*77+(c shr 8 and 255)*150+(c and 255)*29) shr 8
        private fun gold(c:Int):Boolean {
            val r=c shr 16 and 255; val g=c shr 8 and 255; val b=c and 255
            return r>=155 && g>=95 && b<=155 && 100*r>=94*g && 100*g>=113*b
        }
        private fun blue(c:Int):Boolean {
            val r=c shr 16 and 255;val g=c shr 8 and 255;val b=c and 255
            return b>r*1.28 && b>g*1.12 && b>70
        }
        private fun corr(a:IntArray,x:Int,y:Int,bw:Int,bh:Int,cols:Int,rows:Int):Double {
            if(x<0||y<0||bw<5||bh<5||x+bw>w||y+bh>h) return -1.0
            var sa=0.0;var sb=0.0;var aa=0.0;var bb=0.0;var ab=0.0
            for(j in 0 until rows) for(i in 0 until cols) {
                val av=a[j*cols+i].toDouble()
                val bv=gray(pixel(x+min(bw-1,((i+.5)*bw/cols).roundToInt()),
                    y+min(bh-1,((j+.5)*bh/rows).roundToInt()))).toDouble()
                sa+=av;sb+=bv;aa+=av*av;bb+=bv*bv;ab+=av*bv
            }
            val n=(cols*rows).toDouble()
            val denom=sqrt(max(0.0,(aa-sa*sa/n)*(bb-sb*sb/n)))
            return if(denom>0) (ab-sa*sb/n)/denom else -1.0
        }
        private fun regionStats(x0:Int,y0:Int,x1:Int,y1:Int):Pair<Double,Double> {
            var n=0;var blues=0;var brightness=0L
            for(y in y0 until y1 step 2) for(x in x0 until x1 step 2) {
                val c=pixel(x*w/320,y*h/180)
                n++; if(blue(c)) blues++;brightness+=gray(c)
            }
            return blues.toDouble()/n to brightness.toDouble()/n
        }
        // Grayscale anchors sampled from the user's actual JP screenshots.
        // Coordinates are normalized independently in x/y for split aspect ratios.
        private fun anchored(hex:String,x:Int,y:Int,bw:Int,bh:Int,cols:Int,rows:Int,threshold:Double):Boolean {
            val a=IntArray(hex.length){hex[it].digitToInt(16)*17}
            for(dy in intArrayOf(0,-2,2,-4,4)) for(dx in intArrayOf(0,-2,2,-4,4)) {
                if(corr(a,((x+dx)*w/691f).roundToInt(),((y+dy)*h/462f).roundToInt(),
                    (bw*w/691f).roundToInt(),(bh*h/462f).roundToInt(),cols,rows)>=threshold) return true
            }
            return false
        }
        fun special(conditions:Boolean,autoParty:Boolean,choice:Boolean,resume:Boolean):Hit? {
            fun at(kind:Int,x:Int,y:Int)=Hit(kind,x*w/691f,y*h/462f,.95f)
            if(conditions || autoParty || resume) {
                val panel=regionStats(78,40,242,126).first
                if(panel>.45) {
                    val condition=anchored("6666666666655666656666645565666669999a56667a565c55565e68566666953333634576466dbd966dc8566665cb854c5d569555994c558bdbaa5666688aab6d54966456d975cba7447666a794446d98ca55ba5cd4cc48566676599aba5d48ed6455c6558bacba5676aa9bcb5b38e9456cd6768b5865667689baba59b5d9977cbd758b67576676498aba667b5d7685b5c58b684676775758496765766567a7567a675777767777777777777777767666666666",309,48,73,28,30,12,0.65) &&
                        anchored("ffffefffefffefffffffffffffffeeee643a43cebeeeeeeeeeeeeeeedddd363885cd5da5ee5560eeeeeedddd3858c6cc5e57dddd0cdddddddddd322821bc6dadddd47ddddddddddd39b4b6bc6ddccd1172bddddddddd39a096bb7ddc8b8ccc2ddddccddd3945d7bb5dc3cd287a2ddddddddd3866d7bc0b92cd1c348ddddddddd29c271cd504dcdb317edddddddddddeededddeeeddddeeedddddeddddddeeeddeeeedddeeeeddddd",310,371,70,30,28,12,0.83)
                    if(condition) return if(conditions) at(10,345,385) else null
                    val automatic=anchored("66666666655555665555555555556666666665555578596546856555564564445556755666aa946c592252996eb5eed5d8746fe23df66665a58dcad256745369f96554454c644fe666a8ae9cbbea565b624f6a857bb4cd89aae66654adacbdeb453c874f7db5e5e7a859c75666dcaabdbcea43478c6fac95c6e5a84abba66665aabcaccb49326f565f95c5e5ba8de8e666a9a5a68c8937b96b755cc6c5e6d95de9d77666ab465b55464c7636d664b5c6683bcc57777777777677777777776666666677767777777777777777777777776666666666777777",272,38,146,30,36,12,0.6) &&
                        anchored("eeeeeeeeeeeeeeeeeeeeefeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeedeeeeeeeeeeeeeeeeedda8cd52d2d7c77bde45daedddd4dddbedddd9cc2d8551729aac1a39c9dddd8182a1dd8dc9551c54c367889c1478c9ddcda3d8c1dd2cd9cd3d33c471234a2483c9ddcc58c7d2cd4dd9661da5a972935933b4b9dd7c0b66c1cc7dd9991dc54d86456a76618a686cc3b6a52dacdadd4d6c84cb768ac8c8bd67dddc6dddadddddddddddddeedddddddeddddeeeeddddedcd",174,373,94,25,36,10,0.83) &&
                        anchored("eeeefeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeefefeefeeefeefeeedeeeeeeeeeeddddddddd8a32d3a44a722d9839cddddddeeddddddddd9922c5894992441ddbbddddddddddddddddd9a99d6674a99aca939ddddddcccddddddddd5855b13427654cca4cdddddccccddddddddd1588c17954174cba39dddddccccddddddddd25bad415332d1a454cbddddddddddddddddd47bbc6bd6576b89c43cdddddddddddddddddddeeddddddedddddeeddddddccd",295,373,99,25,36,10,0.72)
                    if(automatic) return if(autoParty) at(11,221,386) else null
                }
                if(resume && panel<.36 &&
                    anchored("ccbbbbbbbaaaaaaaabbbbbaaa99888888888ccbbbbbbaaaaaaaaabbbbbaa898888778778cccbabbbaaaa978babbbbba8e8da88989af8cccccabbaaaa9dceabbbbcad8cbe886575d8cbba8abbaaaaa8889bbbacbeabdb9898d798cd98bbbbaaaa89789bbbecbe9cdb87e7ed88bfafabb8798aeed8bbc9dc8bbec797c79f88cfbd9bfeefea98d99bbd9ca97dd68afb5c8877778765589aaafaab9ecb898bb88777c6886566666669aaa9daabcecc9778877ee8a788",510,1,144,27,36,10,0.72) &&
                    anchored("69deeeeeeeeeeeeeeeeed8789efffffffffffffffffffd78deeeeeeeeeeeeeeeeeeeeeb8eeeeedeeeedeeeddddeeeed9ddddaa7dddabd8555d8bcddcdd9b3b4cdc56d63228243ddcdc6c2c36cc66a6422a711ccbdc2c6b483c76454358576ccbdc1c8b4cbb9655635a233ccbca9cb94cc5c3c64549723cdbcccccc9ddbdcd8ba8bd77dc9cdddcddddddddddedeedddc7bdddcdddddeedddddeedcca96bcddddddeeeeddddddcca78",586,390,66,40,24,14,0.78)) return at(13,620,410)
            }
            if(!choice) return null
            // Require two matching long pale-blue top borders with black interiors
            // and blue lower edges. Text itself is intentionally not fixed.
            fun rowRatio(y:Int,test:(Int)->Boolean):Double {
                if(y !in 0 until h) return 0.0
                return (0..20).count { i -> test(pixel(((.24+i*.026)*w).roundToInt(),y)) }/21.0
            }
            fun pale(c:Int):Boolean {
                val r=c shr 16 and 255;val g=c shr 8 and 255;val b=c and 255
                return g>=140 && b>=140 && g>=r*.96 && b>=r*.99
            }
            fun lower(c:Int):Boolean {
                val r=c shr 16 and 255;val g=c shr 8 and 255;val b=c and 255
                return g>=55 && b>=85 && b>=g*1.12 && b>=r*1.22
            }
            val rows=mutableListOf<Int>()
            val depth=(h*.12).roundToInt()
            for(y in (h*.12).roundToInt()..(h*.70).roundToInt()) {
                if(rows.lastOrNull()?.let { y-it<h*.10 }==true) continue
                if(rowRatio(y,::pale)<.72) continue
                if(rowRatio(y+(h*.023).roundToInt()){gray(it)<55}<.80 ||
                    rowRatio(y+(h*.103).roundToInt()){gray(it)<55}<.80) continue
                if((-6..6).none { rowRatio(y+depth+it,::lower)>.65 }) continue
                // Verify near both ends of the black interior.
                if(gray(pixel((w*.215).roundToInt(),y+depth/2))>65 ||
                    gray(pixel((w*.785).roundToInt(),y+depth/2))>65) continue
                rows.add(y)
            }
            for(i in 0 until rows.size-1) {
                val gap=(rows[i+1]-rows[i]).toDouble()/h
                if(gap in 0.14..0.205) {
                    val stamp=IntArray(2*36*7) { n ->
                        val box=n/(36*7)
                        val col=n%36
                        val row=(n/36)%7
                        gray(pixel(((.25+col*.50/35)*w).roundToInt(),
                            rows[i+box]+(depth*(.27+row*.46/6)).roundToInt()))
                    }
                    return Hit(12,w*.5f,rows[i]+depth*.52f,.95f,stamp)
                }
            }
            return null
        }
        fun detailOpen():Boolean {
            val right=regionStats(158,30,305,65)
            val left=regionStats(60,24,138,105)
            if(right.first<.34 || left.first>.15 || left.second>145) return false
            val a=closeAnchor.values
            for(y in 0..7) for(x in 0..10)
                if(corr(a,x*w/320,y*h/180,38*w/320,16*h/180,10,6)>=.85) return true
            return false
        }
        fun unlockX():Hit? {
            var best:Hit?=null
            for(s in doubleArrayOf(.50,.62,.75,.87,1.0,1.15,1.30)) {
                val bw=(tutorialX.w*768.0/1092*s).roundToInt(); val bh=(tutorialX.h*768.0/1092*s).roundToInt()
                for(y in 0..min(h-bh,(h*.36).roundToInt()-bh) step 3)
                    for(x in (w*.63).roundToInt()..w-bw step 3) {
                        val score=corr(tutorialX.values,x,y,bw,bh,13,7).toFloat()
                        if(score>=.84f && score>(best?.score?:-1f)) best=Hit(4,x+bw/2f,y+bh/2f,score)
                    }
            }
            return best
        }
        fun tutorial():Hit? = pair(helpX,helpTitle,1280,.76,2)
            ?: pair(tutorialX,tutorialTitle,1092,.78,3)
        private fun pair(a:Anchor,b:Anchor,ref:Int,minScore:Double,kind:Int):Hit? {
            var best:Hit?=null
            for(v in doubleArrayOf(.9,1.0,1.1)) {
                val s=w.toDouble()/ref*v
                val aw=(a.w*s).roundToInt();val ah=(a.h*s).roundToInt()
                val bw=(b.w*s).roundToInt();val bh=(b.h*s).roundToInt()
                val ex=(a.x*s).roundToInt();val ey=(a.y*s).roundToInt()
                val dx=(w*.065).roundToInt();val dy=(h*.09).roundToInt()
                for(y in max(0,ey-dy)..min(h-ah,ey+dy) step 3)
                    for(x in max(0,ex-dx)..min(w-aw,ex+dx) step 3) {
                        val sa=corr(a.values,x,y,aw,ah,13,7)
                        if(sa<minScore) continue
                        val bx=x+((b.x-a.x)*s).roundToInt();val by=y+((b.y-a.y)*s).roundToInt()
                        var sb=-1.0
                        for(oy in -4..4 step 2) for(ox in -4..4 step 2)
                            sb=max(sb,corr(b.values,bx+ox,by+oy,bw,bh,13,7))
                        val score=min(sa,sb).toFloat()
                        if(score>=minScore && score>(best?.score?:-1f))
                            best=Hit(kind,x+aw/2f,y+ah/2f,score)
                    }
            }
            return best
        }
        fun next(mask:Int):Hit? {
            val source=BooleanArray(p.size){gold(p[it])}
            val tolerant=BooleanArray(p.size)
            // Exactly the legacy two-pixel tolerance, computed only when NEXT is enabled.
            for(y in 2 until h-2) for(x in 2 until w-2) if(source[y*w+x])
                for(dy in -2..2) for(dx in -2..2) tolerant[(y+dy)*w+x+dx]=true
            var best:Hit?=null
            for(g in glyphs) {
                if(g.group and mask==0) continue
                val bits=g.bits
                val positives=g.positives
                if(positives !in 28..312) continue
                for(v in floatArrayOf(.91f,1f,1.09f)) {
                    val s=w.toFloat()/g.ref*v
                    val bw=(g.w*s).roundToInt();val bh=(g.h*s).roundToInt()
                    val xs=IntArray(26){min(bw-1,((it+.5f)*bw/26).roundToInt())}
                    val ys=IntArray(16){min(bh-1,((it+.5f)*bh/16).roundToInt())}
                    val step=if(g.ref>1144) 3 else 5
                    for(y in (h*.035f).roundToInt()..((h*.8f).roundToInt()-bh) step step)
                        for(x in 4..w-bw-4 step step) {
                            var q=0;var qHit=0
                            for(j in 1 until 16 step 3) for(i in 1 until 26 step 3)
                                if(bits[j*26+i]) {q++;if(tolerant[(y+ys[j])*w+x+xs[i]]) qHit++}
                            if(q>0 && qHit<max(1,(q*.66f).roundToInt())) continue
                            var hit=0;var clean=0
                            for(j in 0 until 16) for(i in 0 until 26) {
                                val k=(y+ys[j])*w+x+xs[i]
                                if(bits[j*26+i]) {if(tolerant[k]) hit++}
                                else if(!source[k]) clean++
                            }
                            val recall=hit.toFloat()/positives
                            val spec=clean.toFloat()/(416-positives)
                            val score=.8f*recall+.2f*spec
                            if(recall<.81f || spec<(if(g.group==4) .42f else .80f) ||
                                score<.83f || score<=(best?.score?:-1f)) continue
                            val r=ring(x,y,768f/1144*v) ?: continue
                            val tx=r.first-45f*(768f/1144)*v
                            val ty=r.second+25f*(768f/1144)*v
                            if(tx in 24f..744f && ty>=30 && ty<h-38)
                                best=Hit(1,tx,ty,score)
                        }
                }
            }
            return best
        }
        private fun ring(x:Int,y:Int,s:Float):Pair<Int,Int>? {
            var best:Pair<Int,Int>?=null;var points=-1
            for(cy in y+(77*s).roundToInt()..y+(158*s).roundToInt() step 3)
                for(cx in x+(65*s).roundToInt()..x+(112*s).roundToInt() step 3)
                    for(v in floatArrayOf(.95f,1f,1.07f,1.15f)) {
                        val radius=19*s*v
                        val score=ringScore(cx,cy,radius)
                        if(score>points) {points=score;best=cx to cy}
                        if(score==24) return cx to cy
                    }
            return if(points>=18) best else null
        }
        private fun ringScore(x:Int,y:Int,r:Float):Int {
            if(x-r-2<0||y-r-2<0||x+r+2>=w||y+r+2>=h) return -1
            var white=0;var orange=0
            for(k in 0 until 16) {
                val a=k*PI/8
                val c=pixel((x+cos(a)*r).roundToInt(),(y+sin(a)*r).roundToInt())
                val red=c shr 16 and 255;val green=c shr 8 and 255;val b=c and 255
                if(red>=105&&abs(red-green)<=35&&abs(green-b)<=35 ||
                    red>=190&&green>=155&&b>=110&&abs(red-green)<=105) white++
            }
            if(white<10) return -1
            for(k in 0 until 8) {
                val a=k*PI/4
                val c=pixel((x+cos(a)*r*10/19).roundToInt(),(y+sin(a)*r*10/19).roundToInt())
                val red=c shr 16 and 255;val green=c shr 8 and 255;val b=c and 255
                if(red>=98&&100*red>=155*green&&green in 32..188&&b<=max(70,green)) orange++
            }
            return if(orange>=5) white+orange else -1
        }
    }
    private companion object {
        val glyphs=listOf(
            Glyph(94,55,1144,1,"AAAAAAAABkpp0ZJaFHSCBBcoQwXKEMAyBhBEgIQRJTMAAAAAOAHAA8PAAH/gAAfgAABgAA=="),
            Glyph(139,85,1144,1,"AAAAAAAAARayqGGECAxgggEcIIBmDCAJgQgCYGIMHt3AQABAB4HAAHvgAAfgAADgAAAQAA=="),
            Glyph(144,91,1600,2,"////4gAAOyUlV2ksEcpRhDOdYQxkSEMpAxCiSkQgAABvOMc/588//38/v/e/z/6f4//PgA=="),
            Glyph(145,90,1600,2,"AAAAAAAAAYS1UGEEEQxBhEEcJXBkGV0pAVcASmTAAAA/OMOf888//z+T/7OY/5Zf3/fP/A=="),
            Glyph(144,90,1600,2,"AAAAAAAAAylg0MoKNCqBDCuwYwhICt6SAjKq9MxgAEAOOI4ng95+AH9//2c/7z6/8//f/w=="),
            Glyph(148,100,1600,2,"e//+Po//gAAAAEEIFEhDhQMXXQBlUAApAAAKQAAAAAAAMAAAAAAAAAAAAAAAAAAAAAAAAA=="),
            Glyph(147,86,1280,2,"/9YAP//ADwAAA/qIsP6hCD9tW//aDm/6grD1utg/QYQP5xyD/nzA/+5+PwT+H+AfA/wDgA=="),
            Glyph(140,84,1600,4,"/ASAbP7b/YS0ayEE2MxWvvGVv7xkHa8pQXuwembwAAA/OOOf88+f/z+f//ff//5P///M/w=="),
            Glyph(136,87,1600,4,"////4gAAGyS0askE2KpVrmuVr7pkHayZAXuqSmbgAAA+cMOf48+D/3+af+eCD/5do//P9g=="),
            Glyph(143,95,1600,4,"////4AAAHSS1RyEGEcxRtfGUbXwkDV8pKROAAAD5j4Y/nz5H/f4Q/97+P/t/7/+/8////A==")
        )
        val closeAnchor=Anchor(38,16,0,0,"Kvb6+vr6+vr6+smb5OXEyeTR5OW9INTYdWnPW9jV0EzU2lVhkYDR1lra1tzb3dvm3+Q2vs/W2M/L2Nvc")
        val helpX=Anchor(70,71,1209,0,"NTk8OjsvypdCRUZISSsuMGa/7vDw5KhbS0zVw9jUwyvZxhLUzFZJy7vT2dWYOy7Q09XLacrLvMCX2Nrdfc1mSUu9vb29jMzf6bgrR0lJz87NzsfDnq6qP0dHSA==")
        val helpTitle=Anchor(467,59,97,43,"2dve3drY3uDn4uPj5dPM0czMzNXO1tnT1a5k5d7RSuHX1NjljuDh6ODi4ePk6evw7z8x6RgkQ+jks+vp8JPyqd3W4OHg3dvg4Ojp6OrrYGFhYGFgYWJnZmZmcg==")
        val tutorialX=Anchor(62,63,1028,35,"MzdMX3+y8/bcUJpCScXDtMvUD9/jbyvONkzTtc/X1dV3OtDR1Nev2dqrwdIN1twlVcxJS8jJy9Ovy+bp4X4+Skm+vby8vrJ+s7QuR0hJxsbGxse5u7u9KkJGRg==")
        val tutorialTitle=Anchor(233,58,73,63,"0tPV2NjY19XU2Nvc3cfHyszczcvb3N7Z1N7U0Nrf6uJxj2ic6uV+1ONeXOPn5NU/5eTpnNfV3N4h3ed/w0ndl4PQ1NLV1NPV29vW2d/ePD09PT09PT08PD08QA==")
    }
}
