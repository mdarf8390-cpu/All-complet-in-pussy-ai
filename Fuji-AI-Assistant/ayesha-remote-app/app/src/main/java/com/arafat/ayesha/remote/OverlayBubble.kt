package com.arafat.ayesha.remote

import android.content.Context
import android.graphics.PixelFormat
import android.os.Build
import android.provider.Settings
import android.view.Gravity
import android.view.MotionEvent
import android.view.WindowManager
import android.widget.ImageView

/**
 * অন্য অ্যাপের (Facebook ইত্যাদি) উপর ভাসমান ছোট আয়েশা।
 * অ্যাপে ঢুকতে হয় না — যেখানেই থাকো, "আয়েশা" বললেই সে শোনে,
 * বুদবুদটা নড়ে ওঠে, উত্তর মুখেই বলে দেয়।
 */
object OverlayBubble {
    private var view: ImageView? = null
    private var wm: WindowManager? = null
    private var paramsRef: WindowManager.LayoutParams? = null
    private var baseY = 260
    private val floatHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private var floatTick = 0
    private val floatLoop = object : Runnable {
        override fun run() {
            val v = view ?: return
            val prm = paramsRef ?: return
            floatTick++
            // মানুষের মতো ধীরে ভাসা ও দোলা — হালকা, lag নয়
            prm.y = baseY + (kotlin.math.sin(floatTick * 0.11) * 14).toInt()
            v.rotation = (kotlin.math.sin(floatTick * 0.07) * 3.5).toFloat()
            try { wm?.updateViewLayout(v, prm) } catch (e: Throwable) {}
            floatHandler.postDelayed(this, 70)
        }
    }

    fun canShow(ctx: Context) = Settings.canDrawOverlays(ctx)

    fun show(ctx: Context) {
        // v2.3: ভাসমান avatar শুধু PC-তে, ফোনে নয় (আরাফাতের নির্দেশ)।
        // overlay অনুমতিটা সরাসরি অ্যাপ খোলার জন্য লাগে, কিন্তু
        // ফোনের স্ক্রিনে কোনো ভাসমান ছবি দেখানো হবে না।
        hide()
    }
    private fun showSafe(ctx: Context) {
        if (view != null || !canShow(ctx)) return
        val app = ctx.applicationContext
        wm = app.getSystemService(WindowManager::class.java)
        val img = ImageView(app).apply {
            val name = AvatarMaker.currentCharacter(app)
            val f = if (name.isNotBlank())
                AvatarMaker.frameFile(app, name, "idle") else null
            if (f?.exists() != true || !SafeImage.setFile(this, f!!, 360))
                SafeImage.setResource(this, R.drawable.ayesha, 360)
            alpha = 0.92f
        }
        val size = (84 * app.resources.displayMetrics.density).toInt()
        val params = WindowManager.LayoutParams(
            size, (size * 1.3).toInt(),
            if (Build.VERSION.SDK_INT >= 26)
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY
            else @Suppress("DEPRECATION")
                WindowManager.LayoutParams.TYPE_PHONE,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS,
            PixelFormat.TRANSLUCENT
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = 12; y = 260
        }
        var downX = 0f; var downY = 0f; var startX = 0; var startY = 0
        var moved = false
        img.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    downX = event.rawX; downY = event.rawY
                    startX = params.x; startY = params.y; moved = false; true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = (event.rawX - downX).toInt()
                    val dy = (event.rawY - downY).toInt()
                    if (kotlin.math.abs(dx) + kotlin.math.abs(dy) > 18) moved = true
                    params.x = startX - dx; params.y = startY + dy; baseY = params.y
                    try { wm?.updateViewLayout(img, params) } catch (e: Exception) {}
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        // ট্যাপ করলে শুনতে শুরু করে (ডাক না দিলেও)
                        VoiceService.instance?.speak("বলো, শুনতেছি।",
                            thenListenCommand = true)
                    }
                    true
                }
                else -> false
            }
        }
        try {
            wm?.addView(img, params)
            view = img; paramsRef = params; baseY = params.y
            floatHandler.removeCallbacks(floatLoop)
            floatHandler.post(floatLoop)
        } catch (e: Exception) { view = null }
    }

    /** কথা বলার সময় মুখ নাড়ার মতো ছোট pulse */
    fun pulse() {
        view?.let { v ->
            try {
                v.animate().scaleX(1.10f).scaleY(1.16f).setDuration(140)
                    .withEndAction {
                        v.animate().scaleX(1f).scaleY(1f).setDuration(160)
                            .withEndAction {
                                v.animate().scaleX(1.07f).scaleY(1.12f)
                                    .setDuration(140).withEndAction {
                                        v.animate().scaleX(1f).scaleY(1f)
                                            .setDuration(180).start()
                                    }.start()
                            }.start()
                    }.start()
            } catch (e: Throwable) {}
        }
    }

    fun hide() {
        floatHandler.removeCallbacks(floatLoop)
        view?.let { try { wm?.removeView(it) } catch (e: Exception) {} }
        view = null; paramsRef = null
    }
}
