package com.arafat.ayesha.remote

import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.os.Build
import android.os.Bundle
import android.view.WindowManager
import android.widget.TextView

/**
 * Lock-screen reply surface for Ayesha.
 *
 * The wake-word foreground service (AyeshaForegroundService) keeps
 * listening while the phone is locked. When she needs to show/speak a
 * reply, this activity appears OVER the lock screen
 * (showWhenLocked + turnScreenOn) WITHOUT unlocking the phone.
 *
 * Honest Android limits: no app can bypass the lock. Safe actions run
 * while locked; sensitive actions must ask for unlock/PIN via
 * KeyguardManager.requestDismissKeyguard — the user still enters it.
 */
class LockScreenActivity : Activity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O_MR1) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(
                WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                    WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON
            )
        }
        val reply = intent.getStringExtra(EXTRA_REPLY) ?: "বলো, শুনতেছি"
        setContentView(TextView(this).apply {
            text = reply
            textSize = 24f
            setPadding(48, 96, 48, 48)
        })
        // TODO: speak reply with TextToSpeech (bn-BD) here.
    }

    companion object {
        const val EXTRA_REPLY = "reply"

        /** Actions allowed while locked (no unlock needed). */
        val SAFE_WHILE_LOCKED = setOf(
            "reminder", "time", "pc_command", "flashlight", "music",
            "weather", "battery", "wake_ack"
        )

        /** Actions that MUST ask for unlock/PIN first. */
        val NEEDS_UNLOCK = setOf(
            "send_message", "payment", "read_private", "login",
            "delete", "vault"
        )

        fun requiresUnlock(action: String): Boolean =
            action in NEEDS_UNLOCK || action !in SAFE_WHILE_LOCKED

        /** Ask Android to show the unlock prompt; user enters PIN. */
        fun requestUnlock(context: Context, activity: Activity, onUnlocked: () -> Unit) {
            val km = context.getSystemService(KeyguardManager::class.java)
            if (km == null || !km.isKeyguardLocked) {
                onUnlocked()
                return
            }
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                km.requestDismissKeyguard(
                    activity,
                    object : KeyguardManager.KeyguardDismissCallback() {
                        override fun onDismissSucceeded() = onUnlocked()
                        // onDismissCancelled: do nothing — action aborted.
                    }
                )
            }
            // Older Android: user unlocks manually; action stays pending.
        }
    }
}
