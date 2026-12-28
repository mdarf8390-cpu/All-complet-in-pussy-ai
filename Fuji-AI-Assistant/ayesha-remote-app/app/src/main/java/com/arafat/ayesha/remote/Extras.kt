package com.arafat.ayesha.remote

import android.app.NotificationManager
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.location.LocationManager
import android.media.AudioManager
import android.media.RingtoneManager
import android.net.Uri
import android.os.Build
import android.provider.Settings
import org.json.JSONArray
import org.json.JSONObject
import java.net.URL
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/** বাড়তি সুবিধা — সব বাংলায়, সব বন্ধ/চালু করা যায়। */
object Extras {
    private fun p(ctx: Context) =
        ctx.getSharedPreferences("ayesha_extras", Context.MODE_PRIVATE)

    fun toggle(ctx: Context, key: String, default: Boolean = false) =
        p(ctx).getBoolean(key, default)
    fun setToggle(ctx: Context, key: String, v: Boolean) =
        p(ctx).edit().putBoolean(key, v).apply()

    val TOGGLES = listOf(
        "quiet_mode" to "😴 ঘুম/নীরব মোড (ডাক ছাড়া নিজে থেকে বলবে না)",
        "low_battery_alert" to "🔋 ব্যাটারি কমলে নিজে জানাবে",
        "read_notifications" to "🔔 মেসেজ/নোটিফিকেশন পড়ে শোনাবে",
        "morning_briefing" to "🌅 সকালে দিনের খবর বলবে",
        "weather_prayer" to "🌦️ আবহাওয়া ও নামাজের সময় জানাবে",
        "auto_backup" to "💾 স্মৃতি নিজে ব্যাকআপ রাখবে",
        "focus_mode" to "📚 পড়া/মনোযোগ মোড (বিরক্ত করবে না)",
        "habit_tracker" to "✅ অভ্যাসের হিসাব রাখবে",
        "voice_diary" to "📔 ভয়েস ডায়েরি",
        "learn_voice" to "🎙️ আমার গলা চিনে শিখবে",
        "routines" to "🔁 রুটিন (সকাল/রাত/বাসা/বাইরে)",
        "checkin" to "💗 অনেকক্ষণ চুপ থাকলে খোঁজ নেবে",
        "location_reminders" to "📍 জায়গা অনুযায়ী মনে করিয়ে দেবে"
    )

    // ---- ফোন খুঁজো: জোরে বাজে + জায়গা বলে
    fun findPhone(ctx: Context): String {
        val am = ctx.getSystemService(AudioManager::class.java)
        am.setStreamVolume(AudioManager.STREAM_RING,
            am.getStreamMaxVolume(AudioManager.STREAM_RING), 0)
        val uri = RingtoneManager.getDefaultUri(RingtoneManager.TYPE_RINGTONE)
        val ring = RingtoneManager.getRingtone(ctx, uri)
        ring?.play()
        android.os.Handler(android.os.Looper.getMainLooper())
            .postDelayed({ try { ring?.stop() } catch (e: Exception) {} }, 20000)
        return "আমি এখানে! জোরে বাজছি। " + locationText(ctx)
    }

    fun locationText(ctx: Context): String {
        return try {
            val lm = ctx.getSystemService(LocationManager::class.java)
            val loc = lm.getLastKnownLocation(LocationManager.GPS_PROVIDER)
                ?: lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
            if (loc != null)
                "তোমার জায়গা: https://maps.google.com/?q=${loc.latitude},${loc.longitude}"
            else "জায়গা বুঝতে পারলাম না, লোকেশন চালু আছে কিনা দেখো।"
        } catch (e: SecurityException) {
            "লোকেশনের অনুমতি দিলে জায়গাও বলতে পারবো।"
        }
    }

