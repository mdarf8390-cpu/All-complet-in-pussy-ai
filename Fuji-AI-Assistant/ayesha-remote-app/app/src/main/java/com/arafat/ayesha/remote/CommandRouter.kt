package com.arafat.ayesha.remote

import android.content.Context
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/**
 * বাংলা নির্দেশ বুঝে ঠিক জায়গায় পাঠায়:
 *  - "কম্পিউটারে ..." বললে PC-তে
 *  - ফোনের কাজ হলে ফোনেই (PC ছাড়াই চলে)
 *  - বাকি সব PC অনলাইন থাকলে PC-র আয়েশা, না থাকলে ফোনের নিজের উত্তর + কিউ
 * নেটওয়ার্ক লাগতে পারে — সবসময় ব্যাকগ্রাউন্ড থ্রেড থেকে ডাকো।
 */
object CommandRouter {

    @Volatile var pcOnline: Boolean = false
    @Volatile var pendingConfirm: String? = null  // "shutdown" / "sleep"
    // v2.4 প্রসঙ্গ: শেষ সফল কাজ — "আবার চালাও/ওটা বন্ধ করো" বুঝতে
    @Volatile private var lastActionText: String? = null

    private fun has(text: String, vararg keys: String) = Fuzzy.has(text, *keys)

