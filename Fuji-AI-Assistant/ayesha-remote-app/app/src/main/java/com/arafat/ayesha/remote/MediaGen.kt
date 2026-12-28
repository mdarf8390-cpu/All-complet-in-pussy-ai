package com.arafat.ayesha.remote

import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.FileOutputStream
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import android.util.Base64

/** ছবি বানানো: ফ্রি Gemini image, না হলে Pollinations ফ্রি। ভিডিও: PC-তে। */
object MediaGen {

    fun makeImage(ctx: Context, prompt: String): String {
        val bytes = try {
            if (HelpBox.geminiKey(ctx).isNotBlank()) geminiImage(ctx, prompt)
            else null
        } catch (e: Exception) { null } ?: try {
            pollinations(prompt)
        } catch (e: Exception) { null }
        if (bytes == null || bytes.isEmpty())
            return "ছবিটা এইবার হলো না, আরেকবার বললেই আবার বানিয়ে দিচ্ছি। " +
                "অথবা হেল্প বক্সে ফ্রি Gemini key বসালে আরও সুন্দর ছবি হবে।"
        val uri = saveToGallery(ctx, bytes)
        if (uri != null) {
            val view = Intent(Intent.ACTION_VIEW).apply {
                setDataAndType(uri, "image/png")
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or
                    Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            try { ctx.startActivity(view) } catch (e: Exception) {}
        }
        return "ছবি বানিয়ে গ্যালারিতে রেখে দিলাম, স্ক্রিনেও দেখিয়ে দিলাম। কেমন হয়েছে?"
    }

    private fun geminiImage(ctx: Context, prompt: String): ByteArray? {
        val body = JSONObject().put("contents", JSONArray().put(
            JSONObject().put("parts", JSONArray().put(
                JSONObject().put("text", prompt)))))
        val conn = URL("https://generativelanguage.googleapis.com/v1beta/" +
            "models/gemini-2.0-flash-preview-image-generation:generateContent")
            .openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 20000; conn.readTimeout = 120000
        conn.setRequestProperty("Content-Type", "application/json")
        conn.setRequestProperty("x-goog-api-key", HelpBox.geminiKey(ctx))
        conn.doOutput = true
        OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(body.toString()) }
        if (conn.responseCode !in 200..299) return null
        val json = JSONObject(conn.inputStream.bufferedReader().readText())
        val parts = json.getJSONArray("candidates").getJSONObject(0)
            .getJSONObject("content").getJSONArray("parts")
        for (i in 0 until parts.length()) {
            val inline = parts.getJSONObject(i).optJSONObject("inlineData")
                ?: parts.getJSONObject(i).optJSONObject("inline_data")
            val data = inline?.optString("data")
            if (!data.isNullOrBlank()) return Base64.decode(data, Base64.DEFAULT)
        }
        return null
    }

    private fun pollinations(prompt: String): ByteArray? {
        val url = "https://image.pollinations.ai/prompt/" +
            URLEncoder.encode(prompt, "UTF-8") + "?width=1024&height=1024&nologo=true"
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = 20000; conn.readTimeout = 120000
        conn.setRequestProperty("User-Agent", "AyeshaRemote/1.0")
        if (conn.responseCode !in 200..299) return null
        return conn.inputStream.readBytes()
    }

    private fun saveToGallery(ctx: Context, bytes: ByteArray): Uri? {
        val name = "ayesha-" + System.currentTimeMillis() + ".png"
        return try {
            if (Build.VERSION.SDK_INT >= 29) {
                val values = ContentValues().apply {
                    put(MediaStore.Images.Media.DISPLAY_NAME, name)
                    put(MediaStore.Images.Media.MIME_TYPE, "image/png")
                    put(MediaStore.Images.Media.RELATIVE_PATH,
                        Environment.DIRECTORY_PICTURES + "/Ayesha")
                }
                val uri = ctx.contentResolver.insert(
                    MediaStore.Images.Media.EXTERNAL_CONTENT_URI, values)
                uri?.let {
                    ctx.contentResolver.openOutputStream(it)?.use { out ->
                        out.write(bytes) }
                }
                uri
            } else {
                val dir = File(Environment.getExternalStoragePublicDirectory(
                    Environment.DIRECTORY_PICTURES), "Ayesha").apply { mkdirs() }
                val file = File(dir, name)
                FileOutputStream(file).use { it.write(bytes) }
                Uri.fromFile(file)
            }
        } catch (e: Exception) { null }
    }

    fun makeVideo(ctx: Context, prompt: String): String {
        // সত্যি কথা: ফোনে সিনেমার মতো ভিডিও বানানো যায় না ফ্রিতে।
        // ছবি বানিয়ে PC-কে স্লাইডশো/অ্যানিমেশন ভিডিও বানাতে বলি।
        val imgMsg = makeImage(ctx, prompt)
        return try {
            val res = PcClient.command(ctx,
                "এই বিষয়ে ছবি দিয়ে ছোট স্লাইডশো ভিডিও বানাও: $prompt")
            imgMsg + " " + res.optString("reply",
                "কম্পিউটারে ভিডিও বানাতে বলে দিলাম।")
        } catch (e: Exception) {
            imgMsg + " ভিডিও বানাতে কম্পিউটার চালু থাকলে ভালো হয় — " +
                "কম্পিউটার অন করে আবার বলো, ছবি দিয়ে ভিডিও বানিয়ে দেবো।"
        }
    }
}
