package com.arafat.ayesha.remote

import android.content.Context
import android.speech.tts.TextToSpeech

/**
 * v2.4 কণ্ঠ মডেল: ডিফল্ট সুন্দর মেয়েলি (Muse-এর মতো নরম-মিষ্টি),
 * আরও কয়েকটা মডেল রাখা — মুখে "ভয়েস বদলাও" বললেই পরেরটা,
 * "কিউট ভয়েস দাও / নরম ভয়েস দাও" বললে সরাসরি সেটা।
 * আগের বাগ: Google TTS-এর বাংলা কণ্ঠের নামে সবসময় "female"
 * লেখা থাকে না (bn-in-x-bnf#female_1 জাতীয় কোড থাকে), তাই
 * ছেলেলি কণ্ঠ বেছে যাচ্ছিল। এখন কোডের f/m চিহ্নও দেখি,
 * ছেলেলি কণ্ঠকে জোরালোভাবে বাদ দিই, আর pitch বাড়িয়ে
 * মেয়েলি মিষ্টি ভাবটা নিশ্চিত করি।
 */
object Voices {
    data class Model(val key: String, val nameBn: String,
                     val pitch: Float, val rate: Float,
                     val female: Boolean = true)

    val models = listOf(
        Model("misty", "মিষ্টি আয়েশা (Muse-এর মতো)", 1.35f, 0.97f),
        Model("cute", "কিউট আয়েশা", 1.52f, 1.04f),
        Model("norom", "নরম শান্ত", 1.26f, 0.90f),
        Model("pranbonto", "প্রাণবন্ত", 1.42f, 1.08f),
        Model("govir", "গভীর মেয়েলি", 1.16f, 0.94f),
        Model("chotto", "ছোট্ট আয়েশা", 1.68f, 1.12f),
        // v2.6: আরও সুন্দর মেয়েলি কণ্ঠ
        Model("ruposhi", "রূপসী আয়েশা", 1.44f, 0.99f),
        Model("surela", "সুরেলা", 1.30f, 0.93f),
        Model("adure", "আদুরে আয়েশা", 1.56f, 1.02f),
        Model("hasikhushi", "হাসিখুশি", 1.48f, 1.10f),
        Model("snigdho", "স্নিগ্ধ", 1.22f, 0.88f),
        Model("madhuri", "মাধুরী", 1.38f, 0.95f),
        Model("cheleli", "ছেলেলি", 0.85f, 0.98f, female = false),
        Model("cheleli2", "গভীর ছেলেলি", 0.72f, 0.92f, female = false)
    )

    private fun prefs(ctx: Context) =
        ctx.getSharedPreferences("ayesha_voice", Context.MODE_PRIVATE)

    fun current(ctx: Context): Model {
        val key = prefs(ctx).getString("voice_model", "misty")
        return models.firstOrNull { it.key == key } ?: models[0]
    }

    fun set(ctx: Context, model: Model) =
        prefs(ctx).edit().putString("voice_model", model.key).apply()

    fun next(ctx: Context): Model {
        val idx = models.indexOf(current(ctx))
        val m = models[(idx + 1) % models.size]
        set(ctx, m); return m
    }

    private fun byKey(key: String) = models.first { it.key == key }

    /** নাম/কীওয়ার্ডে মডেল খোঁজা ("কিউট", "নরম", "ছেলেলি"...)। */
    fun find(text: String): Model? {
        val t = text.lowercase()
        return when {
            Fuzzy.has(t, "রূপসী") -> byKey("ruposhi")
            Fuzzy.has(t, "সুরেলা") -> byKey("surela")
            Fuzzy.has(t, "আদুরে") -> byKey("adure")
            Fuzzy.has(t, "হাসিখুশি") -> byKey("hasikhushi")
            Fuzzy.has(t, "স্নিগ্ধ") -> byKey("snigdho")
            Fuzzy.has(t, "মাধুরী") -> byKey("madhuri")
            Fuzzy.has(t, "কিউট", "cute") -> byKey("cute")
            Fuzzy.has(t, "নরম", "শান্ত") -> byKey("norom")
            Fuzzy.has(t, "প্রাণবন্ত", "চঞ্চল") -> byKey("pranbonto")
            Fuzzy.has(t, "গভীর ছেলেলি") -> byKey("cheleli2")
            Fuzzy.has(t, "গভীর") -> byKey("govir")
            Fuzzy.has(t, "ছোট্ট", "বাচ্চা") -> byKey("chotto")
            Fuzzy.has(t, "ছেলেলি", "ছেলের কণ্ঠ", "পুরুষ") -> byKey("cheleli")
            Fuzzy.has(t, "মিষ্টি", "মেয়েলি", "মেয়ের কণ্ঠ", "সুন্দর কণ্ঠ") ->
                byKey("misty")
            else -> null
        }
    }

    /** TTS-এ বর্তমান মডেল বসানো: মেয়েলি কণ্ঠ বাছাই + pitch/rate। */
    fun apply(ctx: Context, tts: TextToSpeech?) {
        if (tts == null) return
        val model = current(ctx)
        try {
            val bnVoices = tts.voices?.filter {
                it.locale.language == "bn" }.orEmpty()
            val scored = bnVoices.sortedByDescending { v ->
                val n = v.name.lowercase()
                var score = v.quality * 10 - v.latency
                val femaleMark = n.contains("female") ||
                    Regex("-x-[a-z]{2}f|bnf|#f").containsMatchIn(n)
                val maleMark = n.contains("male") && !n.contains("female") ||
                    Regex("-x-[a-z]{2}m|bnm|#m").containsMatchIn(n)
                if (model.female) {
                    if (femaleMark) score += 1000
                    if (maleMark) score -= 1000
                } else {
                    if (maleMark) score += 1000
                    if (femaleMark) score -= 1000
                }
                if (!v.isNetworkConnectionRequired) score += 100
                if (v.locale.country.equals("BD", true)) score += 50
                score
            }
            // v2.5: প্রতিটা মডেলে আলাদা আসল কণ্ঠ (থাকলে), নইলে pitch-এ আলাদা।
            // আগে সব কণ্ঠই ছেলেলি শোনাতো — এখন মেয়েলি মডেলে শুধু
            // মেয়েলি-চিহ্নিত কণ্ঠ, ছেলেলি মডেলে শুধু ছেলেলি-চিহ্নিত;
            // চিহ্নিত কণ্ঠ না থাকলে pitch/rate-এই আলাদা করা হয়।
            fun mark(v: android.speech.tts.Voice): Int {
                val n = v.name.lowercase()
                val f = n.contains("female") ||
                    Regex("-x-[a-z]{2}f|bnf|#f").containsMatchIn(n)
                val m = (n.contains("male") && !n.contains("female")) ||
                    Regex("-x-[a-z]{2}m|bnm|#m").containsMatchIn(n)
                return when { f -> 1; m -> -1; else -> 0 }
            }
            val wanted = if (model.female) 1 else -1
            val pool = scored.filter { mark(it) == wanted }
                .ifEmpty { scored.filter { mark(it) == 0 } }
                .ifEmpty { scored }
            val idx = models.filter { it.female == model.female }
                .indexOf(model).coerceAtLeast(0)
            val best = if (pool.isEmpty()) null
                else pool[idx % pool.size]
            if (best != null) tts.voice = best
        } catch (e: Exception) {}
        try {
            tts.setPitch(model.pitch)
            tts.setSpeechRate(model.rate)
        } catch (e: Exception) {}
    }

    const val PREVIEW = "হ্যালো আরাফাত, আমি আয়েশা। এই কণ্ঠটা তোমার কেমন লাগছে?"
}
