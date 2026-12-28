package com.arafat.ayesha.remote

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.widget.ImageView
import java.io.File

/** বড় ছবি পুরোটা মেমোরিতে না তুলে ছোট করে decode — crash/OOM রোধ। */
object SafeImage {
    private fun sample(w:Int,h:Int,max:Int):Int{var s=1;while(w/(s*2)>=max||h/(s*2)>=max)s*=2;return s}
    fun decodeFile(f:File,max:Int=720):Bitmap? = try{
        val b=BitmapFactory.Options().apply{inJustDecodeBounds=true}
        BitmapFactory.decodeFile(f.absolutePath,b)
        val o=BitmapFactory.Options().apply{inSampleSize=sample(b.outWidth,b.outHeight,max);inPreferredConfig=Bitmap.Config.RGB_565}
        BitmapFactory.decodeFile(f.absolutePath,o)
    }catch(e:Throwable){null}
    fun setResource(img:ImageView,res:Int,max:Int=720){
        try{
            val b=BitmapFactory.Options().apply{inJustDecodeBounds=true}
            BitmapFactory.decodeResource(img.resources,res,b)
            val o=BitmapFactory.Options().apply{inSampleSize=sample(b.outWidth,b.outHeight,max);inPreferredConfig=Bitmap.Config.RGB_565}
            val bmp=BitmapFactory.decodeResource(img.resources,res,o)
            if(bmp!=null) img.setImageBitmap(bmp) else img.setImageResource(res)
        }catch(e:Throwable){ try{img.setImageResource(res)}catch(_:Throwable){} }
    }
    fun setFile(img:ImageView,f:File,max:Int=720):Boolean{
        val bmp=decodeFile(f,max) ?: return false
        img.setImageBitmap(bmp); return true
    }
}
