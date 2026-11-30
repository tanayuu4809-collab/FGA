package io.github.fate_grand_automata.runner

import android.content.Context
import android.graphics.Bitmap
import android.os.SystemClock
import com.googlecode.tesseract.android.TessBaseAPI
import java.io.File
import kotlin.math.*

/** Separate, lazy Japanese OCR from the user's v12R chapter detector.
 * Verify both a known heading and close text; unlock notices can use a verified X anchor. */
internal class ChapterPopupReader(private val context: Context): AutoCloseable {
    data class Result(val kind:Int,val x:Float?,val y:Float?)
    private var tess:TessBaseAPI?=null
    private var failed=false
    private var lastScan=-2500L
    private var latest:Result?=null
    private var latestSignature:IntArray?=null
    private val box=Regex("""bbox\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)""")
    private val line=Regex("""class=['"]ocr_line['"]""")
    private fun compact(s:String)=s.replace(Regex("""[\s\u3000\-・･:：。!！―]"""),"")
    private fun kind(s:String):Int {
        val t=compact(s)
        return when {
            "特異点" in t && ("開放" in t || "解放" in t) -> 4
            ("章クリア" in t && "報酬" in t) || "メインクエストクリア報酬" in t -> 5
            "ログインボーナス" in t || "連続ログイン" in t -> 6
            else -> 0
        }
    }
    private fun api():TessBaseAPI {
        tess?.let{return it}
        val base=File(context.filesDir,"suzune_ocr")
        val dir=File(base,"tessdata")
        check(dir.isDirectory || dir.mkdirs())
        for(n in listOf("jpn.traineddata","eng.traineddata")) {
            val out=File(dir,n)
            if(!out.isFile || out.length()<100000) {
                val tmp=File(dir,"$n.tmp")
                val asset=if(n.startsWith("jpn")) "suzune_ocr/$n" else "tessdata/$n"
                context.assets.open(asset).use { input -> tmp.outputStream().use { input.copyTo(it) } }
                check(tmp.renameTo(out))
            }
        }
        val engine=TessBaseAPI()
        try { check(engine.init(base.absolutePath,"jpn+eng")) }
        catch(e:Throwable){engine.recycle();throw e}
        tess=engine
        return engine
    }
    fun find(shot:Bitmap):Result? {
        if(failed || shot.width<500 || shot.width<=shot.height)return null
        val now=SystemClock.elapsedRealtime()
        if(now-lastScan<2500L){
            val old=latestSignature ?: return null
            val next=fingerprint(shot)
            val delta=old.indices.map{abs(old[it]-next[it])}
            return if(delta.average()<12 && delta.count{it>38}<=old.size/9)latest else null
        }
        lastScan=now;latest=null;latestSignature=null
        var img=shot
        try {
            val engine=api()
            if(shot.width>1400) img=Bitmap.createScaledBitmap(shot,1400,(shot.height*1400f/shot.width).roundToInt(),true)
            engine.setImage(img)
            val text=engine.utF8Text.orEmpty()
            val type=kind(text)
            if(type==0)return null
            val hocr=engine.getHOCRText(0).orEmpty()
            val button=findClose(hocr,img.width,img.height)
            val result=when {
                button!=null -> Result(type,button.first*shot.width/img.width,button.second*shot.height/img.height)
                type==4 -> Result(type,null,null)
                else -> null
            }
            if(result!=null){latest=result;latestSignature=fingerprint(shot)}
            return result
        } catch(e:Throwable) {
            android.util.Log.w("SuzuneStory","Japanese chapter OCR unavailable",e)
            failed=true
            close()
            return null
        } finally {
            runCatching { tess?.clear() }
            if(img!==shot)img.recycle()
        }
    }
    private fun findClose(hocr:String,w:Int,h:Int):Pair<Float,Float>? {
        for(part in line.split(hocr).drop(1)) {
            val match=box.find(part)?:continue
            val (x1,y1,x2,y2)=match.destructured
            val a=x1.toInt();val b=y1.toInt();val c=x2.toInt();val d=y2.toInt()
            if(a<0||b<0||c>w||d>h||c<=a||d<=b)continue
            val text=compact(part.substringAfter('>').replace(Regex("<[^>]*>")," ").replace(Regex("&[^; ]+;"),""))
            if(!("閉じる" in text||"閉る" in text)||text.length>17||c-a>w*.38f)continue
            if(b<h*.50f||d>h*.97f)continue
            val x=(a+c)/2f;val y=(b+d)/2f
            if(x>=w*.16f&&x<=w*.86f)return x to y
        }
        return null
    }
    private fun fingerprint(b:Bitmap)=IntArray(84){i->
        val x=min(b.width-1,((i%12+.5f)*b.width/12).roundToInt())
        val y=min(b.height-1,((i/12+.5f)*b.height/7).roundToInt())
        val c=b.getPixel(x,y)
        ((c shr 16 and 255)*77+(c shr 8 and 255)*150+(c and 255)*29) shr 8
    }
    override fun close(){runCatching{tess?.recycle()};tess=null;latest=null;latestSignature=null}
}
