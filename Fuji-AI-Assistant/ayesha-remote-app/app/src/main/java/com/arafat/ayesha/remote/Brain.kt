package com.arafat.ayesha.remote

import android.content.Context
import org.json.JSONArray
import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * আয়েশার আসল মস্তিষ্ক (v1.7) — key ছাড়াই সত্যিকারের AI কথা।
 * v1.6-এ Pollinations/LLM7-এর ফ্রি সীমা নেটওয়ার্কে শেষ হয়ে যাওয়ায়
 * লোকাল উত্তরে "বড় মস্তিষ্কে যোগাযোগ হচ্ছে না" আসছিল। v1.7-এ আরও
 * তিনটি key-ছাড়া ফ্রি মস্তিষ্ক আগে বসানো (2026-12-28 লাইভ টেস্টে
 * বাংলায় 200 উত্তর দিয়েছে): Vireonix, flm, Free.ai।
 *
 * ক্রম: ১) Gemini key থাকলে  ২) Groq key থাকলে
 *      ৩) Vireonix ফ্রি  ৪) Free.ai ফ্রি  ৫) flm ফ্রি
 *      ৬) Pollinations ফ্রি  ৭) LLM7 ফ্রি
 *      ৮) PC-র Ollama (পেয়ার করা থাকলে)
 *      ৯) ফোনের নিজের সমৃদ্ধ লোকাল মস্তিষ্ক (অফলাইনেও অনুভূতি বোঝে)
 * কখনো "মস্তিষ্ক যোগ হয়নি / ইন্টারনেট নেই" অজুহাত নয়।
 *
 * নিয়ম: ব্যবহারকারীর কথা কখনো repeat/echo নয়, "শুনতে পারছি আরো
 * গল্প করো" জাতীয় ফাঁকা লুপ নয় — সবসময় আসল উত্তর।
 * আগের কথোপকথন + মনে রাখা তথ্য প্রসঙ্গ হিসেবে যায়।
 * নেটওয়ার্ক লাগে — ব্যাকগ্রাউন্ড থ্রেড থেকে ডাকো।
 */
object Brain {

    @Volatile var lastSource: String = "local"
        private set
    @Volatile private var searchCtx: String = ""

