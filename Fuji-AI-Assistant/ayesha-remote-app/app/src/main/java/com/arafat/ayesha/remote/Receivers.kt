package com.arafat.ayesha.remote

import android.Manifest
import android.app.admin.DeviceAdminReceiver
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager

/** ফোন চালু হলে, "সবসময় শুনো" চালু থাকলে আবার শোনা শুরু করে। */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent?) {
        val action = intent?.action ?: return
        if (action != Intent.ACTION_BOOT_COMPLETED &&
            action != "android.intent.action.QUICKBOOT_POWERON") return
        if (!Prefs.alwaysListen(context)) return
        if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED) return
        try { VoiceService.start(context) } catch (e: Exception) {}
    }
}

/** ফোন লক করার অনুমতির জন্য (আরাফাত নিজে চালু করলে তবেই)। */
class AyeshaDeviceAdminReceiver : DeviceAdminReceiver()
