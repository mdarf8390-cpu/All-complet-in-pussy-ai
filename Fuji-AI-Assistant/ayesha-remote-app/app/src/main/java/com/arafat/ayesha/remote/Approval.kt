package com.arafat.ayesha.remote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build

/** কম্পিউটারের বড় কাজের অনুমতি ফোন থেকে: নোটিফিকেশন + হ্যাঁ/না বাটন। */
object Approval {
    @Volatile var pendingDescription: String? = null
    private var lastNotified: String? = null

    fun check(ctx: Context) {
        if (!PcClient.paired(ctx)) return
        try {
            val st = PcClient.status(ctx)
            val pending = if (st.optBoolean("requires_confirmation"))
                st.optString("pending").ifBlank { st.optString("description") }
            else null
            pendingDescription = pending
            if (!pending.isNullOrBlank() && pending != lastNotified) {
                lastNotified = pending
                notify(ctx, pending)
                VoiceService.instance?.speak(
                    "কম্পিউটারে অনুমতি লাগবে: $pending। হ্যাঁ নাকি না বলো।")
            }
            if (pending.isNullOrBlank()) lastNotified = null
        } catch (e: Exception) { /* PC অফলাইন */ }
    }

    fun answer(ctx: Context, yes: Boolean): String {
        pendingDescription = null
        lastNotified = null
        return try {
            val res = PcClient.command(ctx, if (yes) "হ্যাঁ" else "না")
            res.optString("reply", if (yes) "অনুমতি দিয়ে দিলাম।" else "বাতিল করে দিলাম।")
        } catch (e: Exception) { "কম্পিউটারে পৌঁছাতে পারলাম না।" }
    }

    private fun notify(ctx: Context, pending: String) {
        val manager = ctx.getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel("ayesha_approval",
                "কম্পিউটারের অনুমতি", NotificationManager.IMPORTANCE_HIGH)
            manager.createNotificationChannel(channel)
        }
        fun actionIntent(yes: Boolean, code: Int): PendingIntent {
            val intent = Intent(ctx, ApprovalReceiver::class.java)
                .putExtra("yes", yes)
            return PendingIntent.getBroadcast(ctx, code, intent,
                PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        }
        val open = PendingIntent.getActivity(ctx, 0,
            Intent(ctx, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val notification = Notification.Builder(ctx, "ayesha_approval")
            .setContentTitle("কম্পিউটারে অনুমতি লাগবে")
            .setContentText(pending)
            .setStyle(Notification.BigTextStyle().bigText(
                "$pending\nঅনুমতি দেবে? সময় পেরিয়ে গেলে নিজে বাতিল হয়ে যাবে।"))
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(open)
            .setAutoCancel(true)
            .addAction(Notification.Action.Builder(null, "✅ হ্যাঁ, করো",
                actionIntent(true, 11)).build())
            .addAction(Notification.Action.Builder(null, "❌ না, বাতিল",
                actionIntent(false, 12)).build())
            .build()
        try { manager.notify(2002, notification) } catch (e: Exception) {}
    }
}

class ApprovalReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val yes = intent?.getBooleanExtra("yes", false) ?: false
        val pending = goAsync()
        Thread {
            val msg = Approval.answer(context, yes)
            VoiceService.instance?.speak(msg)
            pending.finish()
        }.start()
    }
}
