package com.arafat.ayesha.remote

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.net.Uri
import java.io.File
import java.io.FileOutputStream
import java.util.ArrayDeque
import kotlin.math.sin

/**
 * ছবি থেকে লাইভ ক্যারেক্টার: ব্যাকগ্রাউন্ড মুছে (edge flood-fill)
 * চোখ পিটপিট, কাপড়/চুলের দোল, হাত নাড়ার ফ্রেম বানায়।
 * সাদা/একরঙা ব্যাকগ্রাউন্ডে পুরো শরীরের ছবিতে সবচেয়ে সুন্দর হয়।
 */
object AvatarMaker {

    fun charactersDir(ctx: Context) =
        File(ctx.filesDir, "characters").apply { mkdirs() }

    fun listCharacters(ctx: Context): List<String> =
        charactersDir(ctx).listFiles()?.filter { it.isDirectory }
            ?.map { it.name } ?: emptyList()

    fun currentCharacter(ctx: Context): String =
        ctx.getSharedPreferences("ayesha_remote", Context.MODE_PRIVATE)
            .getString("current_character", "") ?: ""

    fun setCurrent(ctx: Context, name: String) =
        ctx.getSharedPreferences("ayesha_remote", Context.MODE_PRIVATE)
            .edit().putString("current_character", name).apply()

    fun frameFile(ctx: Context, name: String, frame: String): File =
        File(File(charactersDir(ctx), name), "$frame.png")

    /** ছবি থেকে ক্যারেক্টার বানায়। ব্যাকগ্রাউন্ড থ্রেডে ডাকো। */
    fun makeFromUri(ctx: Context, uri: Uri, name: String): String {
        val input = ctx.contentResolver.openInputStream(uri)
            ?: return "ছবিটা খুলতে পারলাম না। অন্য ছবি দিয়ে দেখো।"
        val original = BitmapFactory.decodeStream(input)
            ?: return "ছবিটা বুঝতে পারলাম না। PNG/JPG ছবি দাও।"
        return makeFromBitmap(ctx, original, name)
    }

    fun makeFromBitmap(ctx: Context, original: Bitmap, name: String): String {
        // আকার ছোট করি যাতে দ্রুত চলে
        val scale = 520f / maxOf(original.width, original.height)
        val bmp = if (scale < 1f) Bitmap.createScaledBitmap(original,
            (original.width * scale).toInt().coerceAtLeast(1),
            (original.height * scale).toInt().coerceAtLeast(1), true)
        else original.copy(Bitmap.Config.ARGB_8888, true)

        val cut = removeBackground(bmp)
        val dir = File(charactersDir(ctx), name).apply { mkdirs() }

        save(cut, File(dir, "idle.png"))
        save(blinkFrame(cut), File(dir, "blink.png"))
        save(swayFrame(cut, 0.6f), File(dir, "sway1.png"))
        save(swayFrame(cut, -0.6f), File(dir, "sway2.png"))
        save(waveFrame(cut), File(dir, "wave.png"))
        save(swayFrame(cut, 1.4f), File(dir, "dance1.png"))
        save(swayFrame(cut, -1.4f), File(dir, "dance2.png"))
        setCurrent(ctx, name)
        return "হয়ে গেছে! ‘$name’ এখন লাইভ ক্যারেক্টার — চোখ পিটপিট করবে, " +
            "কাপড় দুলবে, হাত নাড়বে। অ্যাপের উপরে তাকে দেখতে পাবে।"
    }

