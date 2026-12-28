package com.arafat.ayesha.remote

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject

/**
 * ফোনের নিজের স্মৃতি — কম্পিউটার ছাড়াই মনে রাখে।
 * PC অনলাইন হলে এই স্মৃতি PC-র স্মৃতিতেও পাঠিয়ে দেওয়া হয় (একই স্মৃতি)।
 */
object LocalMemory {
    private fun prefs(ctx: Context) =
        ctx.getSharedPreferences("ayesha_memory", Context.MODE_PRIVATE)

    private fun all(ctx: Context): JSONArray {
        val raw = prefs(ctx).getString("items", "[]") ?: "[]"
        return try { JSONArray(raw) } catch (e: Exception) { JSONArray() }
    }

    fun remember(ctx: Context, text: String): String {
        val arr = all(ctx)
        arr.put(JSONObject().put("text", text)
            .put("time", System.currentTimeMillis())
            .put("synced", false))
        prefs(ctx).edit().putString("items", arr.toString()).apply()
        return "মনে রেখে দিলাম: $text"
    }

    fun recall(ctx: Context, query: String): String? {
        val arr = all(ctx)
        val words = query.split(" ", "?", "？").filter { it.length > 2 }
        var best: String? = null
        var bestScore = 0
        for (i in 0 until arr.length()) {
            val t = arr.getJSONObject(i).optString("text")
            val score = words.count { t.contains(it) }
            if (score > bestScore) { bestScore = score; best = t }
        }
        return if (bestScore > 0) best else null
    }

    fun list(ctx: Context): List<String> {
        val arr = all(ctx)
        return (0 until arr.length()).map { arr.getJSONObject(it).optString("text") }
    }

    fun forget(ctx: Context, query: String): String {
        val arr = all(ctx)
        val keep = JSONArray()
        var removed = 0
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (item.optString("text").contains(query)) removed++
            else keep.put(item)
        }
        prefs(ctx).edit().putString("items", keep.toString()).apply()
        return if (removed > 0) "ভুলে গেলাম।" else "এমন কিছু মনে ছিল না।"
    }

    /** PC অনলাইন হলে না-পাঠানো স্মৃতিগুলো PC-তে পাঠায়। */
    fun syncToPc(ctx: Context): Int {
        if (!PcClient.paired(ctx)) return 0
        val arr = all(ctx)
        var sent = 0
        for (i in 0 until arr.length()) {
            val item = arr.getJSONObject(i)
            if (!item.optBoolean("synced")) {
                try {
                    PcClient.remember(ctx, item.optString("text"))
                    item.put("synced", true); sent++
                } catch (e: Exception) { break }
            }
        }
        if (sent > 0) prefs(ctx).edit().putString("items", arr.toString()).apply()
        return sent
    }
}