    fun handle(ctx: Context, raw: String): String {
        var text = raw.trim()
        // wake word সরিয়ে ফেলি
        for (w in listOf("আয়েশা", "ayesha", "হেই আয়েশা")) {
            if (text.lowercase().startsWith(w)) text = text.substring(w.length).trim()
        }
        text = text.trim(' ', ',', '।')
        if (text.isEmpty()) return "বলো, শুনতেছি।"
        // v2.7: সহজ তথ্যের প্রশ্নে সরাসরি ছোট উত্তর — brain-এ গিয়ে
        // এদিক-সেদিক অনেক কথা নয়, অ্যাপ/Play Store-এ যাওয়াও নয়।
        directAnswer(text)?.let { return it }
        // v2.7: স্পষ্ট করে ইনস্টল/ডাউনলোড বললেই কেবল Play Store।
        if (has(text, "ইনস্টল করো", "ইনস্টল করে দাও", "ডাউনলোড করো",
                "প্লে স্টোরে খুঁজো", "play store এ খুঁজো", "play store-এ খুঁজো")) {
            val q = text.replace(Regex(
                "(?i)ইনস্টল করে দাও|ইনস্টল করো|ডাউনলোড করো|প্লে স্টোরে খুঁজো|play store ?-?এ খুঁজো|অ্যাপটা|অ্যাপ|app"), " ")
                .replace(Regex("\\s+"), " ").trim(' ', '।')
            if (q.isNotBlank()) return PhoneActions.openPlayStore(ctx, q)
        }

        // নিশ্চিতকরণের উত্তর
        pendingConfirm?.let { action ->
            if (has(text, "হ্যাঁ", "হ্যা", "yes", "করো", "ঠিক আছে")) {
                pendingConfirm = null
                return pcQuick(ctx, action, confirm = true)
            }
            if (has(text, "না", "থাক", "বাতিল")) {
                pendingConfirm = null
                return "ঠিক আছে, করলাম না।"
            }
        }

        // v2.4 কণ্ঠ মডেল বদলানো: "ভয়েস বদলাও" / "কিউট ভয়েস দাও"
        if (has(text, "ভয়েস বদলাও", "কণ্ঠ বদলাও", "ভয়েস বদল", "কণ্ঠ বদল",
                "অন্য ভয়েস", "অন্য কণ্ঠ", "পরের ভয়েস", "ভয়েস দাও",
                "কণ্ঠ দাও", "ভয়েসটা বদলাও")) {
            val m = Voices.find(text) ?: Voices.next(ctx)
            if (Voices.find(text) != null) Voices.set(ctx, m)
            return "ঠিক আছে, এখন থেকে ‘${m.nameBn}’ কণ্ঠে বলবো। " +
                Voices.PREVIEW
        }
        // v2.6: শুধু আরাফাতের কণ্ঠ (নয়েজ/অন্য কেউ উপেক্ষা)
        if (has(text, "শুধু আমার কণ্ঠ বন্ধ", "আমার কণ্ঠ বন্ধ করো",
                "সবার কথা শোনো", "সবাইকে শোনো")) {
            VoicePrint.setOnlyMine(ctx, false)
            return "ঠিক আছে, এখন সবার কথাই শুনবো। আবার শুধু তোমারটা " +
                "চাইলে বলো ‘শুধু আমার কণ্ঠ শোনো’।"
        }
        if (has(text, "শুধু আমার কণ্ঠ", "শুধু আমার কথা শোনো",
                "অন্যের কথা শুনো না", "নয়েজ বাদ দাও")) {
            if (!VoicePrint.isEnrolled(ctx))
                return "আগে তোমার কণ্ঠটা শেখাও — বলো ‘আমার কণ্ঠ শেখাও’, " +
                    "তারপর তিনবার বললেই শিখে নেবো।"
            VoicePrint.setOnlyMine(ctx, true)
            return "চালু করলাম — এখন আশেপাশে নয়েজ বা অন্য কেউ বললেও " +
                "শুধু তোমার কণ্ঠই বুঝবো।"
        }
        if (has(text, "কণ্ঠ ভুলে যাও", "আমার কণ্ঠ মুছে দাও")) {
            VoicePrint.forget(ctx)
            return "তোমার কণ্ঠের ছাপ মুছে দিলাম। আবার শেখাতে চাইলে " +
                "বলো ‘আমার কণ্ঠ শেখাও’।"
        }
        // v2.5 Live মোড (Gemini Live-এর মতো): একটানা কথোপকথন,
        // মাঝে বললেই থেমে শোনে (barge-in), স্ক্রিন/ক্যামেরা দেখতে পারে
        if (has(text, "লাইভ মোড বন্ধ", "লাইভ বন্ধ", "লাইভ শেষ")) {
            return "লাইভ মোড শেষ করলাম। ডাকলেই আবার আসবো।"
        }
        if (has(text, "লাইভ মোড", "লাইভে কথা", "লাইভ চালু", "live mode",
                "জেমিনি লাইভ", "gemini live", "লাইভে আসো")) {
            VoiceService.start(ctx)
            return "লাইভ মোডে আছি আরাফাত — একটানা কথা বলো, মাঝে বললেই " +
                "থেমে শুনবো। স্ক্রিন দেখতে বললে ‘স্ক্রিন দেখো’, ক্যামেরা " +
                "খুলতে বললে ‘ক্যামেরা খোলো’ বলো।"
        }
        // v2.5: অ্যাপ সেট করা — "ইউটিউব হিসেবে YouTube Morphe সেট করো",
        // "গানের অ্যাপ YT Music Morphe করো"
        if (has(text, "সেট করো", "সেট করে দাও", "হিসেবে রাখো") &&
            has(text, "ইউটিউব", "youtube", "গান", "মিউজিক", "music")) {
            val role = if (has(text, "গান", "মিউজিক", "music") &&
                !has(text, "ইউটিউব", "youtube")) "music"
                else if (has(text, "মিউজিক", "music")) "music" else "youtube"
            val cands = PhoneActions.appCandidates(ctx, role)
            val chosen = cands.firstOrNull { (label, _) ->
                Fuzzy.normalize(text).contains(Fuzzy.normalize(label)) }
                ?: cands.firstOrNull()
            if (chosen != null) {
                Prefs.setAppFor(ctx, role, chosen.second)
                return "ঠিক আছে, এখন থেকে " +
                    (if (role == "music") "গানের অ্যাপ" else "YouTube") +
                    " বললে ‘${chosen.first}’ খুলবো।"
            }
            return "সেট করার মতো অ্যাপ পেলাম না। অ্যাপের ভেতরে " +
                "‘অ্যাপ সেট করো’ বাটনেও বেছে দিতে পারো।"
        }
        // v2.5 স্ক্রিন কন্ট্রোল: scroll/click/type যেকোনো জায়গায়
        val acc = AyeshaAccessibilityService.instance
        if (has(text, "নিচে স্ক্রল", "স্ক্রল ডাউন", "scroll down", "নিচে নামাও", "নিচে যাও স্ক্রিন")) {
            return if (acc?.scroll(true) == true) "নিচে স্ক্রল করে দিলাম।"
            else "স্ক্রিন চালাতে একবার ‘আয়েশা হাত’ চালু করে দাও।"
        }
        if (has(text, "উপরে স্ক্রল", "স্ক্রল আপ", "scroll up", "উপরে ওঠাও", "উপরে যাও স্ক্রিন")) {
            return if (acc?.scroll(false) == true) "উপরে স্ক্রল করে দিলাম।"
            else "স্ক্রিন চালাতে একবার ‘আয়েশা হাত’ চালু করে দাও।"
        }
        if (has(text, "বামে সোয়াইপ", "বাম দিকে টানো", "swipe left")) {
            return if (acc?.swipe(true) == true) "বামে সরিয়ে দিলাম।"
            else "স্ক্রিন চালাতে একবার ‘আয়েশা হাত’ চালু করে দাও।"
        }
        if (has(text, "ডানে সোয়াইপ", "ডান দিকে টানো", "swipe right")) {
            return if (acc?.swipe(false) == true) "ডানে সরিয়ে দিলাম।"
            else "স্ক্রিন চালাতে একবার ‘আয়েশা হাত’ চালু করে দাও।"
        }
        if (has(text, "মাঝখানে ক্লিক", "মাঝে ক্লিক", "ক্লিক করো", "ট্যাপ করো")) {
            val what = text.replace(Regex("মাঝখানে|মাঝে|ক্লিক করো|ট্যাপ করো|ক্লিক|ট্যাপ"), "")
                .trim(' ', '।')
            if (what.length >= 2 && acc?.clickText(what) == true)
                return "‘$what’-এ ক্লিক করে দিলাম।"
            return if (acc?.tapCenter() == true) "ক্লিক করে দিলাম।"
            else "স্ক্রিন চালাতে একবার ‘আয়েশা হাত’ চালু করে দাও।"
        }
        if (has(text, "লিখো", "টাইপ করো") &&
            !has(text, "মেসেজ", "whatsapp", "হোয়াটসঅ্যাপ", "facebook", "ফেসবুক")) {
            val what = text.substringAfter("লিখো").substringAfter("টাইপ করো")
                .trim(' ', ':', '।')
            if (what.isNotBlank()) {
                return if (acc?.typeText(what) == true) "লিখে দিলাম: $what"
                else "লেখার বাক্সটা পেলাম না — আগে বাক্সে ট্যাপ করে আবার বলো।"
            }
        }
        HelpBox.customCommand(ctx, text)?.let { action ->
            if (action != text) return handle(ctx, action)
        }
        val toPc = has(text, "কম্পিউটারে", "কম্পিউটার", "পিসিতে", "pc")
        val toPhone = has(text, "ফোনে", "মোবাইলে", "ফোনটা", "মোবাইলটা")

        // ---- কম্পিউটারের সরাসরি কাজ ----
        if (has(text, "কম্পিউটার অন", "কম্পিউটার চালু", "পিসি অন", "pc on", "কম্পিউটার জাগাও"))
            return PcClient.wakePc(ctx)
        if (toPc && has(text, "লক")) return pcQuick(ctx, "lock")
        if (toPc && has(text, "শাটডাউন", "বন্ধ করো", "অফ করো")) {
            pendingConfirm = "shutdown"
            return "কম্পিউটার বন্ধ করে দেবো? হ্যাঁ বললেই করবো।"
        }
        if (toPc && has(text, "ঘুম", "স্লিপ", "sleep")) {
            pendingConfirm = "sleep"
            return "কম্পিউটার ঘুম পাড়িয়ে দেবো? হ্যাঁ বললেই করবো।"
        }

        // ---- ফোনের নিজের কাজ (PC ছাড়াই চলে) ----
        if (!toPc) {
            // v2.4: "আবার চালাও / ওটাই করো" — আগের কাজটাই আবার
            if (has(text, "আবার চালাও", "আবার করো", "ওটাই করো",
                    "আবার খোলো", "আবার দাও") && lastActionText != null)
                phoneCommand(ctx, lastActionText!!)?.let { return it }
            phoneCommand(ctx, text)?.let {
                lastActionText = text; return it }
            // v2.4 ভুল শুনলেও নিজে মিলিয়ে নেওয়া: শব্দ ঠিক করে
            // আবার চেষ্টা — "ফেসবুখ খলো" -> "ফেসবুক খোলো" হয়ে কাজ হবে।
            // আবার জিজ্ঞেস করা নয়, অনুমান করে কাজ করাই নিয়ম।
            val corrected = Fuzzy.correct(text)
            if (corrected != Fuzzy.normalize(text)) {
                phoneCommand(ctx, corrected)?.let {
                    lastActionText = corrected; return it }
            }
            // শেষ অনুমান: কাজের মতো শুনালে ভেতরের অ্যাপের নামটা
            // খুঁজে খুলে দিই (নিরাপদ কাজ; বিপজ্জনক কাজে নিশ্চিতকরণ
            // আগের মতোই লাগবে)। তাও না হলে brain প্রসঙ্গ ধরে
            // সবচেয়ে সম্ভাব্য অর্থ ধরে উত্তর দেবে — "আবার বলো" নয়।
            // v2.7: অনুমানে অ্যাপ খুলি না — শুধু স্পষ্ট "খোলো/ওপেন/
            // চালু করো" থাকলে, তাও চেনা ইনস্টল করা অ্যাপ হলেই।
            // প্রশ্ন/আড্ডা/নয়েজে অ্যাপ বা Play Store খুলবে না।
            if (!isQuestion(corrected) && has(corrected, "খোলো", "ওপেন",
                    "চালু করো", "ঢুকো")) {
                PhoneActions.openAppByNameOnly(ctx,
                    corrected.replace(Regex(
                        "খোলো|চালু করো|ওপেন করো|ওপেন|ঢুকো"), " ")
                        .trim())?.let {
                    lastActionText = corrected; return it }
            }
        }

        // ---- বাকি সব: আসল AI মস্তিষ্ক (key ছাড়াই ফ্রি, তারপর PC, তারপর লোকাল) ----
        // স্পষ্ট করে "কম্পিউটারে" বললে PC-তেই যাবে
        if (toPc && PcClient.paired(ctx)) {
            return try {
                val res = PcClient.command(ctx, text)
                pcOnline = true
                Brain.concise(text, res.optString("reply", "হয়ে গেছে।"))
            } catch (e: Exception) {
                pcOnline = false
                Brain.chat(ctx, text)
            }
        }
        return Brain.chat(ctx, text)
    }