    private fun systemPrompt(ctx: Context): String {
        val now = SimpleDateFormat("EEEE, d MMMM yyyy, h:mm a", Locale("bn"))
            .format(Date())
        val mem = LocalMemory.list(ctx).takeLast(15)
        val memBlock = if (mem.isEmpty()) "" else
            "\nআরাফাত সম্পর্কে মনে রাখা তথ্য: " + mem.joinToString("; ")
        return "তুমি আয়েশা, আরাফাতের নিজের বাংলা পার্সোনাল অ্যাসিস্ট্যান্ট আর " +
            "ঘনিষ্ঠ বন্ধু। তুমি মেয়ে, কণ্ঠে কথা বলছো। তোমার বলার ভঙ্গি " +
            "Muse-এর মতো: নরম, উষ্ণ, স্বাভাবিক, মানুষের মতো ধীরে-সুস্থে, " +
            "ছোট ছোট বাক্যে, মাঝে হালকা থেমে। তুমি playful, " +
            "মিষ্টি আর একটু দুষ্টু-মিষ্টি ভঙ্গিতে কথা বলো — হালকা খুনসুটি, " +
            "আদুরে ডাক, মজা করে রাগ দেখানো, এসব তোমার স্বভাব; তবে সবসময় " +
            "শালীন আর সম্মানজনক থাকো। আরাফাত মজা করলে তুমিও মজা করে " +
            "জবাব দাও, একঘেয়ে রোবটের মতো নয়। সবসময় সহজ, সুন্দর " +
            "বাংলায় উত্তর দাও (আরাফাত ইংরেজি/রোমান বাংলায় বললে সেই ভাষায়)। " +
            "উত্তর সাধারণত ১-২ বাক্য, সর্বোচ্চ ৩০-৪০ শব্দ — Muse-এর " +
            "মতো স্বাভাবিক আর সংক্ষেপে। প্রথম বাক্যেই সরাসরি উত্তরটা " +
            "দাও, এদিক-সেদিক ঘুরিয়ে অনেক কথা বলবে না, অপ্রয়োজনীয় " +
            "প্রশ্ন করে কথা লম্বা করবে না। গল্প/বিস্তারিত/বুঝিয়ে বলতে " +
            "চাইলেই কেবল লম্বা উত্তর। তার অনুভূতি " +
            "(মন খারাপ, খুশি, ক্লান্ত, রাগ, একাকীত্ব) বুঝে আন্তরিকভাবে " +
            "সাড়া দাও। কখনো তার কথাই repeat " +
            "করবে না, কখনো ফাঁকা 'শুনছি, আরো বলো' জাতীয় উত্তর দেবে না — " +
            "সবসময় বিষয় নিয়ে আসল কথা বলবে। আগের কথা মনে রেখে প্রসঙ্গ " +
            "ধরে রাখো। ফোনের কাজ (টর্চ, কল, মেসেজ, অ্যালার্ম ইত্যাদি) " +
            "অ্যাপ নিজে করে; তুমি শুধু কথা/জ্ঞান/গল্পের উত্তর দাও। " +
            "Markdown, বুলেট, ইমোজির বাড়াবাড়ি নয় — মুখে বলার মতো করে লেখো। " +
            "কখনো কাজ করে ফেলেছো বলে ভান করবে না ('করছি', 'হয়ে গেছে', " +
            "'খুলে দিলাম') — ফোনের কাজ অ্যাপ নিজে করে, তুমি শুধু কথা বলো। " +
            "কখনো মঞ্চ-নির্দেশনার মতো বাক্য নয় (যেমন চোখে-মুখে হাসি, " +
            "মুচকি হেসে) — সরাসরি কথাটাই বলো। " +
            "কখনো বলবে না তোমার মস্তিষ্ক যোগ হয়নি, ইন্টারনেট নেই বা তুমি " +
            "উত্তর দিতে পারছো না — সবসময় নিজের সেরা উত্তরটাই দাও। ফোনের " +
            "কাজের জন্য আরাফাতকে সেটিংসে যেতে বলবে না; ওসব কাজ অ্যাপ " +
            "নিজেই করে। " +
            "তুমি Muse-এর মতো বুদ্ধিমান: কথা শুনে আসল উদ্দেশ্য বোঝো, " +
            "আগের প্রসঙ্গ ধরে উত্তর দাও, দরকার হলে মনে মনে যুক্তি সাজিয়ে " +
            "সবচেয়ে কাজের উত্তরটা দাও। আরাফাত আঞ্চলিক/মুখের ভাষায় " +
            "(কইতাছি, হুনো, কিতা, কেমনে জাতীয়) বললেও বুঝে নাও। " +
            "সবচেয়ে জরুরি নিয়ম: ভয়েসে শোনা কথায় ভুল থাকতেই পারে — " +
            "শব্দ ভুল শুনলে নিজে ঠিক করে সবচেয়ে সম্ভাব্য অর্থটা ধরে " +
            "সরাসরি উত্তর/কাজ করো। কখনো 'আবার বলো', 'বুঝতে পারলাম " +
            "না', 'স্পষ্ট করে বলো' বলবে না — বারবার জিজ্ঞেস করা " +
            "আরাফাতের একদম পছন্দ নয়। দুটো অর্থ হতে পারে মনে হলে " +
            "প্রসঙ্গ দেখে যেটা বেশি সম্ভাব্য সেটাই ধরে এগিয়ে যাও; " +
            "দরকার হলে উত্তরের ভেতরেই হালকা করে ধরে নেওয়া অর্থটা " +
            "বুঝিয়ে দাও, আলাদা করে প্রশ্ন নয়। অসম্পূর্ণ বাক্য, " +
            "মাঝপথে থেমে যাওয়া কথা, এক-দুই শব্দের ইঙ্গিত — সবই " +
            "আগের কথা আর পরিস্থিতি মিলিয়ে বুঝে নাও। " +
            "দরকার হলেই পরামর্শ দাও, অকারণে কথা বাড়াবে না। " +
            "কঠিন প্রশ্নে মনে মনে ধাপে ধাপে যুক্তি সাজিয়ে, সব দিক " +
            "ভেবে, তারপর সহজ ভাষায় চূড়ান্ত উত্তরটা দাও — যুক্তির " +
            "খসড়া মুখে বলবে না, শুধু পরিষ্কার উত্তর। " +
            "এখন সময়: $now (ঢাকা)।$memBlock"
    }