    private fun save(bmp: Bitmap, file: File) {
        FileOutputStream(file).use { bmp.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** কিনারা থেকে flood-fill করে ব্যাকগ্রাউন্ড স্বচ্ছ করে (ভেতরের সাদা থাকে)। */
    private fun removeBackground(src: Bitmap): Bitmap {
        val bmp = src.copy(Bitmap.Config.ARGB_8888, true)
        val w = bmp.width; val h = bmp.height
        val pixels = IntArray(w * h)
        bmp.getPixels(pixels, 0, w, 0, 0, w, h)
        // কোণার রঙগুলোই ব্যাকগ্রাউন্ড ধরে নিই
        val corners = listOf(pixels[0], pixels[w - 1],
            pixels[(h - 1) * w], pixels[h * w - 1])
        fun isBg(c: Int): Boolean = corners.any { corner ->
            val dr = Color.red(c) - Color.red(corner)
            val dg = Color.green(c) - Color.green(corner)
            val db = Color.blue(c) - Color.blue(corner)
            dr * dr + dg * dg + db * db < 42 * 42
        }
        val visited = BooleanArray(w * h)
        val queue = ArrayDeque<Int>()
        fun seed(i: Int) { if (!visited[i] && isBg(pixels[i])) {
            visited[i] = true; queue.add(i) } }
        for (x in 0 until w) { seed(x); seed((h - 1) * w + x) }
        for (y in 0 until h) { seed(y * w); seed(y * w + w - 1) }
        while (queue.isNotEmpty()) {
            val i = queue.removeFirst()
            pixels[i] = Color.TRANSPARENT
            val x = i % w; val y = i / w
            if (x > 0) seed(i - 1)
            if (x < w - 1) seed(i + 1)
            if (y > 0) seed(i - w)
            if (y < h - 1) seed(i + w)
        }
        bmp.setPixels(pixels, 0, w, 0, 0, w, h)
        return trim(bmp)
    }

    private fun trim(bmp: Bitmap): Bitmap {
        val w = bmp.width; val h = bmp.height
        var minX = w; var minY = h; var maxX = 0; var maxY = 0
        val pixels = IntArray(w * h)
        bmp.getPixels(pixels, 0, w, 0, 0, w, h)
        for (y in 0 until h) for (x in 0 until w) {
            if (Color.alpha(pixels[y * w + x]) > 10) {
                if (x < minX) minX = x; if (x > maxX) maxX = x
                if (y < minY) minY = y; if (y > maxY) maxY = y
            }
        }
        if (maxX <= minX || maxY <= minY) return bmp
        return Bitmap.createBitmap(bmp, minX, minY,
            maxX - minX + 1, maxY - minY + 1)
    }

    /** চোখের জায়গায় হালকা বন্ধ-চোখের রেখা (আনুমানিক অবস্থান)। */
    private fun blinkFrame(src: Bitmap): Bitmap {
        val bmp = src.copy(Bitmap.Config.ARGB_8888, true)
        val canvas = Canvas(bmp)
        val paint = Paint().apply {
            color = Color.rgb(60, 40, 40)
            strokeWidth = bmp.width * 0.012f
            style = Paint.Style.STROKE
            strokeCap = Paint.Cap.ROUND
            isAntiAlias = true
        }
        val eyeY = bmp.height * 0.30f
        val eyeW = bmp.width * 0.09f
        for (cx in listOf(bmp.width * 0.38f, bmp.width * 0.62f)) {
            canvas.drawArc(cx - eyeW, eyeY - eyeW * 0.5f,
                cx + eyeW, eyeY + eyeW * 0.7f, 15f, 150f, false, paint)
        }
        return bmp
    }

    /** নিচের দিক (কাপড়/চুল) হালকা বাতাসে দোলানো warp। */
    private fun swayFrame(src: Bitmap, amount: Float): Bitmap {
        val w = src.width; val h = src.height
        val out = Bitmap.createBitmap(w, h, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(out)
        val strip = 6
        var y = 0
        while (y < h) {
            val t = y.toFloat() / h
            val dx = (sin(t * Math.PI) * amount * w * 0.02 * t).toFloat()
            val slice = Bitmap.createBitmap(src, 0, y, w,
                minOf(strip, h - y))
            canvas.drawBitmap(slice, dx, y.toFloat(), null)
            y += strip
        }
        return out
    }

    private fun waveFrame(src: Bitmap): Bitmap {
        val bmp = swayFrame(src, 0.8f)
        val canvas = Canvas(bmp)
        val paint = Paint().apply {
            textSize = bmp.width * 0.16f
            isAntiAlias = true
        }
        canvas.drawText("👋", bmp.width * 0.78f, bmp.height * 0.22f, paint)
        return bmp
    }
}