    /** v2.7: প্রশ্ন কিনা — প্রশ্নে কখনো অ্যাপ/Play Store খুলবে না। */
    private fun isQuestion(text: String): Boolean {
        val t = Fuzzy.normalize(text)
        if (t.contains("?") || t.contains("？")) return true
        val q = setOf("কি", "কী", "কেন", "কবে", "কোথায়", "কেমন", "কত",
            "কার", "কে", "কোন", "কীভাবে", "কিভাবে", "কখন", "কয়টা",
            "কিবার", "কীবার")
        return t.split(" ").any { it in q } ||
            listOf("কি বার", "কী বার", "কত তারিখ", "কেমন আছো",
                "কী করছো", "কি করছো").any { t.contains(it) }
    }

    /** v2.7: বার/তারিখ/মাস/সাল — এক লাইনে সরাসরি উত্তর। */
    private fun directAnswer(text: String): String? {
        val t = Fuzzy.normalize(text)
        val cal = Calendar.getInstance()
        fun bnDay(offset: Int): String {
            val c = cal.clone() as Calendar
            c.add(Calendar.DAY_OF_YEAR, offset)
            return SimpleDateFormat("EEEE", Locale("bn", "BD")).format(c.time)
        }
        if (listOf("কি বার", "কী বার", "কিবার", "কীবার", "কোন বার",
                "বার কত", "আজ বার").any { t.contains(it) }) {
            return when {
                t.contains("গতকাল") || t.contains("গত কাল") ->
                    "গতকাল ${bnDay(-1)} ছিল।"
                t.contains("আগামীকাল") || t.contains("আগামিকাল") ||
                    t.contains("কালকে") || t.contains("কাল কি") ||
                    t.contains("কাল কী") -> "কাল ${bnDay(1)}।"
                else -> "আজ ${bnDay(0)}।"
            }
        }
        if (listOf("কত তারিখ", "আজ তারিখ", "আজকে তারিখ", "তারিখ কত",
                "আজকের তারিখ").any { t.contains(it) })
            return "আজ " + SimpleDateFormat("d MMMM yyyy",
                Locale("bn", "BD")).format(Date()) + "।"
        if (listOf("কোন মাস", "কি মাস", "কী মাস", "মাসের নাম")
                .any { t.contains(it) })
            return "এখন " + SimpleDateFormat("MMMM",
                Locale("bn", "BD")).format(Date()) + " মাস।"
        if (listOf("কত সাল", "কোন সাল", "কত বছর চলছে")
                .any { t.contains(it) })
            return "এখন " + SimpleDateFormat("yyyy",
                Locale("bn", "BD")).format(Date()) + " সাল।"
        return null
    }