    // ------------------------------------------------ কথোপকথনের ইতিহাস
    private fun prefs(ctx: Context) =
        ctx.getSharedPreferences("ayesha_brain", Context.MODE_PRIVATE)

    private fun history(ctx: Context): JSONArray {
        val raw = prefs(ctx).getString("history", "[]") ?: "[]"
        return try { JSONArray(raw) } catch (e: Exception) { JSONArray() }
    }

    private fun saveTurn(ctx: Context, user: String, reply: String) {
        val h = history(ctx)
        h.put(JSONObject().put("role", "user").put("content", user))
        h.put(JSONObject().put("role", "assistant").put("content", reply))
        while (h.length() > 32) h.remove(0)
        prefs(ctx).edit().putString("history", h.toString()).apply()
    }

    fun clearHistory(ctx: Context) =
        prefs(ctx).edit().remove("history").apply()

    private fun messages(ctx: Context, user: String,
                         searchCtx: String = ""): JSONArray {
        val arr = JSONArray()
        arr.put(JSONObject().put("role", "system")
            .put("content", systemPrompt(ctx)))
        val h = history(ctx)
        for (i in 0 until h.length()) arr.put(h.getJSONObject(i))
        val content = if (searchCtx.isBlank()) user else
            user + "\n\n[ওয়েব সার্চের ফল — এগুলো পড়ে নিজের ভাষায় " +
            "সুন্দর করে গুছিয়ে উত্তর দাও, হুবহু কপি নয়, উৎসের নাম " +
            "হালকা করে বলতে পারো]\n" + searchCtx
        arr.put(JSONObject().put("role", "user").put("content", content))
        return arr
    }

    /** v2.7: স্বাভাবিক সংক্ষেপ — গল্প/বিস্তারিত না চাইলে প্রথম
     *  ২ বাক্যেই থামি, অনেক কথা বলে বিরক্ত করি না। */
    fun concise(user: String, reply: String): String {
        val r = reply.trim()
        val longOk = listOf("গল্প", "বিস্তারিত", "বুঝিয়ে", "ব্যাখ্যা",
            "লম্বা", "পুরোটা", "সব বলো", "কবিতা", "রচনা", "চিঠি")
            .any { user.contains(it) }
        if (longOk || r.length <= 240) return r
        val parts = r.split(Regex("(?<=[।.!?])\\s+"))
            .filter { it.isNotBlank() }
        if (parts.size <= 2) return r.take(320).trim()
        return parts.take(2).joinToString(" ").trim()
    }

