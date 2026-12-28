package com.arafat.ayesha.remote

import android.app.Activity
import android.graphics.Color
import android.os.Build
import android.os.Bundle
import android.view.Gravity
import android.view.WindowManager
import android.widget.Button
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/** লক স্ক্রিনের উপর আয়েশার মুখ ও উত্তর (আনলক ছাড়াই দেখা যায়)। */
class LockActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        if (Build.VERSION.SDK_INT >= 27) {
            setShowWhenLocked(true)
            setTurnScreenOn(true)
        } else {
            @Suppress("DEPRECATION")
            window.addFlags(WindowManager.LayoutParams.FLAG_SHOW_WHEN_LOCKED or
                WindowManager.LayoutParams.FLAG_TURN_SCREEN_ON)
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER
            setPadding(60, 60, 60, 60)
            setBackgroundColor(Color.rgb(255, 243, 248))
        }
        root.addView(ImageView(this).apply {
            SafeImage.setResource(this, R.drawable.ayesha, 480)
            adjustViewBounds = true
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, 700)
        })
        root.addView(TextView(this).apply {
            text = Prefs.lastReply(this@LockActivity).ifBlank { "বলো, শুনতেছি।" }
            textSize = 20f
            gravity = Gravity.CENTER
        })
        root.addView(Button(this).apply {
            text = "বন্ধ করো"
            setOnClickListener { finish() }
        })
        setContentView(root)
    }
}