    /** কাজের নির্দেশের মতো শোনাচ্ছে কিনা (v2.2 guard)। */
    private fun looksLikeAction(text: String): Boolean = has(text,
        "খোলো", "ওপেন", "চালু করো", "বন্ধ করো", "অন করো", "অফ করো",
        "পাঠাও", "মেসেজ দাও", "কল করো", "ফোন করো", "জ্বালাও", "নিভাও",
        "টর্চ", "ফ্ল্যাশলাইট", "ওয়াইফাই", "ব্লুটুথ", "লক করো", "আনলক",
        "সার্চ", "খুঁজো", "ডিলিট", "মুছে দাও", "ইনস্টল", "ডাউনলোড",
        "স্ক্রিনশট", "ছবি তোলো", "ভিডিও করো", "রেকর্ড করো", "টাইমার",
        "অ্যালার্ম", "রিমাইন্ডার", "বাড়াও", "কমাও", "থামাও", "চালাও",
        "সেট করো", "লাগাও", "বসাও", "নামিয়ে দাও", "ঢুকো")

    private fun pcQuick(ctx: Context, action: String, confirm: Boolean = false): String {
        if (!PcClient.paired(ctx))
            return "আগে কম্পিউটারের সাথে পেয়ার করতে হবে। অ্যাপে ঠিকানা আর PIN দাও।"
        return try {
            val res = PcClient.quick(ctx, action, confirm)
            pcOnline = true
            res.optString("message", res.optString("reply", "হয়ে গেছে।"))
        } catch (e: Exception) {
            pcOnline = false
            "কম্পিউটার এখন বন্ধ বা নেটওয়ার্কে নেই মনে হচ্ছে।"
        }
    }

