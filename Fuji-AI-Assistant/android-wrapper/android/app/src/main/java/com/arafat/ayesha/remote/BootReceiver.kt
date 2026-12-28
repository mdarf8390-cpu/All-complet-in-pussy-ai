package com.arafat.ayesha.remote

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Restarts 24h listening after the phone reboots (SKELETON).
 *
 * Only auto-start if the user explicitly turned "সবসময় শুনো" on in the
 * app (stored preference) -- never start the mic unasked after boot.
 * Note: Android 12+ restricts starting foreground services from the
 * background; a BOOT_COMPLETED receiver is one of the allowed cases,
 * but some OEM battery managers still block it until the user exempts
 * the app from battery optimization (see README).
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        if (intent?.action != Intent.ACTION_BOOT_COMPLETED) return
        val prefs = context.getSharedPreferences("ayesha_remote", Context.MODE_PRIVATE)
        val alwaysListen = prefs.getBoolean("always_listen", false)
        // TODO: also verify RECORD_AUDIO is still granted before starting.
        if (alwaysListen) {
            AyeshaForegroundService.start(context)
        }
    }
}
