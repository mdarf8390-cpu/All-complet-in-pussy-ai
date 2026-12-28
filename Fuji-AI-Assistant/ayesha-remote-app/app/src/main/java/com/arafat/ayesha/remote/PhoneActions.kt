package com.arafat.ayesha.remote

import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.camera2.CameraManager
import android.media.AudioManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.ActivityOptions
import android.app.NotificationManager
import android.app.PendingIntent
import android.bluetooth.BluetoothAdapter
import android.bluetooth.BluetoothManager
import android.net.wifi.WifiManager
import android.view.KeyEvent
import android.net.Uri
import android.os.BatteryManager
import android.os.Build
import android.provider.AlarmClock
import android.provider.ContactsContract
import android.provider.MediaStore
import android.provider.Settings
import android.telephony.SmsManager
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** ফোনের ভেতরের কাজগুলো। সবই আরাফাতের বলা নির্দেশে চলে। */
object PhoneActions {

    private var torchOn = false

    fun battery(ctx: Context): String {
        val intent = ctx.registerReceiver(null,
            IntentFilter(Intent.ACTION_BATTERY_CHANGED))
        val level = intent?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = intent?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val status = intent?.getIntExtra(BatteryManager.EXTRA_STATUS, -1) ?: -1
        val pct = if (level >= 0) level * 100 / scale else -1
        val charging = status == BatteryManager.BATTERY_STATUS_CHARGING ||
            status == BatteryManager.BATTERY_STATUS_FULL
        return if (pct < 0) "ব্যাটারি কত আছে বুঝতে পারলাম না।"
        else "ব্যাটারি $pct শতাংশ" + if (charging) ", চার্জ হচ্ছে।" else " আছে।"
    }

    fun timeNow(): String {
        val fmt = SimpleDateFormat("h:mm a", Locale.US)
        val day = SimpleDateFormat("EEEE, d MMMM", Locale("bn", "BD"))
        return "এখন সময় ${fmt.format(Date())}, ${day.format(Date())}।"
    }

    // setTorchMode-এ CAMERA অনুমতি লাগে না। আসল অবস্থা callback-এ মিলিয়ে রাখি,
    // যাতে বাইরে থেকে টর্চ বদলালেও আয়েশা ঠিকটা জানে।
    @Volatile private var torchCallbackSet = false
    private fun syncTorch(ctx: Context, cm: CameraManager) {
        if (torchCallbackSet) return
        torchCallbackSet = true
        try {
            cm.registerTorchCallback(object : CameraManager.TorchCallback() {
                override fun onTorchModeChanged(cameraId: String, enabled: Boolean) {
                    torchOn = enabled
                }
            }, android.os.Handler(android.os.Looper.getMainLooper()))
        } catch (e: Exception) {}
    }

    fun flashlight(ctx: Context, on: Boolean?): String {
        val cm = ctx.getSystemService(CameraManager::class.java)
            ?: return "টর্চটা এই মুহূর্তে পাচ্ছি না, আরেকবার বলো তো।"
        syncTorch(ctx, cm)
        val want = on ?: !torchOn
        val ids = try {
            cm.cameraIdList.filter {
                cm.getCameraCharacteristics(it)
                    .get(android.hardware.camera2.CameraCharacteristics.FLASH_INFO_AVAILABLE) == true
            }
        } catch (e: Exception) { emptyList() }
        if (ids.isEmpty()) return "এই ফোনে টর্চ পেলাম না।"
        var lastErr: Exception? = null
        for (id in ids) {
            try {
                cm.setTorchMode(id, want)
                torchOn = want
                return if (want) "টর্চ জ্বালিয়ে দিলাম।" else "টর্চ বন্ধ করে দিলাম।"
            } catch (e: Exception) { lastErr = e }
        }
        // ক্যামেরা অন্য অ্যাপে ব্যস্ত থাকলে একবার ছোট বিরতি দিয়ে আবার চেষ্টা
        try {
            Thread.sleep(400)
            cm.setTorchMode(ids[0], want); torchOn = want
            return if (want) "টর্চ জ্বালিয়ে দিলাম।" else "টর্চ বন্ধ করে দিলাম।"
        } catch (e: Exception) { lastErr = e }
        return "ক্যামেরাটা অন্য অ্যাপে ব্যস্ত আছে মনে হচ্ছে। ওটা বন্ধ করে আবার বললেই টর্চ জ্বালিয়ে দেবো।"
    }