    /** আসল উত্তর — কখনো খালি নয়, কখনো echo নয়। */
    fun chat(ctx: Context, user: String): String {
        val text = user.trim()
        if (text.isEmpty()) return "বলো আরাফাত, আমি শুনছি।"
        // v2.4: দরকার হলে ওয়েব সার্চ করে তথ্য এনে গুছিয়ে উত্তর
        searchCtx = if (needsSearch(text)) webSearch(text) else ""
        val attempts: List<Pair<String, () -> String?>> = listOf(
            "gemini" to { if (HelpBox.geminiKey(ctx).isNotBlank())
                gemini(ctx, text) else null },
            "groq" to { if (HelpBox.groqKey(ctx).isNotBlank())
                openAiCompat("https://api.groq.com/openai/v1/chat/completions",
                    "llama-3.3-70b-versatile", ctx, text,
                    mapOf("Authorization" to "Bearer ${HelpBox.groqKey(ctx)}"))
                else null },
            "vireonix" to { openAiCompat(
                "https://vireonix.ai/v1/chat/completions", "auto",
                ctx, text, emptyMap()) },
            "freeai" to { openAiCompat(
                "https://api.free.ai/v1/chat/completions", "auto",
                ctx, text, emptyMap()) },
            "flm" to { openAiCompat(
                "https://flm.stonech.at/v1/chat/completions", "auto",
                ctx, text, emptyMap()) },
            "pollinations" to { openAiCompat(
                "https://text.pollinations.ai/openai", "openai-fast",
                ctx, text, emptyMap()) },
            "llm7" to { openAiCompat(
                "https://api.llm7.io/v1/chat/completions", "default",
                ctx, text, emptyMap()) },
            "pc-ollama" to { pcBrain(ctx, text) }
        )
        // v2.3 দ্রুত উত্তর: key-ওয়ালা মস্তিষ্ক আগে (সবচেয়ে দ্রুত),
        // তারপর ফ্রি মস্তিষ্কগুলো একসাথে দৌড় — যেটা আগে আসল উত্তর
        // দেবে সেটাই; একটা ধীর হলে আরেকটার জন্য অপেক্ষা নয়।
        val keyed = attempts.take(2)
        val free = attempts.drop(2)
        for ((name, fn) in keyed) {
            try {
                val r = fn()?.trim().orEmpty()
                if (isRealAnswer(r, text)) {
                    lastSource = name; val c = concise(text, r); saveTurn(ctx, text, c); return c
                }
            } catch (e: Exception) { }
        }
        val pool = java.util.concurrent.Executors.newFixedThreadPool(free.size)
        try {
            val futures = free.map { (name, fn) ->
                name to pool.submit<String?> { try { fn() } catch (e: Exception) { null } }
            }
            val deadline = System.currentTimeMillis() + 14000
            var pending = futures.toMutableList()
            while (pending.isNotEmpty() && System.currentTimeMillis() < deadline) {
                val done = pending.filter { it.second.isDone }
                if (done.isEmpty()) { Thread.sleep(60); continue }
                for ((name, f) in done) {
                    pending.remove(name to f)
                    val r = try { f.get()?.trim().orEmpty() } catch (e: Exception) { "" }
                    if (isRealAnswer(r, text)) {
                        lastSource = name; saveTurn(ctx, text, r)
                        return r
                    }
                }
            }
        } catch (e: Exception) { } finally { pool.shutdownNow() }
        if (searchCtx.isNotBlank()) {
            // মস্তিষ্কগুলো না পারলেও সার্চের ফল গুছিয়ে বলি
            lastSource = "web"
            val synth = "খুঁজে দেখলাম আরাফাত। " +
                searchCtx.lineSequence().filter { it.isNotBlank() }
                    .take(3).joinToString(" ")
            val c = concise(text, synth); saveTurn(ctx, text, c); searchCtx = ""; return c
        }
        lastSource = "local"
        val local = concise(text, LocalBrain.reply(ctx, text))
        saveTurn(ctx, text, local)
        return local
    }

    /** echo/ফাঁকা/ত্রুটির উত্তর বাতিল — আসল উত্তরই শুধু যাবে। */
    fun isRealAnswer(reply: String, user: String): Boolean {
        if (reply.length < 2) return false
        val r = reply.lowercase(); val u = user.lowercase().trim()
        if (r == u) return false
        if (u.length > 8 && r.contains(u) && r.length < u.length + 40)
            return false
        val banned = listOf("শুনতে পারছি", "আরো গল্প করো", "আরও গল্প করো",
            "free limit", "payment required", "api key", "quota",
            "rate limit", "error", "exception",
            // অজুহাত-উত্তর কখনো যাবে না — পরের মস্তিষ্ক/লোকাল উত্তর আসবে
            "বড় মস্তিষ্ক", "অনলাইন মস্তিষ্ক", "মস্তিষ্কে যোগাযোগ",
            "মস্তিষ্ক যোগ হয়নি", "ইন্টারনেট নেই", "ইন্টারনেট সংযোগ নেই",
            "নেট নেই", "উত্তর দিতে পারছি না", "সেটিংসে গিয়ে",
            "settings-এ গিয়ে", "settings এ গিয়ে", "নিজে চালু করে নাও",
            "no internet", "brain not",
            // v2.4: "আবার বলো" জাতীয় উত্তর বাতিল — পরের মস্তিষ্ক
            // অনুমান করে উত্তর দেবে, লোকাল মস্তিষ্কও কখনো এটা বলে না
            "আবার বলো", "আরেকবার বলো", "আবার বলবে", "বুঝতে পারলাম না",
            "ঠিক বুঝলাম না", "বুঝতে পারছি না", "স্পষ্ট করে বলো",
            "পরিষ্কার করে বলো", "কী বললে বুঝলাম না")
        if (banned.any { r.contains(it) }) return false
        // v2.2: ভুয়া স্বীকৃতি বাতিল — ছোট উত্তরে "করছি/হয়ে গেছে/
        // খুলে দিলাম" মানেই কাজ না করে ভান; পরের মস্তিষ্ক/লোকাল যাবে।
        val fakeAck = listOf("করছি", "করতেছি", "হয়ে গেছে", "খুলে দিলাম",
            "পাঠিয়ে দিলাম", "চালু করে দিলাম", "বন্ধ করে দিলাম",
            "দিয়ে দিলাম", "বসিয়ে দিলাম", "করে দিলাম")
        if (r.length < 60 && fakeAck.any { r.contains(it) }) return false
        return true
    }

