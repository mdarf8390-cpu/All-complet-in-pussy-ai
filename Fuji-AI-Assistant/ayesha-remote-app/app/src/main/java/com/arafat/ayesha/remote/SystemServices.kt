package com.arafat.ayesha.remote

import android.app.PendingIntent
import android.appwidget.AppWidgetManager
import android.appwidget.AppWidgetProvider
import android.content.Context
import android.content.Intent
import android.os.Build
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification
import android.service.quicksettings.Tile
import android.service.quicksettings.TileService
import android.widget.RemoteViews
import android.app.RemoteInput
import android.os.Bundle

/** মেসেজ এলে পড়ে শোনায় (চালু করলে তবেই, Settings থেকে অনুমতি লাগে)। */
class AyeshaNotificationListener : NotificationListenerService() {
    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null || sbn.packageName == packageName) return
        if (!Extras.toggle(this, "read_notifications")) return
        if (Extras.isQuietHour(this)) return
        val extras = sbn.notification.extras
        val title = extras.getCharSequence("android.title")?.toString() ?: ""
        val text = extras.getCharSequence("android.text")?.toString() ?: ""
        if (text.isBlank()) return
        VoiceService.instance?.speak("মেসেজ এসেছে, $title: $text")
        // অটো রিপ্লাই (চালু করলে তবেই): নোটিফিকেশনের reply বক্সে
        // Brain-এর উত্তর পাঠিয়ে দেয় — WhatsApp/Messenger/SMS যেখানে
        // reply action আছে সেখানেই কাজ করে।
        if (Extras.toggle(this, "auto_reply") && !Extras.isQuietHour(this)) {
            val action = sbn.notification.actions?.firstOrNull { a ->
                a.remoteInputs?.isNotEmpty() == true
            }
            if (action != null) {
                Thread {
                    try {
                        val reply = Brain.chat(this,
                            "$title আমাকে এই মেসেজ পাঠিয়েছে: \"$text\" — " +
                            "আমার হয়ে ছোট, সুন্দর বাংলায় উত্তর লেখো। " +
                            "শুধু উত্তরটাই লেখো, অন্য কিছু নয়।")
                        val intent = Intent()
                        val bundle = Bundle()
                        for (ri in action.remoteInputs)
                            bundle.putCharSequence(ri.resultKey, reply)
                        RemoteInput.addResultsToIntent(
                            action.remoteInputs, intent, bundle)
                        action.actionIntent.send(this, 0, intent)
                        VoiceService.instance?.speak(
                            "$title-কে অটো উত্তর পাঠিয়ে দিলাম।")
                    } catch (e: Exception) { /* চুপচাপ ব্যর্থ */ }
                }.start()
            }
        }
    }
}

/** হোম স্ক্রিন উইজেট — ট্যাপ করলেই আয়েশা শুনবে। */
class AyeshaWidget : AppWidgetProvider() {
    override fun onUpdate(ctx: Context, manager: AppWidgetManager, ids: IntArray) {
        for (id in ids) {
            val views = RemoteViews(ctx.packageName, R.layout.widget_ayesha)
            val intent = Intent(ctx, MainActivity::class.java)
            val pi = PendingIntent.getActivity(ctx, 0, intent,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
            views.setOnClickPendingIntent(R.id.widget_root, pi)
            manager.updateAppWidget(id, views)
        }
    }
}

/** উপর থেকে টেনে নামানো Quick Settings টাইল। */
class AyeshaTileService : TileService() {
    override fun onClick() {
        super.onClick()
        if (VoiceService.isRunning()) {
            Prefs.setAlwaysListen(this, false)
            VoiceService.stop(this)
        } else {
            Prefs.setAlwaysListen(this, true)
            VoiceService.start(this)
        }
        updateTile()
    }
    override fun onStartListening() { super.onStartListening(); updateTile() }
    private fun updateTile() {
        qsTile?.let {
            it.label = "আয়েশা"
            it.state = if (VoiceService.isRunning())
                Tile.STATE_ACTIVE else Tile.STATE_INACTIVE
            if (Build.VERSION.SDK_INT >= 29)
                it.subtitle = if (VoiceService.isRunning()) "শুনছে" else "বন্ধ"
            it.updateTile()
        }
    }
}