    fun volume(ctx: Context, up: Boolean): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        am.adjustStreamVolume(AudioManager.STREAM_MUSIC,
            if (up) AudioManager.ADJUST_RAISE else AudioManager.ADJUST_LOWER,
            AudioManager.FLAG_SHOW_UI)
        return if (up) "শব্দ বাড়িয়ে দিলাম।" else "শব্দ কমিয়ে দিলাম।"
    }

    fun brightness(ctx: Context, up: Boolean): String {
        if (!Settings.System.canWrite(ctx)) {
            // সরাসরি সঠিক পেজ খুলে দিই — খুঁজতে হবে না
            try {
                ctx.startActivity(Intent(
                    Settings.ACTION_MANAGE_WRITE_SETTINGS,
                    android.net.Uri.parse("package:${ctx.packageName}"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            } catch (e: Exception) {}
            return "আলো বদলানোর অনুমতির পেজটা খুলে দিলাম। ‘Allow modifying system settings’ চালু করে আবার বলো।"
        }
        return try {
            val cur = Settings.System.getInt(ctx.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS, 128)
            val next = (cur + if (up) 60 else -60).coerceIn(10, 255)
            Settings.System.putInt(ctx.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS_MODE,
                Settings.System.SCREEN_BRIGHTNESS_MODE_MANUAL)
            val ok = Settings.System.putInt(ctx.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS, next)
            val now = Settings.System.getInt(ctx.contentResolver,
                Settings.System.SCREEN_BRIGHTNESS, -1)
            if (ok && now == next)
                (if (up) "স্ক্রিনের আলো বাড়িয়ে দিলাম।" else "স্ক্রিনের আলো কমিয়ে দিলাম।")
            else "আলো বদলাতে পারলাম না। অ্যাপে ‘আলো বদলানো’ অনুমতিটা চালু আছে কিনা দেখো।"
        } catch (e: Exception) { "আলো বদলাতে পারলাম না।" }
    }

    private val appAliases = mapOf(
            "whatsapp" to "com.whatsapp", "হোয়াটসঅ্যাপ" to "com.whatsapp",
            "ওয়াটসঅ্যাপ" to "com.whatsapp", "হোয়াটস অ্যাপ" to "com.whatsapp",
            "messenger" to "com.facebook.orca", "মেসেঞ্জার" to "com.facebook.orca",
            "facebook" to "com.facebook.katana", "ফেসবুক" to "com.facebook.katana",
            "ফেইসবুক" to "com.facebook.katana", "fb" to "com.facebook.katana",
            "youtube" to "com.google.android.youtube", "ইউটিউব" to "com.google.android.youtube",
            "yt music" to "com.google.android.apps.youtube.music",
            "youtube music" to "com.google.android.apps.youtube.music",
            "ইউটিউব মিউজিক" to "com.google.android.apps.youtube.music",
            "গান" to "com.google.android.apps.youtube.music",
            "মিউজিক" to "com.google.android.apps.youtube.music",
            "chrome" to "com.android.chrome", "ক্রোম" to "com.android.chrome",
            "instagram" to "com.instagram.android", "ইনস্টাগ্রাম" to "com.instagram.android",
            "ইন্সটাগ্রাম" to "com.instagram.android",
            "bkash" to "com.bKash.customerapp", "বিকাশ" to "com.bKash.customerapp",
            "nagad" to "com.konasl.nagad", "নগদ" to "com.konasl.nagad",
            "rocket" to "com.dbbl.mbs.apps.main", "রকেট" to "com.dbbl.mbs.apps.main",
            "gmail" to "com.google.android.gm", "জিমেইল" to "com.google.android.gm",
            "maps" to "com.google.android.apps.maps", "ম্যাপ" to "com.google.android.apps.maps",
            "telegram" to "org.telegram.messenger", "টেলিগ্রাম" to "org.telegram.messenger",
            "imo" to "com.imo.android.imoim", "ইমো" to "com.imo.android.imoim",
            "tiktok" to "com.zhiliaoapp.musically", "টিকটক" to "com.zhiliaoapp.musically",
            "spotify" to "com.spotify.music", "স্পটিফাই" to "com.spotify.music",
            "settings" to "com.android.settings", "সেটিংস" to "com.android.settings",
            "gallery" to "com.google.android.apps.photos", "গ্যালারি" to "com.google.android.apps.photos",
            "photos" to "com.google.android.apps.photos", "ছবির অ্যালবাম" to "com.google.android.apps.photos",
            "calculator" to "com.google.android.calculator", "ক্যালকুলেটর" to "com.google.android.calculator",
            "clock" to "com.google.android.deskclock", "ঘড়ি" to "com.google.android.deskclock",
            "play store" to "com.android.vending", "প্লে স্টোর" to "com.android.vending",
            "camera" to "com.google.android.GoogleCamera", "ক্যামেরা" to "com.google.android.GoogleCamera",
            "files" to "com.google.android.apps.nbu.files", "ফাইল" to "com.google.android.apps.nbu.files",
            "drive" to "com.google.android.apps.docs", "ড্রাইভ" to "com.google.android.apps.docs",
            "daraz" to "com.daraz.android", "দারাজ" to "com.daraz.android",
            "pathao" to "com.pathao.user", "পাঠাও" to "com.pathao.user",
            "uber" to "com.ubercab", "উবার" to "com.ubercab",
            "clash of clans" to "com.supercell.clashofclans",
            "ক্ল্যাশ অফ ক্ল্যানস" to "com.supercell.clashofclans",
            "free fire" to "com.dts.freefireth", "ফ্রি ফায়ার" to "com.dts.freefireth",
            "pubg" to "com.tencent.ig", "পাবজি" to "com.tencent.ig",
            "vpn" to "com.fast.free.unblock.secure.vpn",
            "সুপার ভিপিএন" to "com.fast.free.unblock.secure.vpn",
            "upay" to "bd.com.upay.customer", "উপায়" to "bd.com.upay.customer",
            "foodpanda" to "com.global.foodpanda.android", "ফুডপান্ডা" to "com.global.foodpanda.android",
            "chaldal" to "com.chaldal.poached", "চালডাল" to "com.chaldal.poached",
            "rokomari" to "com.rokomari", "রকমারি" to "com.rokomari",
            "binance" to "com.binance.dev", "বাইনান্স" to "com.binance.dev",
            "whatsapp business" to "com.whatsapp.w4b",
            "হোয়াটসঅ্যাপ বিজনেস" to "com.whatsapp.w4b",
            "viber" to "com.viber.voip", "ভাইবার" to "com.viber.voip",
            "snapchat" to "com.snapchat.android", "স্ন্যাপচ্যাট" to "com.snapchat.android",
            "twitter" to "com.twitter.android", "টুইটার" to "com.twitter.android",
            "x" to "com.twitter.android",
            "netflix" to "com.netflix.mediaclient", "নেটফ্লিক্স" to "com.netflix.mediaclient",
            "zoom" to "us.zoom.videomeetings", "জুম" to "us.zoom.videomeetings",
            "calendar" to "com.google.android.calendar", "ক্যালেন্ডার" to "com.google.android.calendar",
            "contacts" to "com.google.android.contacts", "কন্টাক্ট" to "com.google.android.contacts",
            "phone" to "com.google.android.dialer", "ডায়ালার" to "com.google.android.dialer",
            "messages" to "com.google.android.apps.messaging", "মেসেজ অ্যাপ" to "com.google.android.apps.messaging",
            "keep notes" to "com.google.android.keep", "নোটস" to "com.google.android.keep",
            "translate" to "com.google.android.apps.translate", "অনুবাদক" to "com.google.android.apps.translate",
            "vlc" to "org.videolan.vlc", "ভিএলসি" to "org.videolan.vlc",
            "mx player" to "com.mxtech.videoplayer.ad", "এমএক্স প্লেয়ার" to "com.mxtech.videoplayer.ad",
            "shareit" to "com.lenovo.anyshare.gps", "শেয়ারইট" to "com.lenovo.anyshare.gps",
            "ludo" to "com.ludo.king", "লুডু" to "com.ludo.king",
            "candy crush" to "com.king.candycrushsaga", "ক্যান্ডি ক্রাশ" to "com.king.candycrushsaga",
            "efootball" to "jp.konami.pesam", "ইফুটবল" to "jp.konami.pesam",
            "roblox" to "com.roblox.client", "রবলক্স" to "com.roblox.client",
            "minecraft" to "com.mojang.minecraftpe", "মাইনক্রাফট" to "com.mojang.minecraftpe",
            "google pay" to "com.google.android.apps.walletnfcrel",
            "ট্রাস্ট ব্যাংক" to "com.trustbank.mobilebanking",
            "dbbl" to "com.dbbl.mbs.apps.main", "ডিবিবিএল" to "com.dbbl.mbs.apps.main",
            "grameenphone" to "com.grameenphone.mygp", "মাইজিপি" to "com.grameenphone.mygp",
            "robi" to "com.robi.myr", "মাই রবি" to "com.robi.myr",
            "banglalink" to "com.arena.banglalinkmela.app", "বাংলালিংক" to "com.arena.banglalinkmela.app",
            "teletalk" to "com.teletalk.myapp", "টেলিটক" to "com.teletalk.myapp"
        )

    // v2.3: সব ইনস্টল করা অ্যাপের নাম মনে রাখি (cache) — নাম বললেই
    // চিনবে, বাংলা উচ্চারণ/ইংরেজি label/প্যাকেজ নাম সব দিক থেকে মিলিয়ে
    @Volatile private var appCache: List<Pair<String,String>>? = null
    @Volatile private var appCacheAt = 0L
    /** সব ইনস্টল করা অ্যাপ index করে রাখে (শুরুতে ডাকলে প্রথম নির্দেশ দ্রুত)। */
    fun indexApps(ctx: Context): Int = installedApps(ctx).size
    private fun installedApps(ctx: Context): List<Pair<String,String>> {
        val now = System.currentTimeMillis()
        appCache?.let { if (now - appCacheAt < 10*60*1000) return it }
        val pm = ctx.packageManager
        val main = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = try { pm.queryIntentActivities(main,
            android.content.pm.PackageManager.MATCH_ALL) }
            catch (e: Exception) { pm.queryIntentActivities(main, 0) }
        val list = apps.map {
            it.loadLabel(pm).toString() to it.activityInfo.packageName
        }.distinctBy { it.second }
        appCache = list; appCacheAt = now
        return list
    }

    /** বাংলা শব্দের ধ্বনি-কাঠামো (ব্যঞ্জন) — "ফেসবুক"~facebook মেলাতে। */
    private fun phonetic(s: String): String {
        val map = mapOf('ক' to "k",'খ' to "k",'গ' to "g",'ঘ' to "g",'ঙ' to "n",
            'চ' to "c",'ছ' to "c",'জ' to "j",'ঝ' to "j",'ঞ' to "n",
            'ট' to "t",'ঠ' to "t",'ড' to "d",'ঢ' to "d",'ণ' to "n",
            'ত' to "t",'থ' to "t",'দ' to "d",'ধ' to "d",'ন' to "n",
            'প' to "p",'ফ' to "f",'ব' to "b",'ভ' to "v",'ম' to "m",
            'য' to "j",'র' to "r",'ল' to "l",'শ' to "s",'ষ' to "s",
            'স' to "s",'হ' to "h")
        val sb = StringBuilder()
        for (c in s.lowercase()) {
            when {
                map.containsKey(c) -> sb.append(map[c])
                c in 'a'..'z' && c !in "aeiou" -> sb.append(
                    when(c){'c'->"k";'q'->"k";'x'->"ks";'z'->"j";else->c.toString()})
                c in '0'..'9' -> sb.append(c)
            }
        }
        return sb.toString()
    }

    /** সব ইনস্টল করা অ্যাপে সেরা মিল খোঁজে; score>=50 হলে (label,pkg)। */
    private fun findInstalledApp(ctx: Context, query: String,
                                 minScore: Int = 50): Pair<String,String>? {
        val q = Fuzzy.normalize(query)
        if (q.isBlank()) return null
        val pq = phonetic(q)
        var best: Pair<String,String>? = null; var bestScore = 0
        for ((label, pkg) in installedApps(ctx)) {
            val nl = Fuzzy.normalize(label)
            var score = 0
            when {
                nl == q -> score = 100
                nl.contains(q) && q.length >= 2 -> score = 85
                q.contains(nl) && nl.length >= 2 -> score = 80
                pkg.lowercase().contains(q.replace(" ","")) && q.length >= 3 -> score = 62
                else -> {
                    val d = Fuzzy.levenshtein(nl, q)
                    val tol = if (nl.length >= 6) 2 else 1
                    if (d <= tol) score = 72 - d*10
                    val pl = phonetic(nl)
                    if (pq.length >= 3 && pl.isNotEmpty()) {
                        val pd = Fuzzy.levenshtein(pl, pq)
                        val ps = when {
                            pl == pq -> 78
                            pl.contains(pq) || pq.contains(pl) -> 70
                            pd <= 1 -> 66
                            pd <= 2 && pq.length >= 5 -> 56
                            else -> 0 }
                        if (ps > score) score = ps
                    }
                    val qWords = q.split(" ").filter { it.length >= 3 }
                    val lWords = nl.split(" ")
                    if (qWords.isNotEmpty() && qWords.all { qw ->
                            lWords.any { lw -> lw.startsWith(qw) ||
                                Fuzzy.levenshtein(lw, qw) <= 1 } } && score < 65)
                        score = 65
                }
            }
            // Morphe/modded variant থাকলে original-এর আগে সেটাই
            if (score >= 50 && listOf("morphe","revanced","vanced","modded","premium")
                    .any { nl.contains(it) || pkg.lowercase().contains(it) })
                score += 30
            if (score > bestScore) { bestScore = score; best = label to pkg }
        }
        return if (bestScore >= minScore) best else null
    }

    /** v2.2: শুধু অ্যাপের নাম বললে ("ফেসবুক") খোলে; না মিললে null। */
    fun openAppByNameOnly(ctx: Context, spoken: String): String? {
        var q = Fuzzy.normalize(spoken)
        for (w in listOf("আয়েশা", "ayesha", "প্লিজ", "please", "তো", "একটু",
            "অ্যাপটা", "অ্যাপ", "app"))
            q = q.replace(" $w ", " ").removePrefix("$w ").removeSuffix(" $w")
        q = q.replace(Regex("\\s+"), " ").trim()
        if (q.isBlank()) return null
        // v2.7: সাধারণ কথা/প্রশ্নের শব্দ অ্যাপ নয় — অতিরিক্ত শুনে
        // ভুল অ্যাপ খোলা বন্ধ। শুধু চেনা নামেই খুলবে।
        val notApp = setOf("আজকে", "আজ", "কাল", "কি", "কী", "কেন",
            "কবে", "কোথায়", "কেমন", "কত", "বার", "তারিখ", "সময়",
            "গান", "কথা", "ভালো", "খারাপ", "হুম", "আচ্ছা", "ঠিক",
            "আছে", "হবে", "করো", "বলো", "শোনো", "দেখো", "যাও")
        if (q.split(" ").any { it in notApp }) return null
        val found = appAliases[q]?.let { q to it }
            ?: findInstalledApp(ctx, q, minScore = 78)
            ?: return null
        val pkg = found.second
        if (ctx.packageManager.getLaunchIntentForPackage(pkg) == null)
            return null
        return if (launchPackage(ctx, pkg, found.first)) "${found.first} খুলে দিলাম।"
        else launchFailText(q)
    }

    private fun launchFailText(label: String) =
        "‘$label’ সরাসরি খুলতে পারলাম না — উপরে notification এসেছে, " +
        "ওখানে চাপ দিলেই খুলবে। একবার ‘অন্য অ্যাপের উপরে ভাসা’ অনুমতি " +
        "দিয়ে রাখলে এরপর থেকে সরাসরি খুলবে।"

    /** নাম ধরে যেকোনো ইনস্টল করা অ্যাপ খোলে (বাংলা/ইংরেজি/fuzzy)। */
    fun openApp(ctx: Context, spoken: String): String? {
        val lower = Fuzzy.normalize(spoken)
        // নির্দেশের শব্দ বাদ দিয়ে শুধু অ্যাপের নামটা নিই
        var query = lower
        for (w in listOf("খুলে দাও", "খোলো", "খুলো", "খুল", "ওপেন করো", "ওপেন",
            "open", "চালু করো", "চালু", "অ্যাপটা", "অ্যাপ", "app", "যাও", "দাও",
            "করো", "please", "প্লিজ", "আয়েশা", "ayesha"))
            query = query.replace(w, " ")
        query = query.replace(Regex("\\s+"), " ").trim()
        if (query.isBlank()) return null
        val pm = ctx.packageManager
        // v2.5: নিজে সেট করা অ্যাপ থাকলে সেটাই (YouTube/গান)
        if (query.contains("youtube") || query.contains("ইউটিউব")) {
            val role = if (query.contains("music") ||
                query.contains("মিউজিক")) "music" else "youtube"
            preferredApp(ctx, role)?.let { (label, pkg) ->
                return if (launchPackage(ctx, pkg, label))
                    "$label খুলে দিলাম।" else launchFailText(label) }
        }
        // ১) জানা নাম -> প্যাকেজ (ইনস্টল থাকলে)
        // গান/মিউজিক বললে YT Music (Morphe থাকলে সেটাই)
        if (query in setOf("গান", "মিউজিক", "music", "গানের অ্যাপ", "মিউজিক অ্যাপ")) {
            findInstalledApp(ctx, "yt music")?.let { (label, pkg) ->
                return if (launchPackage(ctx, pkg, label))
                    "$label খুলে দিলাম।" else launchFailText(label) }
            findInstalledApp(ctx, "youtube music")?.let { (label, pkg) ->
                return if (launchPackage(ctx, pkg, label))
                    "$label খুলে দিলাম।" else launchFailText(label) }
        }
        for ((name, pkg) in appAliases) {
            if (lower.contains(name) || query == name) {
                // Morphe/modded variant ইনস্টল থাকলে original নয়, সেটাই
                findInstalledApp(ctx, name)?.let { (label, vpkg) ->
                    if (vpkg != pkg && listOf("morphe","revanced","vanced","modded")
                            .any { label.lowercase().contains(it) ||
                                   vpkg.lowercase().contains(it) })
                        return if (launchPackage(ctx, vpkg, label))
                            "$label খুলে দিলাম।" else launchFailText(label)
                }
                if (pm.getLaunchIntentForPackage(pkg) != null) {
                    // v2.2: খুলেছে যাচাই করেই "খুলে দিলাম" বলি
                    return if (launchPackage(ctx, pkg, name))
                        "$name খুলে দিলাম।" else launchFailText(name)
                }
                // ইনস্টল না থাকলে fuzzy-তে যাই, "পারি না" বলি না
                break
            }
        }
        // ২) সব ইনস্টল করা অ্যাপের নামের সাথে মিল (বাংলা ধ্বনিসহ)
        findInstalledApp(ctx, query)?.let { (label, pkg) ->
            return if (launchPackage(ctx, pkg, label))
                "$label খুলে দিলাম।" else launchFailText(label)
        }
        // v2.7: ভুল শুনে/অতিরিক্ত শুনে Play Store-এ নিয়ে যাওয়া
        // একদম বন্ধ। অ্যাপ না পেলে ছোট করে বলি, কোথাও যাই না।
        // Play Store শুধু স্পষ্ট "ইনস্টল করো" বললেই (openPlayStore)।
        return "‘$query’ নামে কোনো অ্যাপ ফোনে পেলাম না।"
    }

    /** স্পষ্ট ইনস্টল/ডাউনলোড বললেই কেবল Play Store খোলে। */
    fun openPlayStore(ctx: Context, query: String): String {
        val store = Intent(Intent.ACTION_VIEW,
            Uri.parse("market://search?q=" + Uri.encode(query)))
        if (launch(ctx, store, "Play Store"))
            return "Play Store-এ ‘$query’ খুঁজে দিলাম।"
        val web = Intent(Intent.ACTION_VIEW, Uri.parse(
            "https://play.google.com/store/search?q=" + Uri.encode(query)))
        launch(ctx, web, "Play Store")
        return "Play Store-এ ‘$query’ খুঁজে দিলাম।"
    }

    /**
     * v2.2 launch যাচাই: background (ভয়েস সার্ভিস) থেকে startActivity
     * Android-এর BAL নিয়মে নীরবে আটকাতে পারে — exception ছোড়ে না।
     * আগে তবু true ফিরত, আয়েশা "খুলে দিলাম" বলত কিন্তু খুলত না।
     * এখন সব background launch LaunchActivity trampoline দিয়ে যায়;
     * সেটা সত্যিই খুললে ack টোকেন লেখে, আমরা অপেক্ষা করে যাচাই করি।
     * যাচাই না হলে full-screen notification fallback + false ফেরত —
     * ডাকনেওয়ালা তখন সৎ বার্তা দেয়, মিথ্যা "করছি" নয়।
     * সামনে Activity থাকলে (টেক্সট পথ) সরাসরি খোলে, যাচাই লাগে না।
     */
    fun launch(ctx: Context, intent: Intent, label: String): Boolean {
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        if (ctx is android.app.Activity) {
            return try { ctx.startActivity(intent); true }
            catch (e: Exception) { false }
        }
        val onMain = android.os.Looper.myLooper() ==
            android.os.Looper.getMainLooper()
        val token = "launch-" + System.currentTimeMillis() + "-" +
            (Math.random() * 100000).toInt()
        Prefs.setLaunchAck(ctx, "")
        fun trampIntent() = Intent(ctx, LaunchActivity::class.java)
            .putExtra("target_uri", intent.toUri(Intent.URI_INTENT_SCHEME))
            .putExtra("ack_token", token)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        fun waitAck(ms: Long): Boolean {
            if (onMain) return true  // main thread আটকাই না
            val deadline = System.currentTimeMillis() + ms
            while (System.currentTimeMillis() < deadline) {
                if (Prefs.launchAck(ctx) == token) return true
                try { Thread.sleep(50) } catch (e: Exception) { break }
            }
            return Prefs.launchAck(ctx) == token
        }
        val overlayOk = try { Settings.canDrawOverlays(ctx) }
            catch (e: Exception) { false }
        // ১) overlay/accessibility ছাড় থাকলে trampoline সরাসরি সামনে
        if (overlayOk || AyeshaAccessibilityService.instance != null) {
            val contexts = listOfNotNull(
                AyeshaAccessibilityService.instance, ctx)
            for (c in contexts) {
                try { c.startActivity(trampIntent()); break }
                catch (e: Exception) {}
            }
            if (waitAck(1200)) return true
        }
        // ২) PendingIntent BAL opt-in (Android 14+)
        try {
            val pi = PendingIntent.getActivity(ctx,
                (System.currentTimeMillis() % 100000).toInt(), trampIntent(),
                PendingIntent.FLAG_IMMUTABLE or
                    PendingIntent.FLAG_UPDATE_CURRENT)
            if (Build.VERSION.SDK_INT >= 34) {
                val opts = ActivityOptions.makeBasic()
                opts.setPendingIntentBackgroundActivityStartMode(
                    ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED)
                opts.setPendingIntentCreatorBackgroundActivityStartMode(
                    ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED)
                pi.send(ctx, 0, null, null, null, null, opts.toBundle())
            } else pi.send()
            if (waitAck(1200)) return true
        } catch (e: Exception) {}
        // ৩) শেষ উপায়: full-screen notification — ট্যাপে খুলবে।
        //    এটা "খুলে দিলাম" নয়, তাই false ফেরত দিই।
        try {
            val nm = ctx.getSystemService(NotificationManager::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                nm.createNotificationChannel(NotificationChannel(
                    "ayesha_launch", "আয়েশা অ্যাপ খুলছে",
                    NotificationManager.IMPORTANCE_HIGH))
            }
            val pi = PendingIntent.getActivity(ctx,
                (System.currentTimeMillis() % 100000).toInt(), trampIntent(),
                PendingIntent.FLAG_IMMUTABLE or
                    PendingIntent.FLAG_UPDATE_CURRENT)
            val notif = Notification.Builder(ctx, "ayesha_launch")
                .setContentTitle("আয়েশা: $label খুলছি")
                .setContentText("সরাসরি খুলল না — এখানে চাপ দিলেই খুলবে")
                .setSmallIcon(R.mipmap.ic_launcher)
                .setCategory(Notification.CATEGORY_CALL)
                .setVisibility(Notification.VISIBILITY_PUBLIC)
                .setContentIntent(pi)
                .setFullScreenIntent(pi, true)
                .setAutoCancel(true)
                .build()
            nm.notify(2002, notif)
            if (!overlayOk) Prefs.setVoiceStatus(ctx,
                "💡 সরাসরি খুলতে একবার 'অন্য অ্যাপের উপরে ভাসা' অনুমতি দাও — তাহলে notification লাগবে না")
        } catch (e: Exception) {}
        return false
    }

    fun launchPackage(ctx: Context, pkg: String, label: String): Boolean {
        val intent = ctx.packageManager.getLaunchIntentForPackage(pkg)
            ?: return false
        return launch(ctx, intent, label)
    }

    fun findContactNumber(ctx: Context, name: String): String? {
        return try {
            val cursor = ctx.contentResolver.query(
                ContactsContract.CommonDataKinds.Phone.CONTENT_URI,
                arrayOf(ContactsContract.CommonDataKinds.Phone.NUMBER,
                    ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME),
                ContactsContract.CommonDataKinds.Phone.DISPLAY_NAME + " LIKE ?",
                arrayOf("%$name%"), null)
            cursor?.use {
                if (it.moveToFirst()) return it.getString(0)
            }
            null
        } catch (e: SecurityException) { null }
    }

    fun call(ctx: Context, target: String): String {
        val digits = target.filter { it.isDigit() || it == '+' }
        val number = if (digits.length >= 6) digits else findContactNumber(ctx, target)
        if (number.isNullOrBlank())
            return "‘$target’ এর নম্বর খুঁজে পেলাম না। নম্বরটা বলো, কল করে দিচ্ছি।"
        return try {
            val intent = Intent(Intent.ACTION_CALL, Uri.parse("tel:$number"))
            if (launch(ctx, intent, "কল")) "$target কে কল করছি।"
            else launchFailText("কল")
        } catch (e: SecurityException) {
            val intent = Intent(Intent.ACTION_DIAL, Uri.parse("tel:$number"))
            if (launch(ctx, intent, "কল"))
                "কলের অনুমতি নেই, নম্বরটা সাজিয়ে দিলাম — কল বাটন চাপলেই হবে।"
            else launchFailText("কল")
        }
    }

    fun sms(ctx: Context, target: String, message: String): String {
        val digits = target.filter { it.isDigit() || it == '+' }
        val number = if (digits.length >= 6) digits else findContactNumber(ctx, target)
        if (number.isNullOrBlank()) return "‘$target’ এর নম্বর পেলাম না, SMS পাঠাতে পারলাম না।"
        return try {
            val sm = if (Build.VERSION.SDK_INT >= 31)
                ctx.getSystemService(SmsManager::class.java)
            else @Suppress("DEPRECATION") SmsManager.getDefault()
            sm.sendTextMessage(number, null, message, null, null)
            "$target কে SMS পাঠিয়ে দিলাম: $message"
        } catch (e: Exception) {
            val intent = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$number"))
                .putExtra("sms_body", message)
            if (launch(ctx, intent, "SMS"))
                "SMS টা সাজিয়ে দিলাম, পাঠানোর বাটনটা চাপলেই যাবে।"
            else launchFailText("SMS")
        }
    }

    /** WhatsApp চ্যাট খুলে মেসেজ সাজিয়ে দেয়; accessibility চালু থাকলে পাঠিয়েও দেয়। */
    fun whatsapp(ctx: Context, target: String, message: String): String {
        var digits = target.filter { it.isDigit() }
        if (digits.length < 6)
            digits = findContactNumber(ctx, target)?.filter { it.isDigit() } ?: ""
        // বাংলাদেশি নম্বর আন্তর্জাতিক রূপে: 01XXXXXXXXX -> 8801XXXXXXXXX
        if (digits.startsWith("01") && digits.length == 11) digits = "88$digits"
        if (digits.startsWith("880")) { /* ঠিক আছে */ }
        if (digits.length >= 10) {
            // নম্বর জানা: সরাসরি ওই চ্যাটেই ঢুকি, মেসেজ বসানো থাকে
            val url = "https://wa.me/$digits?text=" + Uri.encode(message)
            val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
                .setPackage("com.whatsapp")
            return try {
                if (!launch(ctx, intent, "WhatsApp"))
                    return launchFailText("WhatsApp")
                if (AyeshaAccessibilityService.instance != null && message.isNotBlank()) {
                    AyeshaAccessibilityService.pendingWhatsAppSend = true
                    "WhatsApp-এ $target এর চ্যাটে ঢুকে মেসেজটা পাঠিয়ে দিচ্ছি: $message"
                } else {
                    "WhatsApp-এ $target এর চ্যাট খুলে মেসেজটা সাজিয়ে দিলাম। " +
                    "পাঠানোর বাটনটা চাপলেই যাবে। নিজে পাঠিয়ে দিতে চাইলে " +
                    "‘আয়েশা হাত’ (Accessibility) চালু করে দাও।"
                }
            } catch (e: Exception) { "WhatsApp খুলতে পারলাম না।" }
        }
        // নম্বর জানা নেই: WhatsApp খুলে নাম খুঁজে ওই চ্যাটে ঢুকে লিখে পাঠাই
        if (!launchPackage(ctx, "com.whatsapp", "WhatsApp"))
            return launchFailText("WhatsApp")
        if (AyeshaAccessibilityService.instance != null && message.isNotBlank()) {
            AyeshaAccessibilityService.queueMessage("com.whatsapp", target, message)
            return "WhatsApp খুলে $target এর চ্যাট খুঁজে মেসেজটা লিখে পাঠিয়ে দিচ্ছি: $message"
        }
        return "WhatsApp খুলে দিলাম। $target এর চ্যাটে নিজে ঢুকে লিখে পাঠিয়ে দিতে " +
            "একবার ‘আয়েশা হাত’ (Accessibility) চালু করে দাও — তারপর থেকে " +
            "নাম বললেই ঢুকে লিখে পাঠিয়ে দেবো।"
    }

    /**
     * যেকোনো মেসেজ অ্যাপে (WhatsApp/Facebook/Messenger/Instagram/Telegram/imo)
     * ঢুকে, নামের চ্যাট খুলে, মেসেজ লিখে পাঠায়। "আয়েশা হাত" চালু থাকলে
     * নিজে পাঠায়; না থাকলে অ্যাপ খুলে সাজিয়ে দেয় আর অনুমতির পেজ দেখায়।
     */
    fun messageApp(ctx: Context, appName: String, pkg: String,
                   target: String, message: String): String {
        if (pkg == "com.whatsapp") return whatsapp(ctx, target, message)
        if (ctx.packageManager.getLaunchIntentForPackage(pkg) == null)
            return "$appName অ্যাপটা ফোনে নেই। ইনস্টল করতে চাইলে বলো ‘$appName ইনস্টল করো’।"
        if (!launchPackage(ctx, pkg, appName))
            return launchFailText(appName)
        if (AyeshaAccessibilityService.instance != null && message.isNotBlank()) {
            AyeshaAccessibilityService.queueMessage(pkg, target, message)
            return "$appName খুলে $target এর চ্যাটে মেসেজটা লিখে পাঠিয়ে দিচ্ছি: $message"
        }
        return "$appName খুলে দিলাম। নিজে লিখে পাঠিয়ে দিতে একবার ‘আয়েশা হাত’ " +
            "(Accessibility) চালু করে দাও — তারপর থেকে বললেই ঢুকে লিখে পাঠিয়ে দেবো।"
    }

    fun search(ctx: Context, query: String, youtube: Boolean): String {
        val url = if (youtube)
            "https://www.youtube.com/results?search_query=" + Uri.encode(query)
        else "https://www.google.com/search?q=" + Uri.encode(query)
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        return try {
            if (!launch(ctx, intent, "খোঁজা")) launchFailText("খোঁজা")
            else if (youtube) "ইউটিউবে ‘$query’ খুঁজে দিলাম।"
            else "গুগলে ‘$query’ খুঁজে দিলাম।"
        } catch (e: Exception) { "খুঁজতে পারলাম না।" }
    }

    /** v2.5: গান সত্যিই বাজানো — আগে শুধু search পেজ খুলত, play হতো না।
     *  ১) প্রথম ফলাফলের videoId বের করে watch deep-link সরাসরি
     *     Morphe/YT Music Morphe-এ খুলি (খুললেই বাজে)।
     *  ২) id না পেলে search খুলে accessibility দিয়ে প্রথম ফলাফলে ট্যাপ।
     *  ৩) তারপর media-session play + isMusicActive যাচাই; না বাজলে
     *     আবার play ট্যাপ/media key, তাও না হলে সৎভাবে জানাই। */
    /** v2.5: আরাফাত নিজে সেট করা অ্যাপ (YouTube/গান হিসেবে কোনটা)। */
    fun preferredApp(ctx: Context, role: String): Pair<String, String>? {
        val pkg = Prefs.appFor(ctx, role)
        if (pkg.isBlank()) return null
        val label = installedApps(ctx).firstOrNull { it.second == pkg }?.first
            ?: return null
        return label to pkg
    }

    /** সেট করার প্রার্থী অ্যাপগুলো (YouTube/Music জাতীয় ইনস্টল করা)। */
    fun appCandidates(ctx: Context, role: String): List<Pair<String, String>> {
        val keys = if (role == "music")
            listOf("music", "morphe", "spotify", "youtube")
        else listOf("youtube", "morphe", "vanced")
        return installedApps(ctx).filter { (label, pkg) ->
            keys.any { label.lowercase().contains(it) ||
                pkg.lowercase().contains(it) }
        }.sortedByDescending { (label, _) ->
            if (label.lowercase().contains("morphe")) 1 else 0 }
    }

    fun playSong(ctx: Context, query: String, appHint: String): String {
        val q = query.trim()
        if (q.isBlank()) return "কোন গানটা চালাবো বলো তো।"
        // v2.5: সবসময় YT Music নয় — নাম বললে সেই modded অ্যাপ,
        // শুধু "গান চালাও" বললে YouTube Morphe আগে, তারপর YT Music Morphe
        val explicitMusic = appHint.contains("yt music") ||
            appHint.contains("youtube music") || appHint.contains("ইউটিউব মিউজিক")
        val music = explicitMusic
        val target = when {
            explicitMusic -> preferredApp(ctx, "music")
                ?: findInstalledApp(ctx, "yt music")
                ?: findInstalledApp(ctx, "youtube music")
            appHint.contains("spotify") || appHint.contains("স্পটিফাই") ->
                findInstalledApp(ctx, "spotify")
            // নাম করে YouTube বললে নিজে সেট করা YouTube অ্যাপটাই
            appHint.contains("youtube") || appHint.contains("ইউটিউব") ->
                preferredApp(ctx, "youtube")
                    ?: findInstalledApp(ctx, "youtube")
            // শুধু "গান চালাও": নিজে সেট করা গানের অ্যাপ আগে,
            // না থাকলে YouTube Morphe, তারপর YT Music Morphe —
            // সবসময় YT Music নয়, modded যেটা আছে সেটাতেই বাজে
            else -> preferredApp(ctx, "music")
                ?: preferredApp(ctx, "youtube")
                ?: findInstalledApp(ctx, "youtube")
                ?: findInstalledApp(ctx, "yt music")
                ?: findInstalledApp(ctx, "youtube music")
        }
        val where = target?.first ?: if (music) "YT Music" else "YouTube"
        val videoId = resolveVideoId(q)
        val url = when {
            videoId != null && music ->
                "https://music.youtube.com/watch?v=$videoId"
            videoId != null -> "https://www.youtube.com/watch?v=$videoId"
            music -> "https://music.youtube.com/search?q=" + Uri.encode(q)
            else -> "https://www.youtube.com/results?search_query=" + Uri.encode(q)
        }
        val intent = Intent(Intent.ACTION_VIEW, Uri.parse(url))
        if (target != null) intent.setPackage(target.second)
        if (!launch(ctx, intent, where)) return launchFailText(where)
        // search পেজে গেলে প্রথম ফলাফলে নিজে ট্যাপ (আয়েশা হাত থাকলে)
        if (videoId == null && target != null)
            AyeshaAccessibilityService.queuePlay(target.second)
        verifyPlaying(ctx, where, q, target?.second)
        return "$where-এ ‘$q’ চালিয়ে দিলাম।"
    }

    /** প্রথম ফলাফলের videoId — key ছাড়া, search পেজ থেকেই। */
    private fun resolveVideoId(q: String): String? {
        val urls = listOf(
            "https://www.youtube.com/results?search_query=" +
                Uri.encode(q) + "&hl=en",
            "https://music.youtube.com/search?q=" + Uri.encode(q))
        for (u in urls) {
            try {
                val conn = java.net.URL(u).openConnection()
                    as java.net.HttpURLConnection
                conn.connectTimeout = 5000; conn.readTimeout = 6000
                conn.setRequestProperty("User-Agent",
                    "Mozilla/5.0 (Windows NT 10.0; Win64; x64)")
                conn.setRequestProperty("Accept-Language", "bn,en")
                conn.setRequestProperty("Cookie", "CONSENT=YES+1")
                val html = conn.inputStream.bufferedReader().use {
                    val sb = StringBuilder(); val buf = CharArray(16384)
                    while (sb.length < 2500000) {
                        val n = it.read(buf); if (n < 0) break
                        sb.append(buf, 0, n)
                        if (sb.contains("videoRenderer")) break
                    }; sb.toString() }
                conn.disconnect()
                Regex("\"videoRenderer\":[{]\"videoId\":\"([A-Za-z0-9_-]{11})\"")
                    .find(html)?.let { return it.groupValues[1] }
                Regex("\"videoId\":\"([A-Za-z0-9_-]{11})\"")
                    .find(html)?.let { return it.groupValues[1] }
            } catch (e: Exception) {}
        }
        return null
    }

    /** বাজছে কিনা যাচাই: না বাজলে media-session play, accessibility
     *  play ট্যাপ, media key — ধাপে ধাপে। শেষে সৎ খবর। */
    private fun verifyPlaying(ctx: Context, where: String, q: String,
                              pkg: String?) {
        Thread {
            val am = ctx.getSystemService(AudioManager::class.java)
            fun playing() = try { am?.isMusicActive == true }
                catch (e: Exception) { false }
            Thread.sleep(3500)
            if (playing()) return@Thread
            mediaSessionPlay(ctx, pkg)
            Thread.sleep(2000)
            if (playing()) return@Thread
            if (pkg != null) AyeshaAccessibilityService.queuePlay(pkg)
            Thread.sleep(2500)
            if (playing()) return@Thread
            try {
                am?.dispatchMediaKeyEvent(
                    KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_MEDIA_PLAY))
                am?.dispatchMediaKeyEvent(
                    KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_MEDIA_PLAY))
            } catch (e: Exception) {}
            Thread.sleep(2500)
            if (!playing()) VoiceService.instance?.speak(
                "$where-এ ‘$q’ খুলে দিয়েছি, কিন্তু বাজা শুরু হয়নি মনে হচ্ছে। " +
                "একবার ‘আয়েশা হাত’ চালু থাকলে আমি নিজে play চেপে দিতে পারবো।")
        }.start()
    }

    /** সক্রিয় media session-এ সরাসরি play (notification access থাকলে)। */
    private fun mediaSessionPlay(ctx: Context, pkg: String?) {
        try {
            val msm = ctx.getSystemService(
                android.media.session.MediaSessionManager::class.java) ?: return
            val listener = ComponentName(ctx, AyeshaNotificationListener::class.java)
            val sessions = msm.getActiveSessions(listener)
            val sorted = sessions.sortedByDescending {
                if (pkg != null && it.packageName == pkg) 1 else 0 }
            for (c in sorted) {
                try { c.transportControls.play() } catch (e: Exception) {}
            }
        } catch (e: Exception) {}
    }

    fun alarm(ctx: Context, hour: Int, minute: Int): String {
        val intent = Intent(AlarmClock.ACTION_SET_ALARM)
            .putExtra(AlarmClock.EXTRA_HOUR, hour)
            .putExtra(AlarmClock.EXTRA_MINUTES, minute)
            .putExtra(AlarmClock.EXTRA_MESSAGE, "আয়েশা")
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        return try {
            if (launch(ctx, intent, "অ্যালার্ম")) "অ্যালার্ম বসিয়ে দিলাম।"
            else launchFailText("অ্যালার্ম")
        } catch (e: Exception) { "অ্যালার্ম বসাতে পারলাম না।" }
    }

    fun camera(ctx: Context): String {
        return try {
            if (launch(ctx, Intent(MediaStore.ACTION_IMAGE_CAPTURE), "ক্যামেরা"))
                "ক্যামেরা খুলে দিলাম।" else launchFailText("ক্যামেরা")
        } catch (e: Exception) { "ক্যামেরা খুলতে পারলাম না।" }
    }

    fun lockPhone(ctx: Context): String {
        // ১) আয়েশা হাত (accessibility) থাকলে সেটাই সবচেয়ে নির্ভরযোগ্য
        val svc = AyeshaAccessibilityService.instance
        if (svc != null && svc.lockScreen()) return "ফোন লক করে দিলাম।"
        // ২) device admin থাকলে lockNow
        val dpm = ctx.getSystemService(DevicePolicyManager::class.java)
        val admin = ComponentName(ctx, AyeshaDeviceAdminReceiver::class.java)
        if (dpm.isAdminActive(admin)) {
            return try { dpm.lockNow(); "ফোন লক করে দিলাম।" }
            catch (e: Exception) { "লক করতে পারলাম না।" }
        }
        // ৩) কোনোটাই না থাকলে device admin চালুর পেজ খুলে দিই
        try {
            ctx.startActivity(Intent(
                DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN)
                .putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, admin)
                .putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION,
                    "তুমি ‘ফোন লক করো’ বললে আয়েশা ফোন লক করে দেবে।")
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {}
        return "লক করার অনুমতির পেজটা খুলে দিলাম। ‘Activate’ চেপে দিলেই এরপর থেকে ‘ফোন লক করো’ বললেই লক হবে। অথবা ‘আয়েশা হাত’ চালু থাকলেও লক হবে।"
    }

    fun volumeSet(ctx: Context, percent: Int): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
        am.setStreamVolume(AudioManager.STREAM_MUSIC,
            (max * percent.coerceIn(0, 100) / 100), AudioManager.FLAG_SHOW_UI)
        return "শব্দ $percent শতাংশ করে দিলাম।"
    }

    fun mute(ctx: Context, on: Boolean): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        am.adjustStreamVolume(AudioManager.STREAM_MUSIC,
            if (on) AudioManager.ADJUST_MUTE else AudioManager.ADJUST_UNMUTE,
            AudioManager.FLAG_SHOW_UI)
        return if (on) "শব্দ বন্ধ করে দিলাম।" else "শব্দ আবার চালু করে দিলাম।"
    }

    fun ringer(ctx: Context, mode: String): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        return try {
            am.ringerMode = when (mode) {
                "silent" -> AudioManager.RINGER_MODE_SILENT
                "vibrate" -> AudioManager.RINGER_MODE_VIBRATE
                else -> AudioManager.RINGER_MODE_NORMAL
            }
            when (mode) {
                "silent" -> "ফোন সাইলেন্ট করে দিলাম।"
                "vibrate" -> "ফোন ভাইব্রেশনে দিয়ে দিলাম।"
                else -> "রিংটোন আবার চালু করে দিলাম।"
            }
        } catch (e: Exception) {
            dnd(ctx, mode == "silent")
        }
    }

    /** Wi-Fi: Android 10+ থেকে অ্যাপ সরাসরি টগল করতে পারে না — আয়েশা নিজে
     *  সিস্টেম প্যানেলটা সামনে খুলে দেয়, এক ট্যাপেই হয়। */
    fun wifi(ctx: Context, on: Boolean?): String {
        val wm = ctx.applicationContext.getSystemService(WifiManager::class.java)
        val isOn = try { wm?.isWifiEnabled == true } catch (e: Exception) { false }
        if (on != null && on == isOn)
            return if (on) "ওয়াইফাই তো চালুই আছে।" else "ওয়াইফাই তো বন্ধই আছে।"
        return try {
            launch(ctx, Intent(Settings.Panel.ACTION_WIFI), "ওয়াইফাই")
            if (on == false) "ওয়াইফাই প্যানেলটা খুলে দিলাম, সুইচটা বন্ধ করলেই হয়ে যাবে।"
            else "ওয়াইফাই প্যানেলটা খুলে দিলাম, সুইচটা চালু করলেই হয়ে যাবে।"
        } catch (e: Exception) {
            try {
                launch(ctx, Intent(Settings.ACTION_WIFI_SETTINGS), "ওয়াইফাই")
                "ওয়াইফাইয়ের পেজটা খুলে দিলাম।"
            } catch (e2: Exception) { "ওয়াইফাই প্যানেলটা খুলতে পারলাম না।" }
        }
    }

    fun bluetooth(ctx: Context, on: Boolean?): String {
        val bm = ctx.getSystemService(BluetoothManager::class.java)
        val adapter: BluetoothAdapter? = bm?.adapter
        if (adapter == null) return "এই ফোনে ব্লুটুথ পেলাম না।"
        val isOn = try { adapter.isEnabled } catch (e: Exception) { false }
        if (on != null && on == isOn)
            return if (on) "ব্লুটুথ তো চালুই আছে।" else "ব্লুটুথ তো বন্ধই আছে।"
        return try {
            if (on == false) {
                // Android 13+ থেকে অ্যাপ ব্লুটুথ বন্ধ করতে পারে না — প্যানেল খুলে দিই
                launch(ctx, Intent(Settings.ACTION_BLUETOOTH_SETTINGS), "ব্লুটুথ")
                "ব্লুটুথের পেজটা খুলে দিলাম, সুইচটা বন্ধ করলেই হয়ে যাবে।"
            } else {
                launch(ctx, Intent(BluetoothAdapter.ACTION_REQUEST_ENABLE), "ব্লুটুথ")
                "ব্লুটুথ চালু করার বক্সটা এনে দিলাম, Allow চাপলেই চালু হয়ে যাবে।"
            }
        } catch (e: Exception) { "ব্লুটুথের পেজটা খুলতে পারলাম না।" }
    }

    fun dnd(ctx: Context, on: Boolean): String {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (nm != null && nm.isNotificationPolicyAccessGranted) {
            return try {
                nm.setInterruptionFilter(
                    if (on) NotificationManager.INTERRUPTION_FILTER_NONE
                    else NotificationManager.INTERRUPTION_FILTER_ALL)
                if (on) "বিরক্ত কোরো না মোড চালু করে দিলাম।"
                else "বিরক্ত কোরো না মোড বন্ধ করে দিলাম।"
            } catch (e: Exception) { "মোডটা বদলাতে পারলাম না।" }
        }
        return try {
            launch(ctx, Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS), "অনুমতি")
            "একবারের অনুমতির পেজটা খুলে দিলাম। আয়েশাকে চালু করে দিলেই এরপর থেকে মুখে বললেই আমি নিজে মোড বদলে দেবো।"
        } catch (e: Exception) { "অনুমতির পেজটা খুলতে পারলাম না।" }
    }

    /** এয়ারপ্লেন/হটস্পট: Android অ্যাপকে সরাসরি টগল করতে দেয় না —
     *  আয়েশা নিজে ঠিক পেজটা সামনে খুলে দেয়। */
    fun openSettingsPage(ctx: Context, action: String, done: String): String {
        return try {
            if (launch(ctx, Intent(action), "সেটিংস")) done
            else launchFailText("সেটিংসের পেজ")
        } catch (e: Exception) {
            try {
                if (launch(ctx, Intent(Settings.ACTION_SETTINGS), "সেটিংস"))
                    done else launchFailText("সেটিংসের পেজ")
            } catch (e2: Exception) { "পেজটা খুলতে পারলাম না।" }
        }
    }

    fun mediaKey(ctx: Context, action: String): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        val code = when (action) {
            "pause" -> KeyEvent.KEYCODE_MEDIA_PAUSE
            "next" -> KeyEvent.KEYCODE_MEDIA_NEXT
            "prev" -> KeyEvent.KEYCODE_MEDIA_PREVIOUS
            else -> KeyEvent.KEYCODE_MEDIA_PLAY
        }
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, code))
        am.dispatchMediaKeyEvent(KeyEvent(KeyEvent.ACTION_UP, code))
        return when (action) {
            "pause" -> "গান থামিয়ে দিলাম।"
            "next" -> "পরের গানটা চালিয়ে দিলাম।"
            "prev" -> "আগের গানটা চালিয়ে দিলাম।"
            else -> "গান চালিয়ে দিলাম।"
        }
    }


    fun timer(ctx: Context, minutes: Int): String {
        val intent = Intent(AlarmClock.ACTION_SET_TIMER)
            .putExtra(AlarmClock.EXTRA_LENGTH, minutes * 60)
            .putExtra(AlarmClock.EXTRA_MESSAGE, "আয়েশা")
            .putExtra(AlarmClock.EXTRA_SKIP_UI, true)
        return if (launch(ctx, intent, "টাইমার"))
            "$minutes মিনিটের টাইমার বসিয়ে দিলাম।"
        else "টাইমার বসাতে পারলাম না।"
    }

    fun openUrl(ctx: Context, url: String): String {
        val full = if (url.startsWith("http")) url else "https://$url"
        return if (launch(ctx, Intent(Intent.ACTION_VIEW, Uri.parse(full)), "ওয়েবসাইট"))
            "খুলে দিলাম: $full" else "ওয়েবসাইটটা খুলতে পারলাম না।"
    }

    fun navigate(ctx: Context, place: String): String {
        val intent = Intent(Intent.ACTION_VIEW,
            Uri.parse("google.navigation:q=" + Uri.encode(place)))
        return if (launch(ctx, intent, "ম্যাপ"))
            "‘$place’ যাওয়ার রাস্তা ম্যাপে খুলে দিলাম।"
        else search(ctx, place + " directions", false)
    }

    fun globalAction(ctx: Context, which: String): String {
        val svc = AyeshaAccessibilityService.instance
        if (svc == null) {
            launch(ctx, Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS), "আয়েশা হাত")
            return "একবারের অনুমতির পেজটা খুলে দিলাম। ‘আয়েশা হাত’ চালু করে দিলেই এরপর থেকে পেছনে যাওয়া, নোটিফিকেশন দেখা — সব মুখে বললেই করে দেবো।"
        }
        val ok = when (which) {
            "back" -> svc.goBack()
            "recents" -> svc.recents()
            "notifications" -> svc.notifications()
            "quick" -> svc.quickSettings()
            "power" -> svc.powerDialog()
            else -> svc.goHome()
        }
        return if (ok) when (which) {
            "back" -> "পেছনে গেলাম।"
            "recents" -> "সাম্প্রতিক অ্যাপগুলো দেখাচ্ছি।"
            "notifications" -> "নোটিফিকেশনগুলো নামিয়ে দিলাম।"
            "quick" -> "কুইক সেটিংস নামিয়ে দিলাম।"
            "power" -> "পাওয়ার মেনু এনে দিলাম।"
            else -> "হোম স্ক্রিনে নিয়ে গেলাম।"
        } else "কাজটা হলো না, আরেকবার বলো তো।"
    }

    fun goHome(ctx: Context): String {
        val svc = AyeshaAccessibilityService.instance
        return if (svc != null) { svc.goHome(); "হোম স্ক্রিনে নিয়ে গেলাম।" }
        else "হোমে যেতে ‘আয়েশা হাত’ চালু লাগবে।"
    }
}