    /** ফোনের কাজ হলে উত্তর, না হলে null। */
    private fun phoneCommand(ctx: Context, text: String): String? {
        val t = text.lowercase()
        // কাজের নির্দেশ সবার আগে, মস্তিষ্কের আগে — আয়েশা নিজে করে দেয়,
        // সেটিংসে যাওয়ার নির্দেশ দেয় না।
        val off = has(t, "বন্ধ", "নিভা", "অফ", "off", "থামাও")
        val on = has(t, "জ্বালা", "চালু", "অন", "on", "দাও", "করো", "খোলো")
        when {
            has(t, "ব্যাটারি", "চার্জ কত", "ব্যাটারি কত", "চার্জ আছে", "battery") ->
                return PhoneActions.battery(ctx)
            has(t, "কয়টা বাজে", "সময় কত", "কটা বাজে", "কয়টা বাজলো", "টাইম কত",
                "এখন কয়টা", "কয়টা বাজল", "time কত") -> return PhoneActions.timeNow()
            // ব্রাইটনেস আগে (নইলে "আলো বাড়াও" টর্চ ভেবে বসতো)
            has(t, "ব্রাইটনেস", "brightness") ||
                (has(t, "আলো", "লাইট") && has(t, "বাড়া", "কমা", "বেশি", "কম কর")) ->
                return PhoneActions.brightness(ctx,
                    has(t, "বাড়া", "বেশি", "ফুল"))
            // টর্চ: সব বাংলা/ইংরেজি রূপ
            has(t, "টর্চ", "ফ্ল্যাশলাইট", "ফ্লাশলাইট", "ফ্ল্যাসলাইট", "ফ্লাশ লাইট",
                "flashlight", "torch") ||
                (has(t, "লাইট", "আলো") && !has(t, "আলোচনা", "হাইলাইট") &&
                    has(t, "জ্বালা", "চালু", "অন করো", "নিভা", "বন্ধ", "অফ")) ||
                has(t, "অন্ধকার লাগছে", "অন্ধকার হয়ে") ||
                (Fuzzy.nearWord(t, "টর্চ", "ফ্ল্যাশলাইট") && (on || off)) ->
                return PhoneActions.flashlight(ctx, if (off) false else true)
            // v2.7: নাম শুনলেই নয় — চালু/বন্ধ স্পষ্ট বললেই কাজ।
            // "ওয়াইফাই আছে?" জাতীয় প্রশ্নে প্যানেল খুলবে না।
            has(t, "ওয়াইফাই", "wifi", "wi-fi") &&
                has(t, "চালু", "বন্ধ", "অন করো", "অফ করো", "খোলো") ->
                return PhoneActions.wifi(ctx, if (off) false else true)
            has(t, "ব্লুটুথ", "bluetooth") &&
                has(t, "চালু", "বন্ধ", "অন করো", "অফ করো", "খোলো") ->
                return PhoneActions.bluetooth(ctx, if (off) false else true)
            has(t, "এয়ারপ্লেন", "airplane", "বিমান মোড") ->
                return PhoneActions.openSettingsPage(ctx,
                    android.provider.Settings.ACTION_AIRPLANE_MODE_SETTINGS,
                    "এয়ারপ্লেন মোডের পেজটা খুলে দিলাম, সুইচটা বদলালেই হয়ে যাবে।")
            has(t, "হটস্পট", "hotspot") ->
                return PhoneActions.openSettingsPage(ctx,
                    "android.settings.TETHER_SETTINGS",
                    "হটস্পটের পেজটা খুলে দিলাম, সুইচটা বদলালেই হয়ে যাবে।")
            has(t, "বিরক্ত কোরো না", "ডু নট ডিস্টার্ব", "dnd") ->
                return PhoneActions.dnd(ctx, !off)
            has(t, "সাইলেন্ট", "silent") -> return PhoneActions.ringer(ctx, "silent")
            has(t, "ভাইব্রেশন", "ভাইব্রেট", "vibrate") ->
                return PhoneActions.ringer(ctx, "vibrate")
            has(t, "রিংটোন চালু", "শব্দ মোড", "রিং চালু") ->
                return PhoneActions.ringer(ctx, "normal")
            has(t, "মিউট", "mute") -> return PhoneActions.mute(ctx, !off)
            has(t, "শব্দ", "ভলিউম", "আওয়াজ", "সাউন্ড", "volume") &&
                has(t, "বাড়া", "বেশি", "জোরে", "ফুল") ->
                return if (has(t, "ফুল")) PhoneActions.volumeSet(ctx, 100)
                       else PhoneActions.volume(ctx, true)
            has(t, "শব্দ", "ভলিউম", "আওয়াজ", "সাউন্ড", "volume") &&
                has(t, "কমা", "কম", "আস্তে") ->
                return PhoneActions.volume(ctx, false)
            has(t, "গান থামাও", "গান বন্ধ", "মিউজিক থামাও", "pause") ->
                return PhoneActions.mediaKey(ctx, "pause")
            has(t, "পরের গান", "next song") -> return PhoneActions.mediaKey(ctx, "next")
            has(t, "আগের গান", "previous song") -> return PhoneActions.mediaKey(ctx, "prev")
            // নাম বলা অ্যাপে নির্দিষ্ট গান: "ইউটিউবে X চালাও",
            // "YT Music-এ X বাজাও", "X গানটা চালাও"
            (has(t, "চালাও", "বাজাও", "শোনাও") &&
                has(t, "ইউটিউব", "youtube", "yt music", "মিউজিক", "গান",
                    "spotify", "স্পটিফাই")) -> {
                val hint = when {
                    has(t, "spotify", "স্পটিফাই") -> "spotify"
                    has(t, "yt music", "ইউটিউব মিউজিক", "youtube music") -> "yt music"
                    has(t, "ইউটিউব", "youtube") -> "youtube"
                    else -> "গান" }
                val q = text.replace(Regex(
                    "(?i)স্পটিফাইয়ে|স্পটিফাই|spotify-এ|spotify|ইউটিউব মিউজিকে|ইউটিউব মিউজিক|yt music-এ|yt music এ|yt music|youtube music|ইউটিউবে|ইউটিউব|youtube-এ|youtube|গানটা|গান|মিউজিক|চালাও|বাজাও|শোনাও|চালিয়ে দাও|বাজিয়ে দাও|প্লে করো|play"), " ")
                    .replace(Regex("\\s+"), " ").trim(' ', '।', ',')
                return if (q.length >= 2) PhoneActions.playSong(ctx, q, hint)
                       else PhoneActions.mediaKey(ctx, "play")
            }
            has(t, "গান চালাও", "গান বাজাও", "মিউজিক চালাও") ->
                return PhoneActions.mediaKey(ctx, "play")
            has(t, "ফোন লক", "মোবাইল লক", "স্ক্রিন লক", "লক করো", "লক করে দাও") &&
                !has(t, "কম্পিউটার") -> return PhoneActions.lockPhone(ctx)
            has(t, "পেছনে যাও", "ব্যাক করো", "back যাও") ->
                return PhoneActions.globalAction(ctx, "back")
            has(t, "সাম্প্রতিক অ্যাপ", "রিসেন্ট অ্যাপ", "recent apps") ->
                return PhoneActions.globalAction(ctx, "recents")
            has(t, "নোটিফিকেশন দেখাও", "নোটিফিকেশন নামাও", "নোটিফিকেশনগুলো") ->
                return PhoneActions.globalAction(ctx, "notifications")
            has(t, "কুইক সেটিংস", "উপরের প্যানেল") ->
                return PhoneActions.globalAction(ctx, "quick")
            has(t, "পাওয়ার মেনু") ->
                return PhoneActions.globalAction(ctx, "power")
            has(t, "টাইমার") -> {
                val bn = "০১২৩৪৫৬৭৮৯"
                val norm = text.map { c -> if (c in bn) ('0' + bn.indexOf(c)) else c }
                    .joinToString("")
                val mins = Regex("(\\d+)").find(norm)?.groupValues?.get(1)?.toIntOrNull()
                return if (mins != null) PhoneActions.timer(ctx, mins)
                       else "কত মিনিটের টাইমার দেবো বলো, যেমন ‘৫ মিনিটের টাইমার দাও’।"
            }
            has(t, "হোমে যাও", "হোম স্ক্রিন", "হোমে নিয়ে যাও") ->
                return PhoneActions.goHome(ctx)
            has(t, "ক্যামেরা খোলো", "ক্যামেরা চালু", "ছবি তোলো", "সেলফি", "ক্যামেরায় দেখো", "ক্যামেরা দেখো", "সামনে কী আছে", "সামনে কি আছে") ->
                return PhoneActions.camera(ctx)
        }

        // মনে রাখো / মনে আছে / ভুলে যাও — ফোনের নিজের স্মৃতি + PC থাকলে সেখানেও
        if (has(t, "মনে রাখো", "মনে রেখো")) {
            val fact = text.substringAfter("মনে রাখো").substringAfter("মনে রেখো")
                .trim(' ', ':', '।')
            if (fact.isNotBlank()) {
                val r = LocalMemory.remember(ctx, fact)
                Thread { LocalMemory.syncToPc(ctx) }.start()
                return r
            }
        }
        if (has(t, "ভুলে যাও")) {
            val q = text.substringAfter("ভুলে যাও").trim()
            if (q.isNotBlank()) return LocalMemory.forget(ctx, q)
        }
        if (has(t, "মনে আছে")) {
            LocalMemory.recall(ctx, text)?.let { return "মনে আছে: $it" }
            // ফোনে না পেলে PC-র স্মৃতিতে খুঁজি (নিচে PC পথে যাবে)
            if (!PcClient.paired(ctx)) return "এটা আমার মনে নেই।"
        }

        // মেসেজ অ্যাপে ঢুকে লিখে পাঠানো:
        // "ফেসবুকে রহিমকে মেসেজ দাও: আসছি" / "মেসেঞ্জারে ... বলো আসছি"
        val msgApps = listOf(
            Triple(listOf("whatsapp", "হোয়াটসঅ্যাপ", "ওয়াটসঅ্যাপ"), "WhatsApp", "com.whatsapp"),
            Triple(listOf("messenger", "মেসেঞ্জার"), "Messenger", "com.facebook.orca"),
            Triple(listOf("facebook", "ফেসবুক", "ফেইসবুক"), "Facebook", "com.facebook.katana"),
            Triple(listOf("instagram", "ইনস্টাগ্রাম", "ইন্সটাগ্রাম"), "Instagram", "com.instagram.android"),
            Triple(listOf("telegram", "টেলিগ্রাম"), "Telegram", "org.telegram.messenger"),
            Triple(listOf("imo", "ইমো"), "imo", "com.imo.android.imoim"))
        for ((names, appName, pkg) in msgApps) {
            if (has(t, *names.toTypedArray()) &&
                has(t, "মেসেজ", "লিখো", "লিখে", "পাঠাও")) {
                val (target, msg) = parseTargetMessage(text)
                if (msg.isNotBlank())
                    return PhoneActions.messageApp(ctx, appName, pkg, target, msg)
                return PhoneActions.messageApp(ctx, appName, pkg, target, "")
            }
        }
        // SMS
        if (has(t, "sms", "এসএমএস") && has(t, "পাঠাও", "দাও", "করো")) {
            val (target, msg) = parseTargetMessage(text)
            return PhoneActions.sms(ctx, target, msg)
        }
        // কল
        if (has(t, "কল করো", "কল দাও", "কল দে", "ফোন করো", "ফোন দাও",
                "ডায়াল করো", "call করো", "call দাও")) {
            val target = text.replace(Regex(
                "কল করে দাও|কল করো|কল কর|কল দাও|কল দে|ফোন করে দাও|ফোন করো|ফোন কর|ফোন দাও|ফোন দে|ডায়াল করো|call করো|call দাও|কে|করে"), "")
                .trim(' ', '।')
            if (target.isNotBlank()) return PhoneActions.call(ctx, target)
        }
        // অ্যালার্ম: "সকাল ৭টায় অ্যালার্ম দাও" (সংখ্যা বাংলা/ইংরেজি)
        if (has(t, "অ্যালার্ম", "এলার্ম", "alarm", "জাগিয়ে দিও", "জাগিয়ে দাও", "উঠিয়ে দিও")) {
            parseTime(text)?.let { (h, m) -> return PhoneActions.alarm(ctx, h, m) }
            return "কয়টায় অ্যালার্ম দেবো বলো, যেমন ‘সকাল ৭টায় অ্যালার্ম দাও’।"
        }
        // সার্চ
        if (has(t, "খুঁজো", "সার্চ করো", "সার্চ দাও", "search করো",
                "গুগলে খুঁজো", "ইউটিউবে খুঁজো")) {
            val q = text.replace(Regex("খুঁজো|খুজো|খোঁজো|সার্চ করো|সার্চ কর|সার্চ দাও|search|গুগলে|ইউটিউবে|ইউ টিউবে|youtube এ|youtube"), "")
                .trim(' ', '।')
            if (q.isNotBlank())
                return PhoneActions.search(ctx, q, has(t, "ইউটিউব", "youtube"))
        }
        // ওয়েবসাইট / রাস্তা
        if (has(t, ".com", ".net", ".org", "www.")) {
            val url = text.split(" ").firstOrNull {
                it.contains(".com") || it.contains(".net") ||
                it.contains(".org") || it.contains("www.") }
            if (url != null) return PhoneActions.openUrl(ctx, url.trim('।', ','))
        }
        if (has(t, "রাস্তা দেখাও", "কীভাবে যাবো", "কিভাবে যাবো", "নেভিগেশন")) {
            val place = text.replace(Regex("রাস্তা দেখাও|কীভাবে যাবো|কিভাবে যাবো|নেভিগেশন|যাবো"), "")
                .trim(' ', '।')
            if (place.isNotBlank()) return PhoneActions.navigate(ctx, place)
        }
        // ---- বাড়তি সুবিধা ও মজা ----
        extrasCommand(ctx, text)?.let { return it }
        // অ্যাপ খোলো — যেকোনো ইনস্টল করা অ্যাপ, নামে fuzzy মিল
        if (!isQuestion(text) && has(t, "খোলো", "open", "চালু করো",
                "ওপেন", "ঢুকো", "অ্যাপটা চালু", "অ্যাপ খোলো",
                "স্টার্ট করো")) {
            PhoneActions.openApp(ctx, text)?.let { return it }
        }
        // v2.7: শুধু অ্যাপের নাম (১-২ শব্দ, প্রশ্ন নয়, চেনা অ্যাপ)
        // বললেই খুলবে — আড্ডা/প্রশ্ন/নয়েজের শব্দে নয়।
        if (!isQuestion(text) &&
            Fuzzy.normalize(text).split(" ").size <= 2) {
            PhoneActions.openAppByNameOnly(ctx, text)?.let { return it }
        }
        return null
    }

