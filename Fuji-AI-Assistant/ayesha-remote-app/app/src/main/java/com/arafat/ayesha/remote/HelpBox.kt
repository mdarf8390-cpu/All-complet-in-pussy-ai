package com.arafat.ayesha.remote

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.BufferedReader
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

/**
 * হেল্প বক্স — অ্যাপের ভেতরের AI সহকারী।
 * সত্যি কথা: Muse নিজে অ্যাপের ভেতরে বসানো যায় না। এই বক্স ফ্রি AI-এর
 * সাথে জোড়া লাগে: প্রথমে Gemini (ফ্রি, দ্রুত, ভালো বাংলা), না হলে Groq
 * (ফ্রি), না হলে কম্পিউটারের Ollama (কোনো key লাগে না)।
 * যা বলবে তা দিয়ে আয়েশার সেটিং/ক্যারেক্টার/কমান্ড বদলাতে পারে —
 * বড় বদলের আগে নিশ্চিত করে, ব্যাকআপ রাখে, undo করা যায়।
 */
object HelpBox {

    private const val SYSTEM =
        "তুমি ‘হেল্প বক্স’, আরাফাতের বাংলা AI সহকারী আয়েশার সাহায্যকারী। " +
        "সবসময় সহজ বাংলায়, ছোট করে, সুন্দর করে উত্তর দাও। আরাফাত আয়েশায় " +
        "কিছু যোগ/এডিট/ঠিক করতে বললে কী বদলাবে তা পরিষ্কার করে বলো। " +
        "ছবি দিয়ে লাইভ অবতার বানাতে বললে বলো: ‘আমার ছবি যোগ করো’ বাটনে " +
        "ছবিটা দিলেই ব্যাকগ্রাউন্ড মুছে চোখ পিটপিট/দোলসহ লাইভ ক্যারেক্টার হয়ে যাবে।"

    fun geminiKey(ctx: Context) = SecureStore.get(ctx, "gemini_key")
    fun groqKey(ctx: Context) = SecureStore.get(ctx, "groq_key")
    fun setGeminiKey(ctx: Context, k: String) = SecureStore.put(ctx, "gemini_key", k.trim())
    fun setGroqKey(ctx: Context, k: String) = SecureStore.put(ctx, "groq_key", k.trim())

    /** উত্তর দেয় — v1.5: key ছাড়াই ফ্রি AI (Brain), কখনো "key লাগবে" নয়। */
    fun chat(ctx: Context, message: String,
             onChunk: (String) -> Unit = {}): String {
        applyLocalChange(ctx, message)?.let { onChunk(it); return it }
        val reply = Brain.chat(ctx, message)
        onChunk(reply)
        return reply
    }

    private fun post(url: String, headers: Map<String, String>,
                     body: JSONObject): BufferedReader {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 15000
        conn.readTimeout = 90000
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
        conn.doOutput = true
        OutputStreamWriter(conn.outputStream, "UTF-8").use { it.write(body.toString()) }
        val code = conn.responseCode
        if (code !in 200..299) throw RuntimeException("http $code")
        return conn.inputStream.bufferedReader(Charsets.UTF_8)
    }

    private fun gemini(ctx: Context, message: String,
                       onChunk: (String) -> Unit): String {
        val body = JSONObject()
            .put("systemInstruction", JSONObject().put("parts",
                JSONArray().put(JSONObject().put("text", SYSTEM))))
            .put("contents", JSONArray().put(JSONObject()
                .put("role", "user")
                .put("parts", JSONArray().put(
                    JSONObject().put("text", message)))))
        val reader = post(
            "https://generativelanguage.googleapis.com/v1beta/models/" +
                "gemini-2.0-flash:streamGenerateContent?alt=sse",
            mapOf("x-goog-api-key" to geminiKey(ctx)), body)
        val sb = StringBuilder()
        reader.forEachLine { line ->
            if (line.startsWith("data:")) {
                try {
                    val json = JSONObject(line.removePrefix("data:").trim())
                    val parts = json.getJSONArray("candidates")
                        .getJSONObject(0).getJSONObject("content")
                        .getJSONArray("parts")
                    for (i in 0 until parts.length()) {
                        val t = parts.getJSONObject(i).optString("text")
                        if (t.isNotEmpty()) { sb.append(t); onChunk(sb.toString()) }
                    }
                } catch (e: Exception) { /* আংশিক লাইন এড়িয়ে যাই */ }
            }
        }
        if (sb.isEmpty()) throw RuntimeException("empty")
        return sb.toString()
    }

    private fun groq(ctx: Context, message: String,
                     onChunk: (String) -> Unit): String {
        val body = JSONObject()
            .put("model", "llama-3.3-70b-versatile")
            .put("stream", true)
            .put("messages", JSONArray()
                .put(JSONObject().put("role", "system").put("content", SYSTEM))
                .put(JSONObject().put("role", "user").put("content", message)))
        val reader = post("https://api.groq.com/openai/v1/chat/completions",
            mapOf("Authorization" to "Bearer ${groqKey(ctx)}"), body)
        val sb = StringBuilder()
        reader.forEachLine { line ->
            if (line.startsWith("data:") && !line.contains("[DONE]")) {
                try {
                    val json = JSONObject(line.removePrefix("data:").trim())
                    val t = json.getJSONArray("choices").getJSONObject(0)
                        .getJSONObject("delta").optString("content")
                    if (t.isNotEmpty()) { sb.append(t); onChunk(sb.toString()) }
                } catch (e: Exception) {}
            }
        }
        if (sb.isEmpty()) throw RuntimeException("empty")
        return sb.toString()
    }

