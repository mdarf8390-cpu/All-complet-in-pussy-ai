package com.arafat.ayesha.remote

import android.app.Activity
import android.content.Intent
import android.os.Bundle

/**
 * v1.8: ভয়েস সার্ভিস (background) থেকে সরাসরি অ্যাপ খুলতে গেলে Android-এর
 * background-activity-launch নিয়মে নীরবে আটকে যেত — "ফেসবুক খুলতে পারে না"
 * তারই ফল। এখন full-screen notification দিয়ে এই ছোট activity সামনে এসে
 * আসল অ্যাপটা খুলে দেয়, তারপর নিজে সরে যায়।
 */
class LaunchActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        try {
            val uri = intent.getStringExtra("target_uri")
            val pkg = intent.getStringExtra("target_pkg")
            val target: Intent? = when {
                !uri.isNullOrBlank() ->
                    Intent.parseUri(uri, Intent.URI_INTENT_SCHEME)
                !pkg.isNullOrBlank() ->
                    packageManager.getLaunchIntentForPackage(pkg)
                else -> null
            }
            if (target != null) {
                target.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                startActivity(target)
                // v2.2: সত্যিই খুলেছে — যাচাইয়ের টোকেন লিখি
                intent.getStringExtra("ack_token")?.let {
                    Prefs.setLaunchAck(this, it) }
            } else {
                Prefs.setVoiceStatus(this, "⚠️ অ্যাপটা খুলতে পারলাম না, আবার বলো")
            }
        } catch (e: Throwable) {
            Prefs.setVoiceStatus(this, "⚠️ অ্যাপটা খুলতে গিয়ে আটকালো, আবার বলো")
        }
        finish()
    }
}