    private fun extrasCommand(ctx: Context, text: String): String? {
        val t = text.lowercase()
        fun after(vararg keys: String): String {
            var r = text
            for (k in keys) r = r.replace(k, "")
            return r.trim(' ', ':', '।')
        }
        return when {
            has(t, "ফোন খুঁজো", "ফোনটা বাজাও", "বেজে ওঠো") -> Extras.findPhone(ctx)
            has(t, "আমি কোথায়", "জায়গা বলো", "লোকেশন") -> Extras.locationText(ctx)
            has(t, "অটো রিপ্লাই", "অটো উত্তর", "auto reply") -> {
                val on = !has(t, "বন্ধ", "অফ")
                Extras.setToggle(ctx, "auto_reply", on)
                Extras.setToggle(ctx, "read_notifications", true)
                if (on) "অটো রিপ্লাই চালু। মেসেজ এলে আমি নিজে সুন্দর করে উত্তর পাঠিয়ে দেবো। বন্ধ করতে বলো ‘অটো রিপ্লাই বন্ধ করো’।"
                else "অটো রিপ্লাই বন্ধ করে দিলাম।"
            }
            has(t, "নীরব মোড", "ঘুম মোড") -> {
                Extras.setToggle(ctx, "quiet_mode", !has(t, "বন্ধ"))
                if (has(t, "বন্ধ")) "নীরব মোড বন্ধ।" else "নীরব মোড চালু। ডাকলেই সাড়া দেবো।"
            }
            has(t, "মনোযোগ মোড", "পড়ার মোড") -> Extras.focusMode(ctx, !has(t, "বন্ধ"))
            has(t, "সকালের খবর", "দিনের খবর", "সকালের রুটিন") -> Extras.morningBriefing(ctx)
            has(t, "রাতের রুটিন") -> Extras.routine(ctx, "রাত")
            has(t, "বাসার রুটিন") -> Extras.routine(ctx, "বাসা")
            has(t, "আবহাওয়া") -> Extras.weather(ctx)
            has(t, "নামাজের সময়") -> Extras.prayerTimes(ctx)
            has(t, "খবর বলো", "খবর শোনাও", "সংবাদ") -> Fun.news(ctx)
            has(t, "দাম কত", "কত টাকা") -> Fun.price(ctx, text)
            has(t, "কৌতুক", "জোকস", "হাসাও", "মজার কথা") -> Brain.chat(ctx, "একটা মজার বাংলা কৌতুক বলো")
            has(t, "গল্প বলো", "গল্প শোনাও", "একটা গল্প", "গল্পটা বলো") -> Brain.chat(ctx, text)
            has(t, "খেলা খেলো", "খেলা খেলি", "সংখ্যার খেলা", "খেলতে চাই") && !has(t, "কম্পিউটার") -> Fun.guessGame(text)
            has(t, "শব্দ শেখাও", "ইংরেজি শেখাও") -> Fun.learnWord()
            has(t, "অনুশীলন", "প্র্যাকটিস") -> Fun.practice(ctx, text)
            has(t, "অনুবাদ") -> HelpBox.chat(ctx, "অনুবাদ করে দাও: $text")
            has(t, "নোট লিখো", "নোট রাখো") -> Extras.note(ctx, after("নোট লিখো", "নোট রাখো"))
            has(t, "নোট দেখাও", "নোটগুলো") -> Extras.notes(ctx)
            has(t, "কাজ লিখো", "টুডু", "কাজ যোগ") -> Extras.todo(ctx, after("কাজ লিখো", "টুডু", "কাজ যোগ করো"))
            has(t, "কাজের তালিকা", "কাজগুলো") -> Extras.todos(ctx)
            has(t, "খরচ লিখো", "খরচ রাখো") -> Extras.expense(ctx, after("খরচ লিখো", "খরচ রাখো"))
            has(t, "খরচের হিসাব") -> Extras.expenses(ctx)
            has(t, "ডায়েরি লিখো", "ডায়েরিতে লিখো", "ডায়েরি দেখাও") -> Extras.diary(ctx, after("ডায়েরি লিখো", "ডায়েরি"))
            has(t, "অভ্যাস লিখো", "অভ্যাস যোগ", "অভ্যাস দেখাও") -> Extras.habit(ctx, after("অভ্যাস"))
            has(t, "স্ক্রিন পড়ো", "স্ক্রিনে কী", "স্ক্রিন দেখো", "স্ক্রিনে কি আছে", "স্ক্রিনে কী আছে", "দেখো তো স্ক্রিনে") ->
                AyeshaAccessibilityService.instance?.readScreen()
                    ?: PhoneActions.openSettingsPage(ctx,
                        android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS,
                        "একবারের অনুমতির পেজটা খুলে দিলাম। ‘আয়েশা হাত’ চালু করে দিলেই এরপর থেকে আমি নিজে স্ক্রিন পড়ে শোনাবো।")
            has(t, "স্ক্রিনশট", "screenshot") ->
                AyeshaAccessibilityService.instance?.screenshot()
                    ?: PhoneActions.openSettingsPage(ctx,
                        android.provider.Settings.ACTION_ACCESSIBILITY_SETTINGS,
                        "একবারের অনুমতির পেজটা খুলে দিলাম। ‘আয়েশা হাত’ চালু করে দিলেই এরপর থেকে মুখে বললেই আমি নিজে স্ক্রিনশট নিয়ে নেবো।")
            has(t, "কপি করো") -> Extras.copyToClipboard(ctx, after("কপি করো"))
            has(t, "ক্লিপবোর্ড কম্পিউটারে", "কপি কম্পিউটারে") -> Extras.clipboardToPc(ctx)
            has(t, "qr", "কিউআর") -> Extras.qrScan(ctx)
            has(t, "জরুরি সাহায্য", "sos", "বিপদে আছি", "জরুরি কল") -> Extras.sos(ctx)
            has(t, "ব্যাকআপ নাও", "ব্যাকআপ করো", "ব্যাকআপ রাখো") -> Extras.backupMemory(ctx)
            has(t, "ভিডিও বানাও", "ভিডিও তৈরি") ->
                MediaGen.makeVideo(ctx, after("ভিডিও বানাও", "ভিডিও তৈরি করো"))
            has(t, "ছবি বানাও", "ছবি আঁকো", "ছবি তৈরি") ->
                MediaGen.makeImage(ctx, after("ছবি বানাও", "ছবি আঁকো", "ছবি তৈরি করো"))
            else -> null
        }
    }

