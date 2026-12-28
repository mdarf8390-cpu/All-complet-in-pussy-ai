package com.arafat.ayesha.remote

import android.content.Context
import android.content.SharedPreferences

/** সব সেটিং এক জায়গায়। টোকেন শুধু ফোনেই থাকে, কোথাও পাঠানো হয় না। */
object Prefs {
    private fun p(ctx: Context): SharedPreferences =
        ctx.getSharedPreferences("ayesha_remote", Context.MODE_PRIVATE)

    fun alwaysListen(ctx: Context) = p(ctx).getBoolean("always_listen", false)
    fun setAlwaysListen(ctx: Context, v: Boolean) =
        p(ctx).edit().putBoolean("always_listen", v).apply()

    fun pcHost(ctx: Context) = p(ctx).getString("pc_host", "") ?: ""
    fun setPcHost(ctx: Context, v: String) =
        p(ctx).edit().putString("pc_host", v.trim()).apply()

    fun pcPort(ctx: Context) = p(ctx).getInt("pc_port", 8765)
    fun setPcPort(ctx: Context, v: Int) =
        p(ctx).edit().putInt("pc_port", v).apply()

    fun token(ctx: Context) = p(ctx).getString("pc_token", "") ?: ""
    fun setToken(ctx: Context, v: String) =
        p(ctx).edit().putString("pc_token", v).apply()

    fun tailscaleHost(ctx: Context) = p(ctx).getString("tailscale_host", "") ?: ""
    fun setTailscaleHost(ctx: Context, v: String) =
        p(ctx).edit().putString("tailscale_host", v.trim()).apply()

    fun pcMac(ctx: Context) = p(ctx).getString("pc_mac", "") ?: ""
    fun setPcMac(ctx: Context, v: String) =
        p(ctx).edit().putString("pc_mac", v.trim()).apply()

    fun lastReply(ctx: Context) = p(ctx).getString("last_reply", "") ?: ""
    fun lastHeard(ctx: Context) = p(ctx).getString("last_heard", "") ?: ""
    fun setLastHeard(ctx: Context, v: String) =
        p(ctx).edit().putString("last_heard", v).apply()
    fun voiceStatus(ctx: Context) = p(ctx).getString("voice_status", "") ?: ""
    fun setVoiceStatus(ctx: Context, v: String) =
        p(ctx).edit().putString("voice_status", v).apply()
    fun setLastReply(ctx: Context, v: String) =
        p(ctx).edit().putString("last_reply", v).apply()

    // v2.2 launch যাচাই: LaunchActivity সত্যিই খুললে এই টোকেন লেখে
    fun launchAck(ctx: Context) = p(ctx).getString("launch_ack", "") ?: ""
    fun setLaunchAck(ctx: Context, v: String) {
        try { p(ctx).edit().putString("launch_ack", v).commit() }
        catch (e: Exception) { p(ctx).edit().putString("launch_ack", v).apply() }
    }

    // v2.5: কোন অ্যাপটা YouTube / গানের অ্যাপ হিসেবে খুলবে (নিজে সেট করা)
    fun appFor(ctx: Context, role: String) =
        p(ctx).getString("app_$role", "") ?: ""
    fun setAppFor(ctx: Context, role: String, pkg: String) =
        p(ctx).edit().putString("app_$role", pkg).apply()

    // অফলাইন কিউ: কম্পিউটার বন্ধ থাকলে নির্দেশ জমে থাকে
    fun queue(ctx: Context): MutableList<String> {
        val raw = p(ctx).getString("offline_queue", "") ?: ""
        return if (raw.isEmpty()) mutableListOf()
        else raw.split("\u0001").toMutableList()
    }
    fun enqueue(ctx: Context, cmd: String) {
        val q = queue(ctx); q.add(cmd)
        p(ctx).edit().putString("offline_queue", q.joinToString("\u0001")).apply()
    }
    fun clearQueue(ctx: Context) =
        p(ctx).edit().putString("offline_queue", "").apply()
}