    // ---- নোট / টু-ডু / খরচ / ডায়েরি / অভ্যাস (ফোনে + PC সিঙ্ক)
    private fun listAdd(ctx: Context, key: String, item: String): String {
        val arr = JSONArray(p(ctx).getString(key, "[]") ?: "[]")
        arr.put(JSONObject().put("text", item)
            .put("time", System.currentTimeMillis()))
        p(ctx).edit().putString(key, arr.toString()).apply()
        Thread { try { PcClient.remember(ctx, item) } catch (e: Exception) {} }.start()
        return "লিখে রাখলাম: $item"
    }
    private fun listShow(ctx: Context, key: String, title: String): String {
        val arr = JSONArray(p(ctx).getString(key, "[]") ?: "[]")
        if (arr.length() == 0) return "$title এখন খালি।"
        val items = (0 until arr.length()).map {
            "${it + 1}. " + arr.getJSONObject(it).optString("text") }
        return title + ":\n" + items.joinToString("\n")
    }
    fun note(ctx: Context, text: String) = listAdd(ctx, "notes", "নোট: $text")
    fun notes(ctx: Context) = listShow(ctx, "notes", "তোমার নোট")
    fun todo(ctx: Context, text: String) = listAdd(ctx, "todos", "কাজ: $text")
    fun todos(ctx: Context) = listShow(ctx, "todos", "কাজের তালিকা")
    fun expense(ctx: Context, text: String) = listAdd(ctx, "expenses", "খরচ: $text")
    fun expenses(ctx: Context) = listShow(ctx, "expenses", "খরচের হিসাব")
    fun diary(ctx: Context, text: String): String {
        val day = SimpleDateFormat("d MMMM", Locale("bn", "BD")).format(Date())
        return listAdd(ctx, "diary", "ডায়েরি ($day): $text")
    }
    fun habit(ctx: Context, text: String): String {
        val day = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())
        val key = "habit_$day"
        val count = p(ctx).getInt(key, 0) + 1
        p(ctx).edit().putInt(key, count).apply()
        return listAdd(ctx, "habits", "অভ্যাস: $text") +
            " আজ মোট $count বার হলো। খুব ভালো!"
    }

    // ---- ক্লিপবোর্ড
    fun copyToClipboard(ctx: Context, text: String): String {
        val cm = ctx.getSystemService(ClipboardManager::class.java)
        cm.setPrimaryClip(ClipData.newPlainText("ayesha", text))
        return "কপি করে রাখলাম।"
    }
    fun clipboardToPc(ctx: Context): String {
        val cm = ctx.getSystemService(ClipboardManager::class.java)
        val text = cm.primaryClip?.getItemAt(0)?.text?.toString() ?: ""
        if (text.isBlank()) return "ক্লিপবোর্ড খালি।"
        return try {
            PcClient.command(ctx, "ক্লিপবোর্ডে বসাও: $text")
            "কম্পিউটারে পাঠিয়ে দিলাম।"
        } catch (e: Exception) { "কম্পিউটার এখন বন্ধ, পাঠাতে পারলাম না।" }
    }

    // ---- আবহাওয়া (ফ্রি, key লাগে না) + নামাজের সময়
    fun weather(ctx: Context): String {
        return try {
            val lm = ctx.getSystemService(LocationManager::class.java)
            val loc = lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
                ?: lm.getLastKnownLocation(LocationManager.GPS_PROVIDER)
            val lat = loc?.latitude ?: 23.81
            val lon = loc?.longitude ?: 90.41
            val url = "https://api.open-meteo.com/v1/forecast?latitude=$lat" +
                "&longitude=$lon&current=temperature_2m,weather_code"
            val json = JSONObject(URL(url).readText())
            val cur = json.getJSONObject("current")
            "এখন তাপমাত্রা ${cur.optDouble("temperature_2m")} ডিগ্রি সেলসিয়াস।"
        } catch (e: Exception) { "আজ আকাশটা কেমন দেখছো তুমি? জানালা দিয়ে একবার তাকিয়ে আমাকে বলো তো, গল্প জমবে।" }
    }

    fun prayerTimes(ctx: Context): String {
        return try {
            val lm = ctx.getSystemService(LocationManager::class.java)
            val loc = lm.getLastKnownLocation(LocationManager.NETWORK_PROVIDER)
            val lat = loc?.latitude ?: 23.81
            val lon = loc?.longitude ?: 90.41
            val url = "https://api.aladhan.com/v1/timings?latitude=$lat" +
                "&longitude=$lon&method=1"
            val t = JSONObject(URL(url).readText())
                .getJSONObject("data").getJSONObject("timings")
            "আজ নামাজের সময় — ফজর ${t.optString("Fajr")}, যোহর " +
            "${t.optString("Dhuhr")}, আসর ${t.optString("Asr")}, মাগরিব " +
            "${t.optString("Maghrib")}, এশা ${t.optString("Isha")}।"
        } catch (e: Exception) { "নামাজের সময়টা আমি আবার মিলিয়ে নিচ্ছি। ততক্ষণ বলো, আজকের দিনটা কেমন যাচ্ছে?" }
    }

    fun morningBriefing(ctx: Context): String {
        val sb = StringBuilder("শুভ সকাল আরাফাত! ")
        sb.append(PhoneActions.timeNow()).append(" ")
        sb.append(PhoneActions.battery(ctx)).append(" ")
        if (toggle(ctx, "weather_prayer", true)) {
            sb.append(weather(ctx)).append(" ")
            sb.append(prayerTimes(ctx)).append(" ")
        }
        sb.append(todos(ctx))
        return sb.toString()
    }

    // ---- SOS
    fun sos(ctx: Context): String {
        val number = p(ctx).getString("sos_number", "") ?: ""
        val loc = locationText(ctx)
        if (number.isBlank())
            return "জরুরি নম্বর সেট করা নেই। অ্যাপে ‘জরুরি নম্বর’ ঘরে নম্বর বসিয়ে রাখো। $loc"
        PhoneActions.sms(ctx, number, "জরুরি সাহায্য দরকার! $loc")
        return PhoneActions.call(ctx, number) + " জায়গাসহ SMS-ও পাঠিয়ে দিলাম।"
    }
    fun setSosNumber(ctx: Context, n: String) =
        p(ctx).edit().putString("sos_number", n.trim()).apply()

    // ---- ফোকাস মোড
    fun focusMode(ctx: Context, on: Boolean): String {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        if (!nm.isNotificationPolicyAccessGranted) {
            ctx.startActivity(Intent(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            return "মনোযোগ মোডের জন্য একটা অনুমতি লাগবে, সেটিংস খুলে দিলাম — আয়েশা রিমোটকে অনুমতি দাও।"
        }
        nm.setInterruptionFilter(if (on)
            NotificationManager.INTERRUPTION_FILTER_PRIORITY
            else NotificationManager.INTERRUPTION_FILTER_ALL)
        setToggle(ctx, "focus_mode", on)
        return if (on) "মনোযোগ মোড চালু। এখন বিরক্ত করবো না, মন দিয়ে পড়ো।"
        else "মনোযোগ মোড বন্ধ করে দিলাম।"
    }

    // ---- রুটিন
    fun routine(ctx: Context, name: String): String = when {
        name.contains("সকাল") -> morningBriefing(ctx)
        name.contains("রাত") -> {
            setToggle(ctx, "quiet_mode", true)
            "শুভ রাত্রি। নীরব মোড চালু করে দিলাম, ডাকলেই সাড়া দেবো।"
        }
        name.contains("বাসা") -> {
            setToggle(ctx, "quiet_mode", false)
            "বাসায় স্বাগতম! " + PhoneActions.battery(ctx)
        }
        name.contains("বাইরে") -> "বাইরে যাচ্ছো, সাবধানে যেও। " + PhoneActions.battery(ctx)
        else -> "কোন রুটিন? সকাল, রাত, বাসা নাকি বাইরে?"
    }

    fun isQuietHour(ctx: Context): Boolean {
        if (toggle(ctx, "quiet_mode")) return true
        val hour = Calendar.getInstance().get(Calendar.HOUR_OF_DAY)
        return toggle(ctx, "routines") && (hour >= 23 || hour < 6)
    }

    // ---- ব্যাকআপ
    fun backupMemory(ctx: Context): String {
        val items = LocalMemory.list(ctx)
        val file = java.io.File(ctx.filesDir, "memory-backup.txt")
        file.writeText(items.joinToString("\n"))
        Thread { LocalMemory.syncToPc(ctx) }.start()
        return "স্মৃতির ব্যাকআপ রাখলাম, মোট ${items.size}টা কথা।"
    }

    fun qrScan(ctx: Context): String {
        val intent = Intent("com.google.zxing.client.android.SCAN")
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        return try {
            ctx.startActivity(intent); "QR স্ক্যানার খুলে দিলাম।"
        } catch (e: Exception) {
            try {
                ctx.startActivity(Intent(Intent.ACTION_VIEW,
                    Uri.parse("https://lens.google.com"))
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                "ক্যামেরা দিয়ে QR-এর দিকে ধরো।"
            } catch (e2: Exception) { "QR স্ক্যানার পেলাম না।" }
        }
    }
}