    private fun parseTargetMessage(text: String): Pair<String, String> {
        // "... রহিমকে মেসেজ দাও: আসছি" / "... রহিমকে বলো আসছি"
        var msg = ""
        var head = text
        if (text.contains(":")) {
            head = text.substringBefore(":")
            msg = text.substringAfter(":").trim()
        } else if (text.contains("বলো")) {
            head = text.substringBefore("বলো")
            msg = text.substringAfter("বলো").trim()
        }
        val target = head
            .replace(Regex("(?i)whatsapp|হোয়াটসঅ্যাপ|ওয়াটসঅ্যাপ|messenger|মেসেঞ্জার|facebook|ফেসবুক|ফেইসবুক|instagram|ইনস্টাগ্রাম|telegram|টেলিগ্রাম|imo|ইমো|sms|এসএমএস|মেসেজ|দাও|পাঠাও|করো|লিখো|লিখে"), "")
            .replace(Regex("(?<=\\s)(এ|তে)(?=\\s|$)"), " ")
            .replace("কে", "").trim(' ', '।', ',')
        return target to msg
    }

    private fun parseTime(text: String): Pair<Int, Int>? {
        val bn = "০১২৩৪৫৬৭৮৯"
        val norm = text.map { c -> if (c in bn) ('0' + bn.indexOf(c)) else c }
            .joinToString("")
        val m = Regex("(\\d{1,2})\\s*[:টা]\\s*(\\d{1,2})?").find(norm) ?: return null
        var hour = m.groupValues[1].toInt()
        val minute = m.groupValues[2].toIntOrNull() ?: 0
        when {
            norm.contains("বিকাল") || norm.contains("সন্ধ্যা") || norm.contains("রাত") ->
                if (hour < 12) hour += 12
            norm.contains("দুপুর") -> if (hour < 12) hour += 12
        }
        return hour % 24 to minute
    }

    /** PC অনলাইন কিনা দেখে কিউ + স্মৃতি সিঙ্ক করে। ব্যাকগ্রাউন্ডে ডাকো। */
    fun checkPcAndSync(ctx: Context): Boolean {
        if (!PcClient.paired(ctx)) { pcOnline = false; return false }
        return try {
            val st = PcClient.status(ctx)
            pcOnline = st.optBoolean("ok")
            if (pcOnline) {
                val mac = st.optString("mac")
                if (mac.isNotBlank()) Prefs.setPcMac(ctx, mac)
                PcClient.flushQueue(ctx)
                LocalMemory.syncToPc(ctx)
            }
            pcOnline
        } catch (e: Exception) {
            pcOnline = false; false
        }
    }
}
