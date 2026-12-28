package com.arafat.ayesha.remote

import android.Manifest
import android.animation.ObjectAnimator
import android.animation.ValueAnimator
import android.app.Activity
import android.app.AlertDialog
import android.app.admin.DevicePolicyManager
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.provider.Settings
import android.speech.RecognizerIntent
import android.view.Gravity
import android.view.View
import android.view.animation.DecelerateInterpolator
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast

/**
 * আয়েশা রিমোট v1.1 — প্রিমিয়াম UI + নির্ভরযোগ্য অনুমতি ব্যবস্থা।
 *
 * অনুমতি নিয়ে আরাফাতের ফোনের আসল অভিজ্ঞতা থেকে শেখা:
 *  - একসাথে সব অনুমতি চাইলে ডায়ালগ হারিয়ে যায় → এখন একটা একটা করে,
 *    আগেরটার উত্তর পাওয়ার পর পরেরটা।
 *  - প্রতিটা অনুমতির স্থায়ী চেকলিস্ট (✅/❌) অ্যাপের ভেতরেই থাকে,
 *    ফিরে এলেই নিজে আপডেট হয় — কিছুই নিজে থেকে বন্ধ হয় না।
 *  - সাইডলোড করা অ্যাপে Android "restricted settings" দিয়ে overlay/
 *    accessibility আটকে দেয় ("app was denied access") → অ্যাপের ভেতরেই
 *    ধাপে ধাপে বাংলায় সমাধান + সরাসরি App info খোলার বাটন।
 */
class MainActivity : Activity() {

    private lateinit var status: TextView
    private lateinit var reply: TextView
    private lateinit var hostInput: EditText
    private lateinit var pinInput: EditText
    private lateinit var cmdInput: EditText
    private lateinit var tailscaleInput: EditText
    private lateinit var helpInput: EditText
    private lateinit var helpReply: TextView
    private lateinit var geminiInput: EditText
    private lateinit var characterImg: ImageView
    private lateinit var permBox: LinearLayout
    private lateinit var dashChips: LinearLayout
    private val handler = Handler(Looper.getMainLooper())

    // একটা একটা করে অনুমতি চাওয়ার সারি
    private val permQueue = ArrayDeque<String>()
    private var askingQueue = false
    private var pendingListen = false
    private var pendingOneShot = false
    private lateinit var nextPermBtn: Button
    private lateinit var permProgress: TextView
    private val permPoll = object : Runnable {
        override fun run() {
            if (::permBox.isInitialized) refreshAll()
            handler.postDelayed(this, 2000)
        }
    }
    private lateinit var micOrb: TextView
    private lateinit var micLabel: TextView
    private lateinit var heardBubble: TextView
    private lateinit var voiceStatusView: TextView
    private var lastMicTap = 0L
    private var bottomInputRef: EditText? = null