    // ------------------------------------------------ স্থানীয় বদল + ব্যাকআপ/undo
    private fun prefs(ctx: Context) =
        ctx.getSharedPreferences("ayesha_remote", Context.MODE_PRIVATE)

    private fun backup(ctx: Context) {
        val p = prefs(ctx)
        val snap = JSONObject()
        for ((k, v) in p.all) snap.put(k, v.toString())
        p.edit().putString("helpbox_backup", snap.toString()).apply()
    }

    fun undo(ctx: Context): String {
        val p = prefs(ctx)
        val raw = p.getString("helpbox_backup", "") ?: ""
        if (raw.isEmpty()) return "ফিরিয়ে আনার মতো আগের অবস্থা নেই।"
        val snap = JSONObject(raw)
        val editor = p.edit()
        for (k in snap.keys()) {
            if (k == "helpbox_backup") continue
            val v = snap.optString(k)
            when (v) {
                "true" -> editor.putBoolean(k, true)
                "false" -> editor.putBoolean(k, false)
                else -> v.toIntOrNull()?.let { editor.putInt(k, it) }
                    ?: editor.putString(k, v)
            }
        }
        editor.apply()
        return "আগের অবস্থায় ফিরিয়ে দিলাম।"
    }

    /**
     * হেল্প বক্সে বলা বদল সরাসরি করে দেয়:
     * নাম বদল, ডাকের উত্তর বদল, সবসময় শোনা চালু/বন্ধ, স্মৃতি যোগ,
     * নতুন কমান্ড শেখানো ("যখন বলবো X তখন Y করো")।
     */
    fun applyLocalChange(ctx: Context, message: String): String? {
        val t = message.trim()
        when {
            t.contains("undo") || t.contains("আগের মতো") || t.contains("ফিরিয়ে দাও") ->
                return undo(ctx)
            t.contains("সবসময় শোনা চালু") || t.contains("সব সময় শুনো") -> {
                backup(ctx); Prefs.setAlwaysListen(ctx, true)
                VoiceService.start(ctx)
                return "হয়ে গেছে — এখন থেকে সবসময় শুনবো। আগের অবস্থা ব্যাকআপ রাখা আছে, ‘আগের মতো করো’ বললেই ফিরবে।"
            }
            t.contains("সবসময় শোনা বন্ধ") || t.contains("শোনা বন্ধ করো") -> {
                backup(ctx); Prefs.setAlwaysListen(ctx, false)
                VoiceService.stop(ctx)
                return "শোনা বন্ধ করে দিলাম। ব্যাকআপ আছে, চাইলে ফিরিয়ে দিতে পারি।"
            }
            t.contains("মনে রাখো") -> {
                val fact = t.substringAfter("মনে রাখো").trim(' ', ':', '।')
                if (fact.isNotBlank()) return LocalMemory.remember(ctx, fact)
            }
            t.contains("যখন বলবো") && t.contains("তখন") -> {
                val phrase = t.substringAfter("যখন বলবো").substringBefore("তখন")
                    .trim(' ', '"', '“', '”', ',')
                val action = t.substringAfter("তখন").trim(' ', '।')
                if (phrase.isNotBlank() && action.isNotBlank()) {
                    backup(ctx)
                    val p = prefs(ctx)
                    val raw = p.getString("custom_commands", "{}") ?: "{}"
                    val map = try { JSONObject(raw) } catch (e: Exception) { JSONObject() }
                    map.put(phrase, action)
                    p.edit().putString("custom_commands", map.toString()).apply()
                    return "শিখে নিলাম! এখন থেকে ‘$phrase’ বললেই আমি ‘$action’ করবো। ব্যাকআপ রাখা আছে।"
                }
            }
            t.contains("ছবি") && (t.contains("অবতার") || t.contains("ক্যারেক্টার") ||
                t.contains("লাইভ")) ->
                return "ছবিটা দাও — নিচের ‘আমার ছবি যোগ করো’ বাটনে ছবি বেছে দিলে " +
                    "আমি ব্যাকগ্রাউন্ড মুছে চোখ পিটপিট, কাপড়ের দোল আর হাত নাড়াসহ " +
                    "লাইভ ক্যারেক্টার বানিয়ে দেবো। গ্যালারি থেকে শেয়ার করেও পাঠাতে পারো।"
        }
        return null
    }

    /** শেখানো কাস্টম কমান্ড মিললে তার কাজটা ফেরত দেয়। */
    fun customCommand(ctx: Context, text: String): String? {
        val raw = prefs(ctx).getString("custom_commands", "{}") ?: "{}"
        val map = try { JSONObject(raw) } catch (e: Exception) { return null }
        for (k in map.keys()) if (text.contains(k)) return map.optString(k)
        return null
    }
}