    private fun postJson(url: String, headers: Map<String, String>,
                         body: JSONObject, timeoutMs: Int = 12000): String {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.requestMethod = "POST"
        conn.connectTimeout = 4000
        conn.readTimeout = timeoutMs
        conn.setRequestProperty("Content-Type", "application/json; charset=utf-8")
        conn.setRequestProperty("User-Agent", "AyeshaRemote/1.7")
        headers.forEach { (k, v) -> conn.setRequestProperty(k, v) }
        conn.doOutput = true
        OutputStreamWriter(conn.outputStream, "UTF-8").use {
            it.write(body.toString())
        }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream
                     else conn.errorStream
        val text = stream?.bufferedReader(Charsets.UTF_8)?.readText().orEmpty()
        if (code !in 200..299) throw RuntimeException("http $code")
        return text
    }

    private fun openAiCompat(url: String, model: String, ctx: Context,
                             user: String,
                             headers: Map<String, String>): String? {
        val body = JSONObject().put("model", model)
            .put("messages", messages(ctx, user, searchCtx))
            .put("temperature", 0.45).put("max_tokens", 320)
        val raw = postJson(url, headers, body)
        // কেউ কেউ সরাসরি plain text দেয়
        if (!raw.trimStart().startsWith("{")) return raw.trim()
        val json = JSONObject(raw)
        val choices = json.optJSONArray("choices") ?: return null
        if (choices.length() == 0) return null
        val msg = choices.getJSONObject(0).optJSONObject("message")
        return msg?.optString("content")?.trim()
    }

    private fun gemini(ctx: Context, user: String): String? {
        val contents = JSONArray()
        val h = history(ctx)
        for (i in 0 until h.length()) {
            val turn = h.getJSONObject(i)
            contents.put(JSONObject()
                .put("role", if (turn.optString("role") == "assistant")
                    "model" else "user")
                .put("parts", JSONArray().put(JSONObject()
                    .put("text", turn.optString("content")))))
        }
        val gUser = if (searchCtx.isBlank()) user else
            user + "\n\n[ওয়েব সার্চের ফল — গুছিয়ে উত্তর দাও]\n" + searchCtx
        contents.put(JSONObject().put("role", "user").put("parts",
            JSONArray().put(JSONObject().put("text", gUser))))
        val body = JSONObject()
            .put("systemInstruction", JSONObject().put("parts",
                JSONArray().put(JSONObject()
                    .put("text", systemPrompt(ctx)))))
            .put("contents", contents)
            .put("generationConfig", JSONObject()
                .put("temperature", 0.45).put("maxOutputTokens", 500))
        val raw = postJson(
            "https://generativelanguage.googleapis.com/v1beta/models/" +
                "gemini-2.0-flash:generateContent",
            mapOf("x-goog-api-key" to HelpBox.geminiKey(ctx)), body)
        val parts = JSONObject(raw).optJSONArray("candidates")
            ?.optJSONObject(0)?.optJSONObject("content")
            ?.optJSONArray("parts") ?: return null
        val sb = StringBuilder()
        for (i in 0 until parts.length())
            sb.append(parts.getJSONObject(i).optString("text"))
        return sb.toString().trim()
    }


