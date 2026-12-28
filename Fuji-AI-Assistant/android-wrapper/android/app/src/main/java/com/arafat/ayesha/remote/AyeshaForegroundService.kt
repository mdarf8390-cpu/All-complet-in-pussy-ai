package com.arafat.ayesha.remote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat

/**
 * 24h listening foreground service (SKELETON).
 *
 * Android does not allow silent always-on microphone access: a
 * foreground service with a permanent, visible notification is the
 * legitimate way, and the user must explicitly grant RECORD_AUDIO
 * (and POST_NOTIFICATIONS on Android 13+) before this starts.
 *
 * Flow once the TODOs are done:
 *   wake word heard -> short command capture (SpeechRecognizer or
 *   record + upload) -> POST {text}/{transcript} to the PC remote
 *   /api/command with the pairing token -> speak/show the reply.
 *   If the reply has requires_confirmation, the next utterance
 *   ("হ্যাঁ"/"না") is sent the same way and resolves it on the PC.
 *
 * Battery: wake-word DSP is cheap, but holding the mic + a foreground
 * service all day still costs roughly a few % battery per hour
 * depending on engine/phone. Tell the user; offer a schedule
 * (e.g. only while charging) in settings.
 */
class AyeshaForegroundService : Service() {

    private var engine: WakeWordEngine? = null

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        startForegroundWithNotification()
        startWakeWordEngine()
        // Restart if Android kills us (subject to battery restrictions).
        return START_STICKY
    }

    override fun onDestroy() {
        engine?.stop()
        engine = null
        super.onDestroy()
    }

    private fun startWakeWordEngine() {
        // TODO: choose PorcupineWakeWordEngine() or OpenWakeWordEngine()
        //       once its SDK/model is added (see WakeWordEngine.kt).
        // engine = PorcupineWakeWordEngine(accessKey = BuildConfig.PORCUPINE_KEY)
        // engine?.start(this) { onWakeWordHeard() }
    }

    private fun onWakeWordHeard() {
        // TODO: capture the following command (Android SpeechRecognizer
        //       with bn-BD, or record WAV and POST to /api/voice), then
        //       POST to http://<PC>:8765/api/command with header
        //       X-Ayesha-Token (token from pairing, stored in
        //       EncryptedSharedPreferences -- never hardcoded).
        // TODO: speak the reply with TextToSpeech (bn-BD) and update
        //       the notification text while handling the command.
    }

    private fun startForegroundWithNotification() {
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(
                CHANNEL_ID, "আয়েশা শুনছে", NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "আয়েশা wake word শুনছে কিনা দেখায়"
                setShowBadge(false)
            }
            manager.createNotificationChannel(channel)
        }
        // TODO: point at the Capacitor MainActivity so tapping the
        //       notification opens the remote UI (and a Stop action
        //       that stops this service -- user must always be able to).
        val openApp = PendingIntent.getActivity(
            this, 0,
            packageManager.getLaunchIntentForPackage(packageName),
            PendingIntent.FLAG_IMMUTABLE
        )
        val notification: Notification = NotificationCompat.Builder(this, CHANNEL_ID)
            .setContentTitle("আয়েশা শুনছে 👂")
            .setContentText("“আয়েশা” বললেই সাড়া দেবে। বন্ধ করতে অ্যাপ খোলো।")
            .setSmallIcon(android.R.drawable.ic_btn_speak_now) // TODO: app icon
            .setContentIntent(openApp)
            .setOngoing(true)
            .build()
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(
                NOTIFICATION_ID, notification,
                ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE
            )
        } else {
            startForeground(NOTIFICATION_ID, notification)
        }
    }

    companion object {
        private const val CHANNEL_ID = "ayesha_listening"
        private const val NOTIFICATION_ID = 1001

        fun start(context: Context) {
            val intent = Intent(context, AyeshaForegroundService::class.java)
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, AyeshaForegroundService::class.java))
        }
    }
}