    private data class PermItem(
        val icon: String, val name: String, val why: String,
        val granted: () -> Boolean, val action: () -> Unit
    )

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        // v1.6 crash-safe: কোনো অংশ ভাঙলেও অ্যাপ খুলবে, keeps stopping নয়
        try { buildUi() } catch (e: Throwable) { buildFallbackUi(e) }
        try { refreshAll() } catch (e: Throwable) {}
        try { handleShareIntent(intent) } catch (e: Throwable) {}
        Thread {
            try { CommandRouter.checkPcAndSync(this) } catch (e: Throwable) {}
            handler.post { try { refreshAll() } catch (e: Throwable) {} }
        }.start()
        // v2.0: প্রথম খোলাতেই মাইক অনুমতি নিজে চাই; দেওয়া থাকলে
        // নিজে থেকে শোনা চালু — বাটন খুঁজতে হবে না।
        handler.postDelayed({
            try {
                if (!hasPerm(Manifest.permission.RECORD_AUDIO)) {
                    pendingListen = true
                    askOne(Manifest.permission.RECORD_AUDIO)
                } else if (!VoiceService.isRunning()) {
                    Prefs.setAlwaysListen(this, true)
                    VoiceService.start(this)
                    if (OverlayBubble.canShow(this)) OverlayBubble.show(this)
                    refreshAll()
                }
            } catch (e: Throwable) {}
        }, 700)
    }

    private fun buildFallbackUi(e: Throwable) {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(24), dp(48), dp(24), dp(24))
            setBackgroundColor(Color.rgb(10, 10, 26))
        }
        root.addView(label("আয়েশা রিমোট v2.7", 28f, bold = true))
        root.addView(label("অ্যাপ খুলেছে ✅ একটা অংশে সমস্যা হয়েছিল, " +
            "কিন্তু অ্যাপ বন্ধ হয়নি। নিচের বাটনে অনুমতির ধাপ দেখো।\n" +
            "ত্রুটি: " + (e.message ?: e.javaClass.simpleName), 16f))
        root.addView(button("🔐 App info খোলো (Allow restricted settings)") { openAppInfo() })
        root.addView(button("🔄 আবার চেষ্টা করো", primary = false) { recreate() })
        setContentView(root)
    }

    private val poll = object : Runnable {
        override fun run() {
            if (::heardBubble.isInitialized) {
                val h = Prefs.lastHeard(this@MainActivity)
                if (h.isNotBlank()) heardBubble.text = "তুমি: $h"
                val st = Prefs.voiceStatus(this@MainActivity)
                if (st.isNotBlank()) voiceStatusView.text = st
                setSpeakingAnim(st.contains("বলছে"))
                val r = Prefs.lastReply(this@MainActivity)
                if (r.isNotBlank() && ::reply.isInitialized) reply.text = "আয়েশা: $r"
            }
            handler.postDelayed(this, 700)
        }
    }
    override fun onResume() {
        super.onResume()
        try { onResumeSafe() } catch (e: Throwable) {}
    }
    private fun onResumeSafe() {
        handler.removeCallbacks(poll); handler.post(poll)
        // Settings থেকে ফিরলেই চেকলিস্ট নিজে আপডেট হবে
        if (::permBox.isInitialized) refreshAll()
        // overlay অনুমতি পেয়ে ফিরলেই ভাসমান আয়েশা নিজে দেখা দেবে
        if (VoiceService.isRunning() && OverlayBubble.canShow(this))
            OverlayBubble.show(this)
        // Settings থেকে ফিরলেই অনুমতি নিজে যাচাই — ২ সেকেন্ড পরপর লাইভ আপডেট
        handler.removeCallbacks(permPoll)
        handler.postDelayed(permPoll, 2000)
    }

    private var speakingAnim: ObjectAnimator? = null
    private var speakingOn = false
    /** কথা বলার সময় মুখ/মাথার ছোট ছোট নড়াচড়া (lipsync-ভাব) */
    private fun setSpeakingAnim(on: Boolean) {
        if (on == speakingOn || !::characterImg.isInitialized) return
        speakingOn = on
        try {
            if (on) {
                speakingAnim = ObjectAnimator.ofFloat(characterImg,
                    "scaleY", 1f, 1.045f).apply {
                    duration = 170; repeatMode = ValueAnimator.REVERSE
                    repeatCount = ValueAnimator.INFINITE; start()
                }
            } else { speakingAnim?.cancel(); speakingAnim = null
                characterImg.scaleY = 1f }
        } catch (e: Throwable) {}
    }
    override fun onPause() { handler.removeCallbacks(poll); setSpeakingAnim(false); super.onPause() }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()

    // ---------- প্রিমিয়াম ডিজাইন টুকরো ----------

    private fun gradient(colors: IntArray, radius: Int = 24,
                         orientation: GradientDrawable.Orientation =
                             GradientDrawable.Orientation.TL_BR) =
        GradientDrawable(orientation, colors).apply {
            cornerRadius = dp(radius).toFloat()
        }

    /** কাচের মতো স্বচ্ছ কার্ড */
    private fun glassCard(): LinearLayout = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(18), dp(16), dp(18), dp(18))
        background = GradientDrawable().apply {
            cornerRadius = dp(26).toFloat()
            setColor(Color.argb(235, 18, 20, 38))
            setStroke(dp(1), Color.argb(120, 34, 211, 238))
        }
        elevation = dp(6).toFloat()
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(16) }
    }

    private fun label(text: String, size: Float = 15f, bold: Boolean = false,
                      color: Int = Color.rgb(240, 242, 255)): TextView =
        TextView(this).apply {
            this.text = text
            textSize = size
            setTextColor(color)
            if (bold) setTypeface(typeface, Typeface.BOLD)
            setLineSpacing(0f, 1.25f)
            setPadding(0, dp(6), 0, dp(4))
        }

    private fun sectionTitle(text: String): TextView =
        label(text, 20f, bold = true).apply { setPadding(0, 0, 0, dp(6)) }

    private fun button(text: String, primary: Boolean = true,
                       onClick: () -> Unit): Button = Button(this).apply {
        this.text = text
        textSize = 15.5f
        isAllCaps = false
        setTypeface(typeface, Typeface.BOLD)
        setTextColor(Color.WHITE)
        background = if (primary) gradient(
            intArrayOf(Color.rgb(236, 72, 153), Color.rgb(168, 85, 247),
                Color.rgb(99, 102, 241)), 20)
        else GradientDrawable().apply {
            cornerRadius = dp(20).toFloat()
            setColor(Color.argb(255, 30, 34, 58))
            setStroke(dp(1), Color.argb(90, 139, 92, 246))
        }
        if (!primary) setTextColor(Color.rgb(165, 243, 252))
        elevation = dp(2).toFloat()
        setPadding(dp(14), dp(12), dp(14), dp(12))
        setOnClickListener { onClick() }
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.MATCH_PARENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { topMargin = dp(8) }
    }

    private fun smallButton(text: String, onClick: () -> Unit): Button =
        Button(this).apply {
            this.text = text
            textSize = 13.5f
            isAllCaps = false
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = gradient(
                intArrayOf(Color.rgb(236, 72, 153), Color.rgb(139, 92, 246)), 16)
            setPadding(dp(12), dp(6), dp(12), dp(6))
            minHeight = dp(40)
            setOnClickListener { onClick() }
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT)
        }

    private fun input(hint: String, value: String = ""): EditText =
        EditText(this).apply {
            this.hint = hint
            setText(value)
            textSize = 15.5f
            setTextColor(Color.rgb(240, 242, 255))
            setHintTextColor(Color.argb(170, 180, 190, 220))
            background = GradientDrawable().apply {
                cornerRadius = dp(16).toFloat()
                setColor(Color.argb(255, 24, 27, 48))
                setStroke(dp(1), Color.argb(120, 34, 211, 238))
            }
            setPadding(dp(14), dp(12), dp(14), dp(12))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8) }
        }

    private fun chip(text: String, ok: Boolean): TextView = TextView(this).apply {
        this.text = text
        textSize = 13f
        setTypeface(typeface, Typeface.BOLD)
        setTextColor(Color.rgb(165, 243, 252))
        gravity = Gravity.CENTER
        background = GradientDrawable().apply {
            cornerRadius = dp(50).toFloat()
            setColor(if (ok) Color.argb(255, 20, 60, 48)
                     else Color.argb(255, 30, 34, 58))
            setStroke(dp(1), Color.argb(80, 139, 92, 246))
        }
        setPadding(dp(12), dp(7), dp(12), dp(7))
        layoutParams = LinearLayout.LayoutParams(
            LinearLayout.LayoutParams.WRAP_CONTENT,
            LinearLayout.LayoutParams.WRAP_CONTENT
        ).apply { setMargins(dp(4), dp(4), dp(4), dp(4)) }
    }

    // ---------- মূল স্ক্রিন ----------

    private fun buildUi() {
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(18), dp(20), dp(18), dp(170))
            background = gradient(
                intArrayOf(Color.rgb(4, 6, 24), Color.rgb(24, 10, 54),
                    Color.rgb(52, 10, 72), Color.rgb(8, 32, 58),
                    Color.rgb(20, 8, 44), Color.rgb(3, 4, 16)),
                radius = 0, orientation = GradientDrawable.Orientation.TOP_BOTTOM)
        }

        // হিরো: ভাসমান আয়েশা + আলোর বলয়
        val hero = FrameLayout(this).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(360))
        }
        val halo = View(this).apply {
            background = GradientDrawable().apply {
                shape = GradientDrawable.OVAL
                gradientType = GradientDrawable.RADIAL_GRADIENT
                colors = intArrayOf(Color.argb(170, 255, 182, 213),
                    Color.argb(0, 255, 182, 213))
                gradientRadius = dp(170).toFloat()
            }
            layoutParams = FrameLayout.LayoutParams(dp(340), dp(340),
                Gravity.CENTER)
        }
        hero.addView(halo)
        characterImg = ImageView(this).apply {
            adjustViewBounds = true
            scaleType = ImageView.ScaleType.FIT_CENTER
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, dp(390), Gravity.CENTER)
        }
        hero.addView(characterImg)
        root.addView(hero)
        loadCharacterImage()
        // আয়েশা আলতো ভাসবে, বলয়টা নিঃশ্বাস নেবে
        // মানুষের মতো স্বাভাবিক নড়াচড়া: ভাসা + হালকা দোলা + শ্বাস
        ObjectAnimator.ofFloat(characterImg, "translationY",
            0f, -dp(12).toFloat()).apply {
            duration = 2200; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE
            interpolator = DecelerateInterpolator(); start()
        }
        ObjectAnimator.ofFloat(characterImg, "rotation", -1.6f, 1.6f).apply {
            duration = 3400; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        ObjectAnimator.ofFloat(characterImg, "translationX",
            -dp(5).toFloat(), dp(5).toFloat()).apply {
            duration = 4100; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        ObjectAnimator.ofFloat(characterImg, "scaleX", 1f, 1.018f).apply {
            duration = 2600; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        ObjectAnimator.ofFloat(characterImg, "scaleY", 1f, 1.022f).apply {
            duration = 2600; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        ObjectAnimator.ofFloat(halo, "alpha", 0.55f, 1f).apply {
            duration = 2600; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }

        root.addView(label("Ayesha Remote", 38f, bold = true).apply {
            gravity = Gravity.CENTER; setPadding(0, 0, 0, 0)
            // Gemini-স্টাইল গ্রেডিয়েন্ট লেখা
            post {
                paint.shader = android.graphics.LinearGradient(
                    0f, 0f, width.toFloat(), 0f,
                    intArrayOf(Color.rgb(59, 130, 246), Color.rgb(168, 85, 247),
                        Color.rgb(236, 72, 153), Color.rgb(245, 158, 11)),
                    null, android.graphics.Shader.TileMode.CLAMP)
                invalidate()
            }
        })
        root.addView(label("✦ AYESHA OS · Ultra Advanced AI · v2.7 ✦",
            14.5f, color = Color.rgb(168, 85, 247)).apply {
            gravity = Gravity.CENTER; setPadding(0, dp(2), 0, dp(8))
        })
        // ভয়েস অর্ব — চাপলেই শুনবে, জেমিনি-স্টাইল
        val orb = TextView(this).apply {
            text = "🎤"
            textSize = 46f
            gravity = Gravity.CENTER
            setTextColor(Color.WHITE)
            background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                intArrayOf(Color.rgb(236, 72, 153), Color.rgb(168, 85, 247),
                    Color.rgb(59, 130, 246))).apply {
                shape = GradientDrawable.OVAL
            }
            elevation = dp(10).toFloat()
            layoutParams = LinearLayout.LayoutParams(dp(140), dp(140)).apply {
                gravity = Gravity.CENTER
                topMargin = dp(6); bottomMargin = dp(4)
            }
            setOnClickListener { toggleMic() }
        }
        micOrb = orb
        root.addView(orb)
        ObjectAnimator.ofFloat(orb, "scaleX", 1f, 1.08f).apply {
            duration = 1400; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        ObjectAnimator.ofFloat(orb, "scaleY", 1f, 1.08f).apply {
            duration = 1400; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        micLabel = label("🎤 একবার চাপো = ON · আবার চাপো = OFF",
            14f, bold = true, color = Color.rgb(168, 85, 247)).apply {
            gravity = Gravity.CENTER
        }
        root.addView(micLabel)
        ObjectAnimator.ofFloat(orb, "rotation", 0f, 6f).apply {
            duration = 1800; repeatMode = ValueAnimator.REVERSE
            repeatCount = ValueAnimator.INFINITE; start()
        }
        // সাজেশন চিপস
        val suggestions = listOf(
            "🔦 টর্চ জ্বালাও" to "টর্চ জ্বালাও",
            "🔋 ব্যাটারি কত?" to "ব্যাটারি কত",
            "🕐 এখন কয়টা বাজে?" to "এখন কয়টা বাজে",
            "😄 একটা কৌতুক বলো" to "একটা কৌতুক বলো",
            "🖥️ কম্পিউটার লক করো" to "কম্পিউটার লক করো",
            "🎨 ছবি বানাও" to "একটা সুন্দর ছবি বানাও")
        val chipRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(dp(4), dp(10), dp(4), dp(2))
        }
        for ((labelText, cmd) in suggestions) {
            chipRow.addView(TextView(this).apply {
                text = labelText
                textSize = 13.5f
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(Color.rgb(165, 243, 252))
                background = GradientDrawable().apply {
                    cornerRadius = dp(50).toFloat()
                    setColor(Color.argb(255, 26, 30, 54))
                    setStroke(dp(1), Color.argb(140, 34, 211, 238))
                }
                elevation = dp(2).toFloat()
                setPadding(dp(14), dp(9), dp(14), dp(9))
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.WRAP_CONTENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { rightMargin = dp(8) }
                setOnClickListener { runCommand(cmd) }
            })
        }
        root.addView(android.widget.HorizontalScrollView(this).apply {
            isHorizontalScrollBarEnabled = false
            addView(chipRow)
        })

        // স্ট্যাটাস ড্যাশবোর্ড
        val dash = glassCard()
        status = label("", 16f, bold = true).apply { gravity = Gravity.CENTER }
        dash.addView(status)
        dashChips = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT)
        }
        // চিপগুলো দুই সারিতে সুন্দর করে সাজানো হয় refreshAll-এ
        dash.addView(dashChips)
        reply = label("", 15.5f, color = Color.rgb(224, 231, 255)).apply {
            background = GradientDrawable().apply {
                cornerRadius = dp(20).toFloat()
                setColor(Color.rgb(30, 27, 75))
            }
            setPadding(dp(14), dp(10), dp(14), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT
            ).apply { topMargin = dp(8) }
        }
        dash.addView(reply)
        root.addView(dash)
        // 💬 লাইভ চ্যাট — যা শুনলো আর যা উত্তর দিল, চোখে দেখা যাবে
        val chat = glassCard()
        chat.addView(sectionTitle("💬 Live Chat · আয়েশার সাথে কথা"))
        voiceStatusView = label("🎧 মাইক ON করলেই শুনবে, কথা বললেই উত্তর দেবে",
            15f, bold = true, color = Color.rgb(52, 211, 153))
        chat.addView(voiceStatusView)
        heardBubble = label("তুমি: —", 15.5f, color = Color.WHITE).apply {
            background = gradient(intArrayOf(Color.rgb(59,130,246), Color.rgb(99,102,241)), 20)
            setPadding(dp(14), dp(10), dp(14), dp(10))
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT).apply { topMargin = dp(8) }
        }
        chat.addView(heardBubble)
        chat.addView(label("আয়েশা: উপরের বাক্সে উত্তর দেখা যাবে, মুখেও বলবে 🔊",
            13.5f, color = Color.rgb(165, 243, 252)))
        chat.addView(button("🩺  ভয়েস টেস্ট করো (শুনতে পাচ্ছে কিনা যাচাই)") { voiceSelfTest() })
        // v2.7: শুধু আরাফাতের কণ্ঠ — নয়েজ/অন্য কেউ উপেক্ষা
        chat.addView(button("🎙️  আমার কণ্ঠ শেখাও (শুধু আমার কথা শুনবে)") {
            reply.text = "আয়েশা: এখন তিনবার বলো — ‘আয়েশা, আমি আরাফাত, " +
                "আমার কথা শোনো’ (স্বাভাবিক গলায়)"
            if (VoiceService.isRunning()) VoiceService.instance?.startEnroll()
            else {
                VoiceService.start(this)
                handler.postDelayed({
                    VoiceService.instance?.startEnroll()
                }, 1200)
            }
        })
        chat.addView(button("🛡️  শুধু আমার কণ্ঠ: " +
            (when {
                !VoicePrint.isEnrolled(this) -> "কণ্ঠ শেখানো নেই"
                VoicePrint.onlyMine(this) -> "চালু ✅"
                else -> "বন্ধ"
            }) + " (চাপলেই বদলাবে)") {
            if (!VoicePrint.isEnrolled(this)) {
                reply.text = "আয়েশা: আগে উপরের ‘আমার কণ্ঠ শেখাও’ চাপো।"
            } else {
                val now = !VoicePrint.onlyMine(this)
                VoicePrint.setOnlyMine(this, now)
                reply.text = if (now)
                    "আয়েশা: এখন শুধু তোমার কণ্ঠই শুনবো, নয়েজ বাদ।"
                else "আয়েশা: এখন সবার কথাই শুনবো।"
                refreshAll()
            }
        })
        // v2.4: কণ্ঠ মডেল বদলানো (মিষ্টি/কিউট/নরম/প্রাণবন্ত/গভীর/ছোট্ট/ছেলেলি)
        chat.addView(button("🎙️  কণ্ঠ বদলাও (এখন: " +
            Voices.current(this).nameBn + ")") {
            val m = Voices.next(this)
            reply.text = "আয়েশা: এখন ‘${m.nameBn}’ কণ্ঠে বলবো।"
            VoiceService.instance?.speak(
                "ঠিক আছে, এখন থেকে এই কণ্ঠে বলবো। " + Voices.PREVIEW)
                ?: run { VoiceService.start(this) }
        })
        // v2.5: গোল মার্কারে ভয়েস অপশন — ● বাছাই করা, ○ বাকিগুলো।
        // প্রতিটা আলাদা মেয়েলি/ছেলেলি কণ্ঠ, চাপলেই শুনিয়ে দেবে।
        chat.addView(label("🎙️ কণ্ঠ বেছে নাও (গোল মার্কারে চাপো):", 14.5f,
            bold = true, color = Color.rgb(165, 243, 252)))
        val voiceRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
        }
        for (m in Voices.models) {
            val selected = Voices.current(this).key == m.key
            val dot = TextView(this).apply {
                text = if (selected) "●" else "○"
                textSize = 30f
                setTextColor(if (selected) Color.rgb(52, 211, 153)
                    else Color.rgb(148, 163, 184))
                setPadding(dp(7), dp(2), dp(7), dp(2))
                contentDescription = m.nameBn
                setOnClickListener {
                    Voices.set(this@MainActivity, m)
                    reply.text = "আয়েশা: এখন ‘${m.nameBn}’ কণ্ঠে বলবো।"
                    VoiceService.instance?.speak(Voices.PREVIEW)
                        ?: run { VoiceService.start(this@MainActivity) }
                    refreshAll()
                }
            }
            voiceRow.addView(dot)
        }
        chat.addView(voiceRow)
        chat.addView(label(Voices.models.joinToString("  ·  ") {
            (if (Voices.current(this).key == it.key) "● " else "○ ") +
                it.nameBn }, 12.5f, color = Color.rgb(165, 243, 252)))
        // v2.5: অ্যাপ সেট করা — YouTube/গানের অ্যাপ কোনটা খুলবে নিজে বেছে দাও
        chat.addView(button("🔗  YouTube অ্যাপ সেট করো (এখন: " +
            (PhoneActions.preferredApp(this, "youtube")?.first
                ?: "নিজে বেছে নেয়") + ")") {
            val cands = PhoneActions.appCandidates(this, "youtube")
            if (cands.isEmpty()) {
                reply.text = "আয়েশা: YouTube জাতীয় অ্যাপ পেলাম না।"
            } else {
                val cur = Prefs.appFor(this, "youtube")
                val idx = cands.indexOfFirst { it.second == cur }
                val next = cands[(idx + 1) % cands.size]
                Prefs.setAppFor(this, "youtube", next.second)
                reply.text = "আয়েশা: এখন থেকে YouTube বললে " +
                    "‘${next.first}’ খুলবো। আবার চাপলে পরেরটা।"
                refreshAll()
            }
        })
        chat.addView(button("🎵  গানের অ্যাপ সেট করো (এখন: " +
            (PhoneActions.preferredApp(this, "music")?.first
                ?: "নিজে বেছে নেয়") + ")") {
            val cands = PhoneActions.appCandidates(this, "music")
            if (cands.isEmpty()) {
                reply.text = "আয়েশা: গানের অ্যাপ পেলাম না।"
            } else {
                val cur = Prefs.appFor(this, "music")
                val idx = cands.indexOfFirst { it.second == cur }
                val next = cands[(idx + 1) % cands.size]
                Prefs.setAppFor(this, "music", next.second)
                reply.text = "আয়েশা: এখন থেকে গান বললে " +
                    "‘${next.first}’ খুলবো। আবার চাপলে পরেরটা।"
                refreshAll()
            }
        })
        root.addView(chat)

        // সবসময় শোনা
        val listen = glassCard()
        listen.addView(sectionTitle("👂 Always Listening · সবসময় শুনো"))
        listen.addView(label(
            "চালু থাকলে স্ক্রিন বন্ধ/লক থাকলেও, অন্য অ্যাপে (Facebook ইত্যাদি) " +
            "থাকলেও শুধু “আয়েশা” ডাকলেই সে “বলো, শুনতেছি” বলে সাড়া দেবে। " +
            "অ্যাপে ঢুকতে হবে না। ব্যাটারি একটু বেশি খরচ হবে।"))
        listen.addView(label(
            "উপরের বড় 🎤 বাটনটাই একমাত্র মাইক বাটন: একবার চাপলে ON হয়ে " +
            "থাকবে, আবার চাপলে OFF। বারবার চাপলেও সে বারবার ‘শুনছি’ বলবে না।",
            14.5f, bold = true, color = Color.rgb(168, 85, 247)))
        root.addView(listen)

        // ---------- বিশ্বাস ও গোপনীয়তা ----------
        val trust = glassCard()
        trust.addView(sectionTitle("🛡️ Trust & Privacy · বিশ্বাস ও গোপনীয়তা"))
        trust.addView(label(
            "• এই অ্যাপ আরাফাতের নিজের বানানো ব্যক্তিগত সহকারী — বিজ্ঞাপন নেই, " +
            "ট্র্যাকিং নেই, ডেটা বিক্রি হয় না।\n" +
            "• তোমার তথ্য তোমার ফোনে আর তোমার কম্পিউটারেই থাকে।\n" +
            "• প্রতিটা অনুমতি কেন লাগবে, নিচের তালিকায় বাংলায় লেখা আছে — " +
            "যেটা দিতে চাও না, দিও না; অ্যাপ তবু চলবে।\n" +
            "• মেসেজ পাঠানো, টাকা বা পাসওয়ার্ডের মতো কাজে সে আগে তোমার " +
            "অনুমতি চাইবে।\n" +
            "• পুরো সোর্স কোড zip ফাইলের ভেতরে আছে — চাইলে যে কেউ দেখে " +
            "যাচাই করতে পারে ভেতরে খারাপ কিছু নেই।\n" +
            "• Play Protect সতর্কতা দেখালে: এটা Play Store-এর বাইরে থেকে " +
            "বসানো বলেই আসে। “More details → Install anyway” চাপলেই হবে।"))
        root.addView(trust)

        // ---------- অনুমতি চেকলিস্ট ----------
        val perms = glassCard()
        perms.addView(sectionTitle("🔐 Permissions · অনুমতি"))
        perms.addView(label(
            "নিচের তালিকায় যেটার পাশে ❌ আছে, তার “দাও” বাটনে চাপ দিলে " +
            "শুধু ওই একটারই অনুমতি চাইবে — তাড়াহুড়া নেই, বক্স হারিয়ে " +
            "যাবে না। ✅ মানে দেওয়া হয়ে গেছে। সবই তোমার হাতে, যেটা দিতে " +
            "চাও না সেটা না দিলেও চলবে।"))
        perms.addView(label(
            "সত্যি কথা: Android-এর নিয়মে কোনো অ্যাপ নিজে নিজে অনুমতি " +
            "নিতে পারে না — প্রতিটা বিশেষ অনুমতিতে তোমাকেই একবার করে " +
            "‘Allow’/টগল চাপতে হবে। আমি প্রতিটা ধাপে ঠিক পেজটা খুলে " +
            "দেবো, তুমি চাপ দিলেই আমি নিজে যাচাই করে ✅ করে পরের ধাপে " +
            "নিয়ে যাবো। মোট ৫ মিনিট, একবারই করতে হয়।", 14.5f,
            bold = true, color = Color.rgb(190, 24, 93)))
        permProgress = label("", 16f, bold = true,
            color = Color.rgb(76, 29, 149))
        perms.addView(permProgress)
        permBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        perms.addView(permBox)
        perms.addView(button("🔐  একবারে সব অনুমতি দাও (একটা একটা করে আসবে)") { askAllOneByOne() })
        nextPermBtn = button("▶️  পরের অনুমতিটা দাও", primary = false) {
            val next = permItems().firstOrNull { !it.granted() }
            if (next == null) toast("সব অনুমতি হয়ে গেছে ✅ আয়েশা তৈরি!")
            else next.action()
        }
        perms.addView(nextPermBtn)
        perms.addView(button("💬  অটো রিপ্লাই চালু/বন্ধ (মেসেজ এলে নিজে উত্তর)") {
            val on = !Extras.toggle(this, "auto_reply")
            Extras.setToggle(this, "auto_reply", on)
            Extras.setToggle(this, "read_notifications", true)
            toast(if (on) "অটো রিপ্লাই চালু ✅ (মেসেজ পড়া অনুমতিটাও চালু রাখো)"
                  else "অটো রিপ্লাই বন্ধ।")
            refreshAll()
        })

        // restricted settings — সাইডলোডের আসল বাধা, ধাপে ধাপে বাংলায়
        perms.addView(label("⚠️ “App was denied access” / অনুমতি চালু হচ্ছে না?", 17f, true)
            .apply { setPadding(0, dp(16), 0, dp(4)) })
        perms.addView(label(
            "এটা Android-এর নিরাপত্তা নিয়ম: Play Store-এর বাইরে থেকে বসানো " +
            "অ্যাপের কিছু অনুমতি (অন্য অ্যাপের উপর ভাসা, আয়েশা হাত, মেসেজ " +
            "পড়া) প্রথমে আটকে থাকে। একবার এই ধাপগুলো করলেই সব খুলে যাবে:\n\n" +
            "১) নিচের “App info খোলো” বাটনে চাপ দাও।\n" +
            "২) উপরের ডানদিকে তিনটা বিন্দুতে (⋮) চাপ দাও।\n" +
            "৩) “Allow restricted settings” (সীমাবদ্ধ সেটিংসের অনুমতি) বেছে নাও, " +
            "ফোনের পিন/ফিঙ্গারপ্রিন্ট চাইলে দাও।\n" +
            "৪) এবার এই অ্যাপে ফিরে এসে তালিকা থেকে “অন্য অ্যাপের উপর ভাসা”, " +
            "“আয়েশা হাত” আর “মেসেজ পড়া” চালু করে দাও — এখন আর আটকাবে না।\n\n" +
            "তিনটা বিন্দু (⋮) না দেখলে: ফোনের Settings → Apps → Ayesha Remote " +
            "→ ⋮ → Allow restricted settings।\n\n" +
            "অনুমতি দিলেও আবার ‘not allowed’ হয়ে গেলে: ওই Allow restricted " +
            "settings ধাপটাই বাকি আছে (SMS/overlay/accessibility-র জন্য " +
            "Android এটা ছাড়া অনুমতি রাখে না)। আর App info → Permissions-এর " +
            "নিচে ‘Remove permissions if app is unused’ থাকলে সেটা OFF করে " +
            "দাও, নইলে অনেকদিন না খুললে ফোন নিজে অনুমতি সরিয়ে দেয়।", 14.5f))
        perms.addView(button("📱  App info খোলো (⋮ → Allow restricted settings)") {
            openAppInfo()
        })
        root.addView(perms)

        // কম্পিউটার জোড়া
        val pc = glassCard()
        pc.addView(sectionTitle("🖥️ Connect PC · কম্পিউটার জোড়া লাগাও"))
        pc.addView(label(
            "কম্পিউটারে আয়েশা চালু থাকলে স্ক্রিনে একটা ঠিকানা (যেমন " +
            "192.168.0.5) আর ৬ সংখ্যার PIN দেখাবে। সেগুলো এখানে বসাও। " +
            "কম্পিউটার বন্ধ থাকলেও ফোনের সব কাজ চলবে; কম্পিউটার চালু " +
            "হলেই সে নিজে জুড়ে যাবে।"))
        hostInput = input("কম্পিউটারের ঠিকানা (যেমন 192.168.0.5)", Prefs.pcHost(this))
        pc.addView(hostInput)
        tailscaleInput = input("বাইরে থেকে চালাতে Tailscale ঠিকানা (100.x.x.x)",
            Prefs.tailscaleHost(this))
        pc.addView(tailscaleInput)
        pc.addView(label(
            "বাসার বাইরে থেকে কম্পিউটার চালাতে (একই Wi-Fi লাগবে না): " +
            "১) কম্পিউটার আর ফোন দুটোতেই Tailscale অ্যাপ বসিয়ে একই " +
            "অ্যাকাউন্টে লগইন করো (সম্পূর্ণ ফ্রি)। ২) কম্পিউটারের " +
            "Tailscale ঠিকানা (100 দিয়ে শুরু) উপরের ঘরে বসাও। ৩) ব্যস — " +
            "বাসায় থাকলে বাসার ঠিকানা, বাইরে থাকলে Tailscale ঠিকানা " +
            "নিজে বেছে নেবো। কম্পিউটার বন্ধ থাকলে নির্দেশ জমা থাকবে, " +
            "চালু হলেই করে তোমাকে জানিয়ে দেবো।", 14f))
        pinInput = input("৬ সংখ্যার PIN")
        pc.addView(pinInput)
        pc.addView(button("🔗  পেয়ার করো") {
            Prefs.setPcHost(this, hostInput.text.toString())
            Prefs.setTailscaleHost(this, tailscaleInput.text.toString())
            val pin = pinInput.text.toString()
            status.text = "জোড়া লাগাচ্ছি…"
            Thread {
                val msg = try { PcClient.pair(this, pin) }
                catch (e: Exception) {
                    "কম্পিউটার পেলাম না। একই Wi-Fi-তে আছো কিনা আর ঠিকানাটা ঠিক আছে কিনা দেখো।"
                }
                CommandRouter.checkPcAndSync(this)
                handler.post { reply.text = msg; speak(msg); refreshAll() }
            }.start()
        })
        pc.addView(sectionTitle("🎮 PC Control · কম্পিউটার চালাও"))
        pc.addView(button("⏰  কম্পিউটার জাগাও / অন করো") {
            Thread {
                val msg = PcClient.wakePc(this)
                handler.post { reply.text = msg; speak(msg) }
            }.start()
        })
        pc.addView(button("🔒  কম্পিউটার লক করো", primary = false) { quick("lock") })
        pc.addView(button("😴  কম্পিউটার ঘুম পাড়াও", primary = false) {
            quick("sleep", confirm = true)
        })
        pc.addView(button("⏻  কম্পিউটার বন্ধ করো (শাটডাউন)", primary = false) {
            quick("shutdown", confirm = true)
        })
        pc.addView(label(
            "কম্পিউটারে বড় কাজে অনুমতি লাগলে ফোনে নোটিফিকেশন আসবে, " +
            "আয়েশা মুখেও জিজ্ঞেস করবে। হ্যাঁ/না বললেই হবে, বা নিচের বাটন " +
            "চাপো। অনুমতি কম্পিউটারেও আসবে — যেকোনো এক জায়গা থেকে " +
            "দিলেই হবে। সময় পেরিয়ে গেলে কাজটা নিজে বাতিল হয়ে যাবে।", 14f))
        pc.addView(button("✅  হ্যাঁ, অনুমতি দিলাম") {
            Thread {
                val msg = Approval.answer(this, true)
                handler.post { reply.text = msg; speak(msg) }
            }.start()
        })
        pc.addView(button("❌  না, বাতিল করো", primary = false) {
            Thread {
                val msg = Approval.answer(this, false)
                handler.post { reply.text = msg; speak(msg) }
            }.start()
        })
        root.addView(pc)

        // লিখে নির্দেশ
        val cmd = glassCard()
        cmd.addView(sectionTitle("✍️ Type a Command · লিখে নির্দেশ দাও"))
        cmdInput = input("যেমন: ফোনে টর্চ জ্বালাও / কম্পিউটারে ক্রোম খোলো")
        cmd.addView(cmdInput)
        cmd.addView(button("➡️  পাঠাও") {
            val c = cmdInput.text.toString()
            if (c.isNotBlank()) runCommand(c)
        })
        root.addView(cmd)

        // হেল্প বক্স
        val help = glassCard()
        help.addView(sectionTitle("💬 Help Box · AI সহকারী"))
        help.addView(label(
            "এখানে AI-এর সাথে কথা বলো। আয়েশায় কিছু যোগ, এডিট বা ঠিক " +
            "করতে বললে সে করে দেবে — বড় বদলের আগে জানাবে, ব্যাকআপ " +
            "থাকবে, ‘আগের মতো করো’ বললেই ফিরবে। সত্যি কথা: Muse নিজে " +
            "অ্যাপের ভেতরে বসানো যায় না; তবে আয়েশার মস্তিষ্ক " +
            "key ছাড়াই একাধিক ফ্রি AI দিয়ে চলে (একটা থামলে আরেকটা), তাই " +
            "সে সত্যিই কথা বলে, অনুভূতি বোঝে, গল্প বলে। Gemini/Groq " +
            "key বসালে আরও শক্তিশালী হবে, কম্পিউটারের Ollama-ও চলবে। " +
            "খেয়াল রেখো: ফ্রি AI ব্যবহারে তোমার কথাগুলো সেই সার্ভিসে " +
            "যায়; key বসালে বা PC Ollama ব্যবহারে সেটা বদলায়।", 14f))
        helpReply = label("", 15.5f, color = Color.rgb(76, 29, 149))
        help.addView(helpReply)
        helpInput = input("হেল্প বক্সকে বলো… যেমন: যখন বলবো ‘গান চালাও’ তখন ইউটিউব খোলো")
        help.addView(helpInput)
        help.addView(button("💬  হেল্প বক্সকে পাঠাও") {
            val msg = helpInput.text.toString()
            if (msg.isNotBlank()) {
                helpReply.text = "ভাবছি…"
                Thread {
                    val r = HelpBox.chat(this, msg) { partial ->
                        handler.post { helpReply.text = partial }
                    }
                    handler.post { helpReply.text = r; speak(r); refreshAll() }
                }.start()
            }
        })
        help.addView(label(
            "আরও শক্তিশালী করতে ফ্রি Gemini key বসাও (ঐচ্ছিক, ২ মিনিট): " +
            "১) ফোনের ব্রাউজারে aistudio.google.com খোলো, Google " +
            "অ্যাকাউন্টে লগইন করো। ২) ‘Get API key’ → ‘Create API key’ " +
            "চাপো। ৩) key টা কপি করে নিচের ঘরে বসিয়ে সেভ চাপো। " +
            "key শুধু তোমার ফোনেই এনক্রিপ্ট করে থাকবে।", 14f))
        geminiInput = input("Gemini API key এখানে বসাও")
        help.addView(geminiInput)
        help.addView(button("🔑  key সেভ করো", primary = false) {
            val k = geminiInput.text.toString().trim()
            if (k.isNotBlank()) {
                HelpBox.setGeminiKey(this, k)
                geminiInput.setText("")
                toast("key সেভ হয়ে গেছে। এখন হেল্প বক্সে কথা বলো!")
            }
        })
        root.addView(help)

        // ছবি → লাইভ ক্যারেক্টার
        val avatar = glassCard()
        avatar.addView(sectionTitle("🖼️ Live Character · আমার ছবি যোগ করো"))
        avatar.addView(label(
            "পছন্দের ছবি দিলে ব্যাকগ্রাউন্ড মুছে চোখ পিটপিট, কাপড়ের দোল " +
            "আর হাত নাড়াসহ লাইভ ক্যারেক্টার বানিয়ে দেবো। গ্যালারি থেকে " +
            "ছবি শেয়ার করেও পাঠাতে পারো। সাদা ব্যাকগ্রাউন্ডে পুরো " +
            "শরীরের ছবি হলে সবচেয়ে সুন্দর হবে।", 14f))
        avatar.addView(button("➕  আমার ছবি যোগ করো") { pickImage() })
        avatar.addView(button("🔄  ক্যারেক্টার বদলাও", primary = false) {
            cycleCharacter()
        })
        avatar.addView(label(
            "মুখে বলার উদাহরণ: “আয়েশা, টর্চ জ্বালাও”, “আয়েশা, রহিমকে কল করো”, " +
            "“আয়েশা, WhatsApp-এ রহিমকে মেসেজ দাও: আসছি”, “আয়েশা, মনে রাখো " +
            "আমার বোনের নাম সুমাইয়া”, “আয়েশা, কম্পিউটারে ইউটিউব খোলো”, " +
            "“আয়েশা, কম্পিউটার লক করো”।", 14f))
        root.addView(avatar)

        root.addView(label("AYESHA OS v1.4 ✦ Dark Premium", 13f,
            color = Color.argb(160, 90, 80, 120)).apply {
            gravity = Gravity.CENTER; setPadding(0, dp(20), 0, 0)
        })

        val scroll = ScrollView(this).apply {
            isFillViewport = true
            addView(root)
        }
        val frame = FrameLayout(this)
        frame.addView(scroll)
        // নিচে সবসময় দেখা যাওয়া বড় শোনার বাটন — চাপলেই শুনবে
        val bottomBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            setPadding(dp(16), dp(10), dp(16), dp(14))
            background = GradientDrawable().apply {
                setColor(Color.argb(250, 10, 12, 30))
                cornerRadii = floatArrayOf(dp(28).toFloat(), dp(28).toFloat(),
                    dp(28).toFloat(), dp(28).toFloat(), 0f, 0f, 0f, 0f)
                setStroke(dp(1), Color.argb(120, 34, 211, 238))
            }
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT,
                FrameLayout.LayoutParams.WRAP_CONTENT, Gravity.BOTTOM)
        }
        val talkBtn = Button(this).apply {
            text = "➤"
            textSize = 18f
            isAllCaps = false
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = gradient(intArrayOf(Color.rgb(236, 72, 153),
                Color.rgb(168, 85, 247), Color.rgb(99, 102, 241)), 24)
            elevation = dp(8).toFloat()
            setPadding(dp(16), dp(16), dp(16), dp(16))
            layoutParams = LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            setOnClickListener {
                val t = bottomInputRef?.text?.toString().orEmpty()
                if (t.isNotBlank()) { runCommand(t); bottomInputRef?.setText("") }
            }
        }
        val bottomInput = EditText(this).apply {
            hint = "Ask Ayesha… আয়েশাকে লিখো"
            textSize = 15.5f
            setTextColor(Color.rgb(240, 242, 255))
            setHintTextColor(Color.argb(170, 180, 190, 220))
            background = GradientDrawable().apply {
                cornerRadius = dp(50).toFloat()
                setColor(Color.rgb(24, 27, 48))
                setStroke(dp(1), Color.argb(120, 34, 211, 238))
            }
            setPadding(dp(16), dp(12), dp(16), dp(12))
            layoutParams = LinearLayout.LayoutParams(0,
                LinearLayout.LayoutParams.WRAP_CONTENT, 1.6f)
                .apply { rightMargin = dp(8) }
            setOnEditorActionListener { _, _, _ ->
                val t = text.toString()
                if (t.isNotBlank()) { runCommand(t); setText("") }
                true
            }
        }
        bottomInputRef = bottomInput
        bottomBar.addView(bottomInput)
        talkBtn.text = "➤"
        talkBtn.textSize = 20f
        talkBtn.layoutParams = LinearLayout.LayoutParams(dp(58), dp(58))
        bottomBar.addView(talkBtn)

        // ✦ v1.4 Bottom Navigation — সম্পূর্ণ নতুন ডার্ক প্রিমিয়াম লুক
        val navBar = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            setPadding(dp(10), dp(8), dp(10), dp(8))
            background = GradientDrawable().apply {
                cornerRadius = dp(50).toFloat()
                setColor(Color.argb(245, 22, 24, 46))
                setStroke(dp(1), Color.argb(150, 168, 85, 247))
            }
            elevation = dp(14).toFloat()
            layoutParams = FrameLayout.LayoutParams(
                FrameLayout.LayoutParams.MATCH_PARENT, dp(64),
                Gravity.BOTTOM).apply {
                setMargins(dp(16), 0, dp(16), dp(92))
            }
        }
        val navItems = listOf("🏠\nHome" to 0f, "🛡️\nAccess" to 0.32f,
            "💻\nPC" to 0.62f, "✨\nHelp" to 0.92f)
        for ((t, frac) in navItems) {
            navBar.addView(TextView(this).apply {
                text = t; textSize = 13f; gravity = Gravity.CENTER
                setTypeface(typeface, Typeface.BOLD)
                setTextColor(Color.rgb(224, 231, 255))
                layoutParams = LinearLayout.LayoutParams(0,
                    LinearLayout.LayoutParams.MATCH_PARENT, 1f)
                setOnClickListener {
                    scroll.post { scroll.smoothScrollTo(0,
                        (root.height * frac).toInt()) }
                }
            })
        }
        frame.addView(navBar)
        frame.addView(bottomBar)
        setContentView(frame)
    }

    // ---------- অনুমতি ব্যবস্থা ----------

    private fun hasPerm(p: String) =
        checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    private fun runtimePerms(): List<String> {
        val base = mutableListOf(
            Manifest.permission.RECORD_AUDIO,
            Manifest.permission.READ_CONTACTS,
            Manifest.permission.CALL_PHONE,
            Manifest.permission.SEND_SMS,
            Manifest.permission.READ_SMS,
            Manifest.permission.RECEIVE_SMS,
            Manifest.permission.CAMERA,
            Manifest.permission.ACCESS_FINE_LOCATION)
        if (Build.VERSION.SDK_INT >= 33)
            base.add(Manifest.permission.POST_NOTIFICATIONS)
        return base
    }

    /** শুধু একটা অনুমতি চাও — ডায়ালগ হারাবে না */
    private fun askOne(perm: String) {
        if (hasPerm(perm)) { refreshAll(); return }
        val prefs = getSharedPreferences("ayesha_perms", MODE_PRIVATE)
        val askedBefore = prefs.getBoolean("asked_$perm", false)
        if (askedBefore && !shouldShowRequestPermissionRationale(perm)) {
            // স্থায়ীভাবে না করা হয়েছে — ডায়ালগ আর আসবে না, তাই
            // সরাসরি App info-র Permissions পেজে পাঠাই
            AlertDialog.Builder(this)
                .setTitle("🔐 এই অনুমতিটা সেটিংস থেকে দিতে হবে")
                .setMessage(
                    "আগে একবার ‘না’ করা হয়েছিল বলে ফোন আর বক্স দেখাচ্ছে না।\n\n" +
                    "১) “App info খোলো” চাপো।\n" +
                    "২) “Permissions” (অনুমতি) চাপো।\n" +
                    "৩) তালিকা থেকে এই অনুমতিটা বেছে “Allow” করে দাও।\n" +
                    "৪) ফিরে এসো — তালিকায় ✅ হয়ে যাবে।")
                .setPositiveButton("App info খোলো") { _, _ -> openAppInfo() }
                .setNegativeButton("পরে", null)
                .show()
            return
        }
        prefs.edit().putBoolean("asked_$perm", true).apply()
        requestPermissions(arrayOf(perm), 1001)
    }

    /** বাকি সব অনুমতি একটা একটা করে, উত্তরের অপেক্ষা করে করে */
    private var retriedDenied = false
    private fun askAllOneByOne() {
        // ধাপ ০: restricted settings — এটা আগে না করলে overlay/হাত আটকাবে
        AlertDialog.Builder(this)
            .setTitle("🔐 প্রথম ধাপ — এক মিনিট")
            .setMessage(
                "সব অনুমতি ঝামেলা ছাড়া দিতে প্রথমে এইটা করো:\n\n" +
                "১) “App info খোলো” চাপো।\n" +
                "২) উপরে ডানদিকে ⋮ → “Allow restricted settings” বেছে নাও।\n" +
                "৩) ফিরে এসে আবার “একবারে সব অনুমতি দাও” চাপো, আমি একটা " +
                "একটা করে চাইবো, প্রতিটা যাচাই করে পরেরটায় যাবো।\n\n" +
                "আগে করে থাকলে সরাসরি “শুরু করো” চাপো।")
            .setPositiveButton("শুরু করো") { _, _ -> startPermQueue() }
            .setNeutralButton("App info খোলো") { _, _ -> openAppInfo() }
            .setNegativeButton("পরে", null)
            .show()
    }

    private fun startPermQueue() {
        retriedDenied = false
        permQueue.clear()
        permQueue.addAll(runtimePerms().filter { !hasPerm(it) })
        if (permQueue.isEmpty()) {
            toast("সব অনুমতি আগেই দেওয়া আছে ✅")
            refreshAll(); return
        }
        askingQueue = true
        toast("একটা একটা করে চাইবো — প্রতিটায় ‘Allow’ চাপো।")
        askNextInQueue()
    }

    private fun askNextInQueue() {
        val next = permQueue.removeFirstOrNull()
        if (next == null) {
            val denied = runtimePerms().filter { !hasPerm(it) }
            if (denied.isNotEmpty() && !retriedDenied) {
                retriedDenied = true
                toast("কয়েকটা বাকি আছে — আরেকবার আস্তে করে চাইছি, ‘Allow’ চাপলেই হবে।")
                permQueue.addAll(denied)
                handler.postDelayed({ askNextInQueue() }, 900)
                return
            }
            askingQueue = false
            refreshAll()
            val left = runtimePerms().count { !hasPerm(it) }
            toast(if (left == 0) "সব অনুমতি হয়ে গেছে ✅"
                  else "আর $left টা বাকি — তালিকা থেকে আবার দিতে পারো।")
            // একবার অনুমতি দিলেই শেষ: নিজে থেকে সবসময় শোনা চালু
            if (hasPerm(Manifest.permission.RECORD_AUDIO) &&
                !VoiceService.isRunning()) {
                Prefs.setAlwaysListen(this, true)
                VoiceService.start(this)
                if (OverlayBubble.canShow(this)) OverlayBubble.show(this)
                toast("আয়েশা এখন সবসময় শুনছে — ঘুমিয়ে থাকলেও নাম ধরে ডাকলেই জাগবে।")
                refreshAll()
            }
            return
        }
        requestPermissions(arrayOf(next), 1001)
    }

    override fun onRequestPermissionsResult(requestCode: Int,
        permissions: Array<out String>, grantResults: IntArray) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshAll()
        if (hasPerm(Manifest.permission.RECORD_AUDIO)) {
            if (pendingListen) {
                pendingListen = false
                Prefs.setAlwaysListen(this, true)
                VoiceService.start(this)
                if (OverlayBubble.canShow(this)) OverlayBubble.show(this)
                toast("আয়েশা এখন সবসময় শুনছে — “আয়েশা” বলে ডাকো।")
                refreshAll()
            } else if (pendingOneShot) {
                pendingOneShot = false
                handler.postDelayed({ if (!VoiceService.isRunning()) toggleMic() }, 400)
            }
        }
        if (askingQueue) {
            // আগের ডায়ালগ পুরোপুরি বন্ধ হওয়ার পর পরেরটা
            handler.postDelayed({ askNextInQueue() }, 450)
        }
    }

    private fun accessibilityOn(): Boolean {
        val enabled = Settings.Secure.getString(contentResolver,
            Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES) ?: return false
        val me = ComponentName(this,
            AyeshaAccessibilityService::class.java).flattenToString()
        return enabled.split(':').any {
            it.equals(me, true) || it.startsWith("$packageName/")
        }
    }

    private fun notifListenerOn(): Boolean {
        val enabled = Settings.Secure.getString(contentResolver,
            "enabled_notification_listeners") ?: return false
        val me = ComponentName(this,
            AyeshaNotificationListener::class.java).flattenToString()
        return enabled.split(':').any {
            it.equals(me, true) || it.startsWith("$packageName/")
        }
    }

    private fun batteryExempt(): Boolean =
        getSystemService(PowerManager::class.java)
            .isIgnoringBatteryOptimizations(packageName)

    private fun deviceAdminOn(): Boolean {
        val dpm = getSystemService(DevicePolicyManager::class.java)
        return dpm.isAdminActive(
            ComponentName(this, AyeshaDeviceAdminReceiver::class.java))
    }

    private fun openAppInfo() {
        try {
            startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS,
                Uri.parse("package:$packageName"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            toast("উপরে ডানদিকে ⋮ → Allow restricted settings")
        } catch (e: Exception) {
            toast("Settings → Apps → Ayesha Remote খোলো।")
        }
    }

    /**
     * Restricted settings-এর সঠিক ক্রম (Pixel-এ যাচাই করা নিয়ম):
     * "Allow restricted settings" মেনুটা App info-তে তখনই আসে,
     * যখন আগে একবার ওই অনুমতি চালু করতে গিয়ে "denied" খেয়েছো।
     * তাই ধাপ: ১) আগে চালু করতে যাও ২) App info ⋮ ৩) আবার চালু করো।
     */
    private fun restrictedDialog(what: String, openSettings: () -> Unit) {
        AlertDialog.Builder(this)
            .setTitle("🔐 $what চালু করার ৩ ধাপ")
            .setMessage(
                "Play Store-এর বাইরে থেকে বসানো অ্যাপ বলে Android প্রথমে " +
                "আটকে দেয় (“App was denied access”)। এই ক্রমে করলেই খুলবে:\n\n" +
                "ধাপ ১: “১) আগে চালু করতে যাও” চাপো, তালিকা থেকে ‘$what’ " +
                "চালু করতে চেষ্টা করো। “denied / অনুমতি নেই” আসবে — ভয় নেই, " +
                "এটাই দরকার ছিল।\n\n" +
                "ধাপ ২: এই অ্যাপে ফিরে আবার এই বাটনে চাপ দিয়ে " +
                "“২) App info খোলো” চাপো → উপরে ডানদিকে ⋮ → " +
                "“Allow restricted settings” বেছে নাও (পিন/ফিঙ্গারপ্রিন্ট " +
                "চাইলে দাও)। এখন ⋮-তে ওই অপশনটা দেখা যাবে।\n\n" +
                "ধাপ ৩: আবার “১) আগে চালু করতে যাও” দিয়ে ‘$what’ চালু " +
                "করে দাও — এবার আর আটকাবে না ✅")
            .setPositiveButton("১) আগে চালু করতে যাও") { _, _ -> openSettings() }
            .setNeutralButton("২) App info খোলো") { _, _ -> openAppInfo() }
            .setNegativeButton("পরে করবো", null)
            .show()
    }

    private fun openOverlaySettings() {
        // সঠিক পেজ: এই অ্যাপের জন্যই "Display over other apps" টগল
        try {
            startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            toast("“Allow display over other apps” চালু করে দাও। " +
                "টগল ধূসর/বন্ধ থাকলে আগে App info → ⋮ → Allow restricted settings।")
        } catch (e: Exception) {
            try {
                startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION)
                    .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                toast("তালিকা থেকে ‘আয়েশা রিমোট’ বেছে চালু করে দাও।")
            } catch (e2: Exception) { openAppInfo() }
        }
    }

    private fun permItems(): List<PermItem> {
        val items = mutableListOf<PermItem>()
        fun runtime(icon: String, name: String, why: String, perm: String) =
            PermItem(icon, name, why, { hasPerm(perm) }) { askOne(perm) }
        items += runtime("🎤", "মাইক", "তোমার কথা শোনা",
            Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) items += runtime("🔔", "নোটিফিকেশন",
            "“শুনছি” ও অনুমতির বার্তা দেখানো",
            Manifest.permission.POST_NOTIFICATIONS)
        items += runtime("👥", "কন্ট্যাক্ট", "নাম ধরে কল/মেসেজ",
            Manifest.permission.READ_CONTACTS)
        items += runtime("📞", "কল করা", "তুমি বললে কল করা",
            Manifest.permission.CALL_PHONE)
        items += runtime("💬", "SMS পাঠানো", "তুমি বললে মেসেজ পাঠানো",
            Manifest.permission.SEND_SMS)
        items += runtime("📨", "SMS পড়া", "আসা মেসেজ পড়ে শোনানো",
            Manifest.permission.READ_SMS)
        items += runtime("📥", "SMS আসা টের পাওয়া", "নতুন মেসেজ এলে জানানো",
            Manifest.permission.RECEIVE_SMS)
        items += runtime("📷", "ক্যামেরা", "টর্চ ও ছবি",
            Manifest.permission.CAMERA)
        items += runtime("📍", "লোকেশন", "তুমি চাইলে জায়গা জানা",
            Manifest.permission.ACCESS_FINE_LOCATION)
        items += PermItem("🫧", "অন্য অ্যাপের উপর ভাসা",
            "Facebook-এ থাকলেও ছোট আয়েশা দেখা যাবে",
            { OverlayBubble.canShow(this) }) {
            if (OverlayBubble.canShow(this)) toast("আগেই চালু আছে ✅")
            else restrictedDialog("অন্য অ্যাপের উপর ভাসা") { openOverlaySettings() }
        }
        items += PermItem("🖐️", "আয়েশা হাত (Accessibility)",
            "WhatsApp-এ নিজে ট্যাপ করে মেসেজ পাঠানো",
            { accessibilityOn() }) {
            if (accessibilityOn()) toast("আগেই চালু আছে ✅")
            else restrictedDialog("আয়েশা হাত") {
                toast("Installed apps → ‘আয়েশা হাত’ বেছে চালু করে দাও।")
                try {
                    startActivity(Intent(
                        "android.settings.ACCESSIBILITY_DETAILS_SETTINGS")
                        .putExtra("android.provider.extra.ACCESSIBILITY_SERVICE_COMPONENT_NAME",
                            ComponentName(this,
                                AyeshaAccessibilityService::class.java)
                                .flattenToString())
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                } catch (e: Exception) {
                    startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
            }
        }
        items += PermItem("📩", "মেসেজ পড়ে শোনা",
            "নোটিফিকেশন এলে পড়ে শোনানো",
            { notifListenerOn() }) {
            if (notifListenerOn()) toast("আগেই চালু আছে ✅")
            else restrictedDialog("মেসেজ পড়ে শোনা") {
                toast("‘আয়েশা মেসেজ পড়বে’ চালু করে দাও।")
                try {
                    startActivity(Intent(
                        Settings.ACTION_NOTIFICATION_LISTENER_DETAIL_SETTINGS)
                        .putExtra(
                            Settings.EXTRA_NOTIFICATION_LISTENER_COMPONENT_NAME,
                            ComponentName(this,
                                AyeshaNotificationListener::class.java)
                                .flattenToString())
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                } catch (e: Exception) {
                    startActivity(Intent(
                        Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
                        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
                }
            }
        }
        items += PermItem("🔋", "ব্যাটারি সাশ্রয় থেকে ছাড়",
            "না হলে সবসময় শোনা বন্ধ হয়ে যেতে পারে",
            { batteryExempt() }) { requestBatteryExemption() }
        items += PermItem("💡", "আলো বদলানো",
            "মুখে বললে স্ক্রিনের আলো বদলানো",
            { Settings.System.canWrite(this) }) {
            if (Settings.System.canWrite(this)) toast("আগেই চালু আছে ✅")
            else startActivity(Intent(Settings.ACTION_MANAGE_WRITE_SETTINGS,
                Uri.parse("package:$packageName"))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        }
        items += PermItem("🔒", "ফোন লক করা",
            "“ফোন লক করো” বললে লক করে দেওয়া",
            { deviceAdminOn() }) {
            if (deviceAdminOn()) toast("আগেই চালু আছে ✅")
            else {
                val admin = ComponentName(this,
                    AyeshaDeviceAdminReceiver::class.java)
                startActivity(Intent(
                    DevicePolicyManager.ACTION_ADD_DEVICE_ADMIN)
                    .putExtra(DevicePolicyManager.EXTRA_DEVICE_ADMIN, admin)
                    .putExtra(DevicePolicyManager.EXTRA_ADD_EXPLANATION,
                        "তুমি ‘ফোন লক করো’ বললে আয়েশা ফোন লক করে দেবে।"))
            }
        }
        return items
    }

    private fun buildPermChecklist() {
        if (::permProgress.isInitialized) {
            val items = permItems()
            val done = items.count { it.granted() }
            permProgress.text = "অগ্রগতি: $done/${items.size} অনুমতি হয়ে গেছে" +
                if (done == items.size) " 🎉 সব শেষ!"
                else " — বাকি ${items.size - done}টা, নিচে ❌ গুলো একটা একটা করে দাও"
        }
        permBox.removeAllViews()
        for (item in permItems()) {
            val ok = item.granted()
            val row = LinearLayout(this).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
                setPadding(dp(12), dp(10), dp(12), dp(10))
                background = GradientDrawable().apply {
                    cornerRadius = dp(18).toFloat()
                    setColor(if (ok) Color.argb(255, 240, 253, 244)
                             else Color.argb(255, 250, 248, 255))
                    setStroke(dp(1), Color.argb(70, 255, 255, 255))
                }
                layoutParams = LinearLayout.LayoutParams(
                    LinearLayout.LayoutParams.MATCH_PARENT,
                    LinearLayout.LayoutParams.WRAP_CONTENT
                ).apply { topMargin = dp(8) }
            }
            val texts = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutParams = LinearLayout.LayoutParams(
                    0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
            }
            texts.addView(label("${if (ok) "✅" else "❌"} ${item.icon} ${item.name}",
                15.5f, bold = true, color = Color.rgb(30, 27, 75)).apply { setPadding(0, 0, 0, 0) })
            texts.addView(label(item.why, 13f,
                color = Color.argb(190, 70, 60, 100)).apply {
                setPadding(0, dp(2), 0, 0)
            })
            row.addView(texts)
            if (!ok) row.addView(smallButton("দাও") { item.action() })
            else row.addView(label("হয়ে গেছে", 13f, bold = true,
                color = Color.rgb(22, 163, 74)))
            permBox.addView(row)
        }
    }

    private fun requestBatteryExemption() {
        if (batteryExempt()) { toast("আগেই ছাড় দেওয়া আছে ✅"); return }
        try {
            toast("“Allow” চেপে দাও — তাহলেই আয়েশা ঘুমিয়ে পড়বে না।")
            startActivity(Intent(
                Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS,
                Uri.parse("package:$packageName")))
        } catch (e: Exception) {
            startActivity(Intent(
                Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        }
    }

    // ---------- বাকি কাজ (আগের মতোই) ----------

    private fun pickImage() {
        val intent = Intent(Intent.ACTION_GET_CONTENT).apply {
            type = "image/*"
            addCategory(Intent.CATEGORY_OPENABLE)
        }
        try { startActivityForResult(intent, 3001) }
        catch (e: Exception) { toast("ছবি বাছার ব্যবস্থা পেলাম না।") }
    }

    private fun makeAvatar(uri: Uri) {
        reply.text = "ছবি থেকে লাইভ ক্যারেক্টার বানাচ্ছি…"
        Thread {
            val name = "ক্যারেক্টার " + (AvatarMaker.listCharacters(this).size + 1)
            val msg = try { AvatarMaker.makeFromUri(this, uri, name) }
            catch (e: Exception) {
                "ছবিটা দিয়ে বানাতে পারলাম না। সাদা ব্যাকগ্রাউন্ডের পরিষ্কার ছবি দিয়ে আবার দেখো।"
            }
            handler.post { reply.text = msg; speak(msg); loadCharacterImage() }
        }.start()
    }

    private fun cycleCharacter() {
        val chars = AvatarMaker.listCharacters(this)
        if (chars.isEmpty()) {
            toast("আগে ‘আমার ছবি যোগ করো’ দিয়ে একটা ক্যারেক্টার বানাও।")
            return
        }
        val cur = AvatarMaker.currentCharacter(this)
        val next = chars[(chars.indexOf(cur) + 1) % chars.size]
        AvatarMaker.setCurrent(this, next)
        loadCharacterImage()
        toast("এখন ‘$next’ এসেছে।")
    }

    private fun loadCharacterImage() {
        val name = AvatarMaker.currentCharacter(this)
        if (name.isNotBlank()) {
            val f = AvatarMaker.frameFile(this, name, "idle")
            if (f.exists() && SafeImage.setFile(characterImg, f)) {
                animateCharacter(name)
                return
            }
        }
        SafeImage.setResource(characterImg, R.drawable.ayesha)
    }

    private var animating = ""
    private fun animateCharacter(name: String) {
        if (animating == name) return
        animating = name
        val frames = listOf("idle", "sway1", "idle", "blink", "idle", "sway2")
        var i = 0
        val tick = object : Runnable {
            override fun run() {
                if (animating != name || isFinishing) return
                val f = AvatarMaker.frameFile(this@MainActivity, name,
                    frames[i % frames.size])
                if (f.exists()) SafeImage.setFile(characterImg, f)
                i++
                handler.postDelayed(this,
                    if (frames[(i - 1) % frames.size] == "blink") 220 else 900)
            }
        }
        handler.postDelayed(tick, 900)
    }

    private fun handleShareIntent(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND &&
            intent.type?.startsWith("image/") == true) {
            @Suppress("DEPRECATION")
            val uri = intent.getParcelableExtra<Uri>(Intent.EXTRA_STREAM)
            if (uri != null) makeAvatar(uri)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleShareIntent(intent)
    }

    private fun quick(action: String, confirm: Boolean = false) {
        Thread {
            val msg = try {
                val res = PcClient.quick(this, action, confirm)
                res.optString("message", res.optString("reply", "হয়ে গেছে।"))
            } catch (e: Exception) {
                "কম্পিউটার এখন বন্ধ বা জোড়া লাগানো নেই।"
            }
            handler.post { reply.text = msg; speak(msg); refreshAll() }
        }.start()
    }

    private fun runCommand(cmd: String) {
        status.text = "কাজ করছি…"
        Thread {
            val msg = try { CommandRouter.handle(this, cmd) }
            catch (e: Exception) { "দুঃখিত, সমস্যা হলো।" }
            handler.post { reply.text = msg; speak(msg); refreshAll() }
        }.start()
    }

    @Deprecated("framework result")
    override fun onActivityResult(requestCode: Int, resultCode: Int,
                                  data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (requestCode == 2001) {
            val best = if (resultCode == RESULT_OK) data?.getStringArrayListExtra(
                RecognizerIntent.EXTRA_RESULTS)?.firstOrNull() else null
            if (!best.isNullOrBlank()) runCommand(best)
            else if (resultCode != RESULT_OK) fallbackListen()
        }
        if (requestCode == 3001 && resultCode == RESULT_OK) {
            data?.data?.let { makeAvatar(it) }
        }
    }

    /**
     * একটাই মাইক বাটন, টগল: একবার চাপলে ON হয়ে থাকে, আবার চাপলে OFF।
     * বারবার চাপলেও বারবার "শুনছি শুনছি" বলবে না (debounce + অবস্থা যাচাই)।
     */
    /** v2.0: এক চাপে ভয়েসের সব যাচাই — বাংলায় রিপোর্ট দেখায় */
    private fun voiceSelfTest() {
        val sb = StringBuilder()
        val mic = hasPerm(Manifest.permission.RECORD_AUDIO)
        sb.append(if (mic) "✅ মাইক অনুমতি: দেওয়া আছে\n"
                  else "❌ মাইক অনুমতি: নেই — 🎤 বাটন চেপে Allow দাও\n")
        val avail = try {
            android.speech.SpeechRecognizer.isRecognitionAvailable(this)
        } catch (e: Exception) { false }
        sb.append(if (avail) "✅ Speech recognizer: আছে\n"
                  else "❌ Speech recognizer: পাওয়া যাচ্ছে না\n")
        val services = try {
            packageManager.queryIntentServices(
                Intent("android.speech.RecognitionService"), 0)
                .map { it.serviceInfo.packageName }
        } catch (e: Exception) { emptyList() }
        sb.append("🎙️ Recognizer service: " +
            (if (services.isEmpty()) "একটাও নেই ❌"
             else services.joinToString(", ")) + "\n")
        try {
            val am = getSystemService(android.media.AudioManager::class.java)
            sb.append(if (am?.isMicrophoneMute == true)
                "🔇 মাইক mute ছিল — খুলে দিলাম ✅\n"
                else "✅ মাইক mute নয়\n")
            if (am?.isMicrophoneMute == true) am.isMicrophoneMute = false
            sb.append("🔊 অডিও মোড: " + when (am?.mode) {
                android.media.AudioManager.MODE_IN_COMMUNICATION ->
                    "কল চলছে (কল শেষ হলে ভালো শুনবে)"
                android.media.AudioManager.MODE_IN_CALL -> "ফোন কল চলছে"
                else -> "স্বাভাবিক ✅" } + "\n")
        } catch (e: Exception) {}
        sb.append(if (VoiceService.isRunning()) "👂 শোনা: চালু আছে\n"
                  else "🌙 শোনা: বন্ধ — 🎤 বাটন চাপো\n")
        sb.append("\nএবার বলো: “ফেসবুক খোলো” — উপরে “তুমি: …” বাক্সে " +
            "তোমার কথা উঠলেই বুঝবে শুনছে।")
        if (!mic) { pendingListen = true; askOne(Manifest.permission.RECORD_AUDIO) }
        else if (!VoiceService.isRunning()) {
            Prefs.setAlwaysListen(this, true); VoiceService.start(this)
        }
        AlertDialog.Builder(this)
            .setTitle("🩺 ভয়েস টেস্ট")
            .setMessage(sb.toString())
            .setPositiveButton("ঠিক আছে", null)
            .show()
        refreshAll()
    }

    private fun toggleMic() {
        val now = System.currentTimeMillis()
        if (now - lastMicTap < 900) return
        lastMicTap = now
        if (VoiceService.isRunning()) {
            Prefs.setAlwaysListen(this, false)
            VoiceService.stop(this)
            OverlayBubble.hide()
            reply.text = "🌙 মাইক OFF — আয়েশা ঘুমিয়ে গেল। আবার চাপলেই জাগবে।"
            toast("মাইক OFF")
            refreshAll()
            return
        }
        if (!hasPerm(Manifest.permission.RECORD_AUDIO)) {
            pendingListen = true
            toast("মাইকের অনুমতিটা দিলেই নিজে থেকে ON হয়ে যাবে।")
            askOne(Manifest.permission.RECORD_AUDIO)
            return
        }
        Prefs.setAlwaysListen(this, true)
        VoiceService.start(this)
        if (OverlayBubble.canShow(this)) OverlayBubble.show(this)
        // v1.8: ON করার পর "শুনতেছি" বলতে গিয়ে recognizer cancel হয়ে
        // প্রথম নির্দেশটাই হারিয়ে যেত — এখন সরাসরি শোনে, সাথে সাথে বলা যায়
        reply.text = "👂 মাইক ON — এখনই বলো, যেমন ‘ফেসবুক খোলো’ বা ‘মন খারাপ’। বন্ধ করতে আবার চাপো।"
        Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
        handler.postDelayed({
            if (!VoiceService.isRunning()) {
                reply.text = "⚠️ শোনা চালু হয়নি: " + Prefs.voiceStatus(this)
                toast("শোনা চালু হয়নি — আবার 🎤 চাপো")
            }
            refreshAll()
        }, 1500)
        refreshAll()
    }

    private fun fallbackListen() {
        // একবারের শোনার জানালা না খুললে সবসময়-শোনা চালু করে দাও
        Prefs.setAlwaysListen(this, true)
        VoiceService.start(this)
        reply.text = "👂 শুনছি… এখনই নির্দেশ দাও।"
        refreshAll()
    }

    private fun speak(text: String) { VoiceService.instance?.speak(text) }

    private fun toast(text: String) =
        Toast.makeText(this, text, Toast.LENGTH_LONG).show()

    private fun refreshAll() {
        if (!::status.isInitialized || !::dashChips.isInitialized || !::reply.isInitialized) return
        val listening = VoiceService.isRunning()
        if (::micOrb.isInitialized) {
            micOrb.text = if (listening) "👂" else "🎤"
            micOrb.background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                if (listening) intArrayOf(Color.rgb(16, 185, 129),
                    Color.rgb(5, 150, 105), Color.rgb(59, 130, 246))
                else intArrayOf(Color.rgb(236, 72, 153),
                    Color.rgb(168, 85, 247), Color.rgb(59, 130, 246))
            ).apply { shape = GradientDrawable.OVAL }
            micLabel.text = if (listening)
                "🟢 ON — আয়েশা শুনছে · বন্ধ করতে আবার চাপো"
            else "🎤 একবার চাপো = ON · আবার চাপো = OFF"
        }
        status.text = if (listening) "👂 আয়েশা শুনছে — “আয়েশা” বলে ডাকো"
                      else "🌙 আয়েশা এখন ঘুমিয়ে আছে"
        // ড্যাশবোর্ড চিপ
        dashChips.removeAllViews()
        val pcOk = PcClient.configured(this) && CommandRouter.pcOnline
        val chips = listOf(
            (if (listening) "👂 শুনছে" else "👂 শুনছে না") to listening,
            (when {
                !PcClient.configured(this) -> "🖥️ PC জোড়া নেই"
                CommandRouter.pcOnline -> "🖥️ PC অনলাইন"
                else -> "🖥️ PC অফলাইন"
            }) to pcOk,
            (if (OverlayBubble.canShow(this)) "🫧 ভাসা চালু"
             else "🫧 ভাসা বন্ধ") to OverlayBubble.canShow(this),
            (if (accessibilityOn()) "🖐️ হাত চালু"
             else "🖐️ হাত বন্ধ") to accessibilityOn())
        val row1 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER
        }
        val row2 = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER
        }
        chips.forEachIndexed { i, (t, ok) ->
            (if (i < 2) row1 else row2).addView(chip(t, ok))
        }
        dashChips.orientation = LinearLayout.VERTICAL
        dashChips.addView(row1); dashChips.addView(row2)
        val last = Prefs.lastReply(this)
        if (last.isNotBlank() && reply.text.isNullOrBlank()) reply.text = last
        if (::permBox.isInitialized) buildPermChecklist()
        if (::nextPermBtn.isInitialized) {
            val next = permItems().firstOrNull { !it.granted() }
            nextPermBtn.text = if (next == null)
                "✅ সব অনুমতি হয়ে গেছে — আয়েশা তৈরি!"
            else "▶️ পরের অনুমতি: ${next.icon} ${next.name}"
        }
    }
}