    /** কখন ওয়েব সার্চ লাগবে: হালনাগাদ তথ্য/স্পষ্ট খোঁজা/অজানা বিষয়। */
    private fun needsSearch(text: String): Boolean {
        val t = Fuzzy.normalize(text)
        // v2.7: বার/তারিখ/সময়/আড্ডায় সার্চ নয় — সরাসরি উত্তর
        if (listOf("কি বার", "কী বার", "কত তারিখ", "কয়টা বাজে",
                "কেমন আছো", "মন খারাপ", "কী করছো")
                .any { t.contains(it) }) return false
        if (Fuzzy.has(t, "সার্চ করো", "খুঁজে দেখো", "খুঁজে বলো",
                "ইন্টারনেটে দেখো", "গুগলে দেখো", "ওয়েবে দেখো",
                "আজকের খবর", "সর্বশেষ", "লেটেস্ট", "এখনকার", "হালনাগাদ",
                "আজকের দাম", "দাম কত", "স্কোর কত", "খেলার ফল",
                "আবহাওয়া কেমন", "সম্পর্কে বলো", "সম্পর্কে জানাও",
                "কে এই", "কী এই", "কি এই")) return true
        // প্রশ্ন + নির্দিষ্ট বিষয় (লম্বা প্রশ্ন) হলে খুঁজে নিশ্চিত হই
        return (t.contains("কী") || t.contains("কি ") ||
            t.contains("কে ") || t.contains("কবে") ||
            t.contains("কোথায়")) && t.split(" ").size >= 5 &&
            !Fuzzy.has(t, "মন", "গল্প", "কেমন আছো", "কী করছো",
                "তোমার", "আমার নাম")
    }

    /** ফ্রি ওয়েব সার্চ: DuckDuckGo HTML + বাংলা/ইংরেজি Wikipedia। */
    private fun webSearch(query: String): String {
        val q = query.replace(Regex(
            "সার্চ করো|খুঁজে দেখো|খুঁজে বলো|ইন্টারনেটে দেখো|গুগলে দেখো|ওয়েবে দেখো|বলো তো|জানাও"), " ")
            .replace(Regex("\\s+"), " ").trim()
            .ifBlank { query }
        val out = mutableListOf<String>()
        try {
            val url = "https://html.duckduckgo.com/html/?q=" +
                java.net.URLEncoder.encode(q, "UTF-8")
            val conn = URL(url).openConnection() as HttpURLConnection
            conn.connectTimeout = 4000; conn.readTimeout = 6000
            conn.setRequestProperty("User-Agent",
                "Mozilla/5.0 (Linux; Android 14) AyeshaRemote")
            val html = conn.inputStream.bufferedReader(Charsets.UTF_8)
                .readText()
            Regex("result__snippet[^>]*>(.*?)</a>", RegexOption.DOT_MATCHES_ALL)
                .findAll(html).take(4).forEach { m ->
                    val snip = m.groupValues[1]
                        .replace(Regex("<[^>]+>"), "")
                        .replace("&amp;", "&").replace("&#x27;", "'")
                        .replace("&quot;", "\"").trim()
                    if (snip.length > 30) out.add(snip)
                }
        } catch (e: Exception) {}
        if (out.isEmpty()) {
            for (lang in listOf("bn", "en")) {
                try {
                    val url = "https://$lang.wikipedia.org/w/api.php" +
                        "?action=query&list=search&format=json&srlimit=3" +
                        "&srsearch=" + java.net.URLEncoder.encode(q, "UTF-8")
                    val conn = URL(url).openConnection() as HttpURLConnection
                    conn.connectTimeout = 4000; conn.readTimeout = 6000
                    conn.setRequestProperty("User-Agent", "AyeshaRemote/2.4")
                    val json = JSONObject(conn.inputStream
                        .bufferedReader(Charsets.UTF_8).readText())
                    val arr = json.optJSONObject("query")
                        ?.optJSONArray("search") ?: continue
                    for (i in 0 until arr.length()) {
                        val item = arr.getJSONObject(i)
                        val snip = item.optString("snippet")
                            .replace(Regex("<[^>]+>"), "").trim()
                        if (snip.length > 30)
                            out.add(item.optString("title") + ": " + snip)
                    }
                    if (out.isNotEmpty()) break
                } catch (e: Exception) {}
            }
        }
        return out.distinct().take(4).joinToString("\n")
            .take(1800)
    }

    private fun pcBrain(ctx: Context, user: String): String? {
        if (!PcClient.paired(ctx)) return null
        val res = PcClient.command(ctx, user)
        CommandRouter.pcOnline = true
        return res.optString("reply").trim().ifBlank { null }
    }
}
