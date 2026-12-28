package com.arafat.ayesha.remote

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.media.AudioAttributes
import android.media.AudioFocusRequest
import android.media.AudioManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.os.PowerManager
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import java.util.Locale

/**
 * সবসময় শোনা: স্ক্রিন বন্ধ/লক থাকলেও "আয়েশা" ডাক শুনে
 * "বলো, শুনতেছি" বলে, তারপর নির্দেশ শুনে কাজ করে।
 * PC না থাকলেও ফোনের কাজ চলে; PC এলে নিজে জুড়ে সিঙ্ক করে।
 */
class VoiceService : Service(), RecognitionListener, TextToSpeech.OnInitListener {

    private var recognizer: SpeechRecognizer? = null
    private var tts: TextToSpeech? = null
    private var wakeLock: PowerManager.WakeLock? = null
    private val handler = Handler(Looper.getMainLooper())
    private var listeningForCommand = false
    @Volatile var conversationActive = false  // জাগার পর বন্ধ না বলা পর্যন্ত সক্রিয়
    private var speaking = false
    private var destroyed = false
    private var pcCheckCount = 0
    // ---- বিপ বন্ধ (v1.2): Google recognizer-এর অন/অফ "টুডুং" শব্দ
    // Pixel-এ MUSIC/SYSTEM ছাড়াও NOTIFICATION/RING স্ট্রিমে বাজতে পারে,
    // তাই চারটাই মিউট করি। আগের ভলিউম মনে রেখে ঠিকমতো ফিরিয়ে দিই।
    // শোনার পুরো সময় মিউট থাকে; আয়েশা কথা বলার আগে (cancel-এর বিপ
    // শেষ হওয়ার পর) restore হয়, যাতে TTS শোনা যায়।
    private var beepMuted = false
    private val savedVolumes = mutableMapOf<Int, Int>()
    private val beepStreams = intArrayOf(
        AudioManager.STREAM_SYSTEM,
        AudioManager.STREAM_NOTIFICATION,
        AudioManager.STREAM_RING
    )
    private fun muteBeeps(mute: Boolean) {
        try {
            val am = getSystemService(AudioManager::class.java) ?: return
            if (mute && !beepMuted) {
                for (stream in beepStreams) {
                    savedVolumes[stream] = am.getStreamVolume(stream)
                    // ADJUST_MUTE কিছু ফোনে কাজ করে না; সরাসরি 0 করি
                    am.setStreamVolume(stream, 0, 0)
                    am.adjustStreamVolume(stream, AudioManager.ADJUST_MUTE, 0)
                }
                beepMuted = true
            } else if (!mute && beepMuted) {
                for (stream in beepStreams) {
                    am.adjustStreamVolume(stream, AudioManager.ADJUST_UNMUTE, 0)
                    val v = savedVolumes[stream]
                    am.setStreamVolume(stream, if (v != null && v > 0) v else am.getStreamMaxVolume(stream)*2/3, 0)
                }
                savedVolumes.clear()
                beepMuted = false
            }
        } catch (e: Exception) {}
    }

    // restart-loop রোধ: ইতিমধ্যে শুনতে থাকলে আবার start নয়
    @Volatile private var recognizerActive = false
    @Volatile private var lastStartAt = 0L
    private var errorStreak = 0
    private var recogLang = "bn-BD"
    private var langTried = 0
    // v1.8: নীরবতা ভাঙা — শেষ callback কখন, error কতবার, প্রজন্ম গণনা
    @Volatile private var lastCallbackAt = 0L
    @Volatile private var listenGen = 0
    private var lastErrorNoticeAt = 0L
    private var lastRmsStatusAt = 0L
    private var pendingRestart = false
    private var audioFocus: AudioFocusRequest? = null
    // v2.0: কোন recognizer service ব্যবহার হচ্ছে — বারবার fail করলে
    // পরেরটায় ঘুরে যাই (Pixel-এ Google app / Speech Services দুটোই থাকে)
    private var recogComponents: List<ComponentName> = emptyList()
    private var recogIndex = 0

    private fun findRecognizerComponents(): List<ComponentName> {
        return try {
            val intent = Intent("android.speech.RecognitionService")
            val services = packageManager.queryIntentServices(intent, 0)
            val comps = services.map {
                ComponentName(it.serviceInfo.packageName, it.serviceInfo.name) }
            // Google-এরগুলো আগে, বাকিগুলো পরে
            comps.sortedByDescending {
                when {
                    it.packageName.contains("googlequicksearchbox") -> 3
                    it.packageName == "com.google.android.tts" -> 2
                    it.packageName.contains("google") -> 1
                    else -> 0
                }
            }
        } catch (e: Exception) { emptyList() }
    }

    private fun makeRecognizer(): SpeechRecognizer {
        if (recogComponents.isEmpty()) recogComponents = findRecognizerComponents()
        val comp = recogComponents.getOrNull(recogIndex)
        return try {
            if (comp != null) SpeechRecognizer.createSpeechRecognizer(this, comp)
            else if (SpeechRecognizer.isRecognitionAvailable(this))
                SpeechRecognizer.createSpeechRecognizer(this)
            else if (Build.VERSION.SDK_INT >= 31 &&
                SpeechRecognizer.isOnDeviceRecognitionAvailable(this))
                SpeechRecognizer.createOnDeviceSpeechRecognizer(this)
            else SpeechRecognizer.createSpeechRecognizer(this)
        } catch (e: Exception) {
            SpeechRecognizer.createSpeechRecognizer(this)
        }
    }

    private fun rotateRecognizer() {
        if (recogComponents.isEmpty()) recogComponents = findRecognizerComponents()
        if (recogComponents.size > 1)
            recogIndex = (recogIndex + 1) % recogComponents.size
        try { recognizer?.destroy() } catch (e: Exception) {}
        recognizer = null
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        instance = this
        // v2.0: যে ভাষায় শেষবার সফলভাবে শুনেছে, সেটাই মনে রাখি
        recogLang = getSharedPreferences("ayesha_voice", MODE_PRIVATE)
            .getString("recog_lang", "bn-BD") ?: "bn-BD"

        try { tts = TextToSpeech(this, this) } catch (e: Throwable) { tts = null }
        val pm = getSystemService(PowerManager::class.java)
        wakeLock = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "ayesha:listen")
        wakeLock?.setReferenceCounted(false)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // v1.6: মাইক অনুমতি না থাকলে FGS(microphone) SecurityException দিয়ে
        // পুরো অ্যাপ crash করত — এখন নিরাপদে থামে, অ্যাপ খোলে।
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            Prefs.setVoiceStatus(this,
                "❌ মাইক অনুমতি নেই — অ্যাপে 🎤 বাটন চেপে Allow দাও")
            try { stopSelf() } catch (e: Throwable) {}
            return START_NOT_STICKY
        }
        try {
        startForegroundWithNotification("আয়েশা শুনছে 👂",
            "“আয়েশা” বললেই সাড়া দেবে।")
        if (wakeLock?.isHeld != true) wakeLock?.acquire(12 * 60 * 60 * 1000L)
        conversationActive = true
        stabilizeAudioRouting()
        VoicePrint.startMonitor(this) // v2.6: নয়েজ বাদ + শুধু আরাফাতের কণ্ঠ
        Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
        OverlayBubble.show(this)
        Thread { try { PhoneActions.indexApps(this) } catch (e: Exception) {} }.start()
        startListening()
        schedulePcCheck()
        scheduleApprovalCheck()
        } catch (e: Throwable) {
            Prefs.setVoiceStatus(this,
                "❌ শোনা চালু হলো না (${e.javaClass.simpleName}) — আবার 🎤 চাপো")
            try { stopSelf() } catch (_: Throwable) {}
            return START_NOT_STICKY
        }
        return START_STICKY
    }

    override fun onDestroy() {
        destroyed = true
        handler.removeCallbacksAndMessages(null)
        try { recognizer?.destroy() } catch (e: Exception) {}
        try { tts?.shutdown() } catch (e: Exception) {}
        if (wakeLock?.isHeld == true) wakeLock?.release()
        OverlayBubble.hide()
        VoicePrint.stopMonitor()
        VoicePrint.speakingNow = false
        muteBeeps(false)
        try {
            focusHeld = false
            audioFocus?.let {
                getSystemService(AudioManager::class.java)?.abandonAudioFocusRequest(it)
            }
        } catch (e: Exception) {}
        if (instance === this) instance = null
        super.onDestroy()
    }

    // ------------------------------------------------------------ TTS
    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            val bn = Locale("bn", "BD")
            if (tts?.isLanguageAvailable(bn) ?: -1 >= 0) tts?.language = bn
            else tts?.language = Locale("bn", "IN")
            // v2.4: সুন্দর মেয়েলি কণ্ঠ মডেল (Voices.kt) — ছেলেলি
            // কণ্ঠ বাদ, pitch-এ মিষ্টি ভাব; "ভয়েস বদলাও"য়ে মডেল বদলায়
            Voices.apply(this, tts)
            // কথা যেন মিউট করা স্ট্রিমে না যায়
            try {
                tts?.setAudioAttributes(AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA) // v2.5: ASSISTANT usage Pixel-এ উপরের (earpiece) স্পিকারে নিয়ে যেত — MEDIA-তে দুই স্পিকারই স্থির
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build())
            } catch (e: Exception) {}
            tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
                override fun onStart(id: String?) {}
                // v2.6 মসৃণ একটানা কথা: বাক্য ধরে ধরে queue-এ বলি,
                // শেষ বাক্য শেষ হলেই কেবল থামি — মাঝখানে হঠাৎ থামে না
                override fun onDone(id: String?) {
                    if (id == lastUtteranceId) finishSpeaking() }
                @Deprecated("old") override fun onError(id: String?) {
                    if (id == lastUtteranceId) finishSpeaking() }
                override fun onError(id: String?, code: Int) {
                    if (id == lastUtteranceId) finishSpeaking() }
            })
        }
    }

    private var speakToken = 0
    @Volatile private var spokenText = ""
    @Volatile private var speakStartedAt = 0L
    // v2.3 self-echo suppression: শেষ কয়েকটা TTS বাক্য মনে রাখি;
    // কথা শেষের পরেও ২.৮ সেকেন্ড guard — নিজের কণ্ঠের শেষ অংশ
    // recognizer শুনে সেটাকেই কমান্ড ভাবত (v2.2-এর মূল বাগ:
    // speaking=false হলেই echo সরাসরি onHeard-এ যেত)।
    private val ttsHistory = ArrayDeque<Pair<Long,String>>()
    @Volatile private var echoGuardUntil = 0L
    private fun rememberTts(text: String) {
        synchronized(ttsHistory) {
            ttsHistory.addLast(System.currentTimeMillis() to text)
            while (ttsHistory.size > 6) ttsHistory.removeFirst()
        }
    }
    private fun recentTtsTokens(): Set<String> {
        val cutoff = System.currentTimeMillis() - 30000
        val out = mutableSetOf<String>()
        synchronized(ttsHistory) {
            for ((at, txt) in ttsHistory) if (at >= cutoff)
                out += Fuzzy.normalize(txt).split(" ").filter { it.length > 1 }
        }
        if (spokenText.isNotBlank())
            out += Fuzzy.normalize(spokenText).split(" ").filter { it.length > 1 }
        return out
    }
    // v2.1 barge-in: সে বলার মাঝে তুমি বললে থেমে শুনবে
    private fun isEcho(heard: String): Boolean {
        val norm = Fuzzy.normalize(heard)
        val words = norm.split(" ").filter { it.length > 1 }
        if (words.isEmpty()) return true
        // নিজের বলা অতীত-রূপ কখনো ব্যবহারকারীর নির্দেশ নয়
        if (listOf("দিলাম", "দিয়েছি", "হয়ে গেছে", "করলাম", "খুলে দিলাম",
                "শুনতেছি", "ঘুমিয়ে গেলাম").any { norm.contains(it) }) return true
        val spoken = recentTtsTokens()
        if (spoken.isEmpty()) return false
        fun matches(w: String) = w in spoken || spoken.any { sp ->
            sp.length >= 4 && w.length >= 4 &&
                Fuzzy.levenshtein(w, sp) <= 1 }
        val matched = words.count { matches(it) }
        val novel = words.filter { !matches(it) }
        val ratio = matched.toFloat() / words.size
        // v2.3: আগের নিয়মে ২টা নতুন শব্দ হলেই echo নয় ধরা হতো —
        // TTS-এর ভুল transcription-এই ২টা "নতুন" শব্দ এসে নিজের
        // কণ্ঠই কমান্ড হয়ে যেত। এখন অনুপাত দেখি: অর্ধেকের বেশি
        // মিললেই echo। সত্যি barge-in-এ বেশিরভাগ শব্দই নতুন থাকে।
        if (ratio >= 0.45f) return true
        if (novel.size < 2) return true
        // wake word + নতুন নির্দেশ থাকলে সেটা ব্যবহারকারীই
        if (isWakeWord(heard) && novel.size >= 2) return false
        return ratio >= 0.34f && novel.size < 3
    }
    private fun bargeIn(heard: String, final: Boolean) {
        try { tts?.stop() } catch (e: Exception) {}
        speaking = false; VoicePrint.speakingNow = false
        speakToken++; echoGuardUntil = 0L
        conversationActive = true
        Prefs.setVoiceStatus(this, "✋ থামলাম, শুনছি…")
        val cmd = stripWake(heard)
        if (final && cmd.length > 2) runCommand(cmd)
        else if (final) restartLater(300)
        // partial হলে recognizer চলতেই থাকে, final-এ নির্দেশ যাবে
    }
    private var speakThenListen = false
    @Volatile private var lastUtteranceId = "ayesha"
    @Volatile private var enrollAfterSpeak = false
    private fun finishSpeaking() {
        handler.post {
            if (!speaking) return@post
            speaking = false
            VoicePrint.speakingNow = false
            if (enrollAfterSpeak) {
                enrollAfterSpeak = false
                startEnroll()
                return@post
            }
            speakToken++
            echoGuardUntil = System.currentTimeMillis() + 2800
            if (!destroyed) {
                listeningForCommand = speakThenListen
                pendingRestart = false
                startListening()
            }
        }
    }

    fun speak(text: String, thenListenCommand: Boolean = false) {
        Prefs.setLastReply(this, text)
        speaking = true
        VoicePrint.speakingNow = true
        spokenText = text; speakStartedAt = System.currentTimeMillis()
        rememberTts(text)
        speakThenListen = thenListenCommand
        // barge-in: recognizer বন্ধ করি না — বলার মাঝেও শুনতে থাকে
        // cancel-এর শেষ-বিপটা মিউট অবস্থাতেই শেষ হতে দিই, তারপর
        // ভলিউম ফিরিয়ে কথা বলি — নইলে বিপটা শোনা যেত (v1.1-এর বাগ)
        handler.postDelayed({
            if (destroyed) return@postDelayed
            // v2.5: বিপ-মিউট পুরো session জুড়ে থাকে; প্রতি কথায়
            // stream mute/unmute করলেই রাউটিং বদলাতো। TTS MEDIA
            // usage-এ, মিউট করা stream-এ যায় না।
            // মিডিয়া ভলিউম 0 থাকলে উত্তর শোনাই যেত না — অন্তত ৩০%
            try {
                val am = getSystemService(AudioManager::class.java)
                val max = am.getStreamMaxVolume(AudioManager.STREAM_MUSIC)
                if (am.getStreamVolume(AudioManager.STREAM_MUSIC) == 0) {
                    // হঠাৎ জোরে নয় — ধীরে ধীরে ভলিউম তুলি
                    val target = max * 3 / 10
                    for (step in 1..3) handler.postDelayed({
                        try { am.setStreamVolume(AudioManager.STREAM_MUSIC,
                            maxOf(1, target * step / 3), 0) }
                        catch (e: Exception) {}
                    }, step * 220L)
                }
            } catch (e: Exception) {}
            Voices.apply(this, tts)
            Prefs.setVoiceStatus(this, "🔊 আয়েশা বলছে… (মাঝে বললেই থামবে)")
            handler.postDelayed({ if (speaking && !destroyed) startListening(allowSpeaking = true) }, 200)
            // v2.6: লম্বা উত্তর বাক্য ধরে ধরে একটানা — হঠাৎ থামা নেই,
            // প্রতিটা বাক্যে একই ভলিউম (হঠাৎ জোরে/আস্তে নয়)
            val chunks = splitSentences(text)
            lastUtteranceId = "ayesha_${chunks.size - 1}"
            var r = TextToSpeech.SUCCESS
            chunks.forEachIndexed { idx, chunk ->
                val params = Bundle()
                params.putFloat(TextToSpeech.Engine.KEY_PARAM_VOLUME, 0.92f)
                val mode = if (idx == 0) TextToSpeech.QUEUE_FLUSH
                    else TextToSpeech.QUEUE_ADD
                val res = tts?.speak(chunk, mode, params, "ayesha_$idx")
                if (idx == 0 && res != null) r = res
            }
            if (r == TextToSpeech.ERROR || tts == null) {
                // TTS তৈরি না হলে আবার বানিয়ে আরেকবার চেষ্টা
                tts = TextToSpeech(this, this)
                handler.postDelayed({
                    lastUtteranceId = "ayesha_0"
                    tts?.speak(text, TextToSpeech.QUEUE_FLUSH, Bundle(), "ayesha_0")
                }, 1200)
            }
        }, 180)
        // আসল শেষ utterance callback-এ; এটা শুধু নিরাপত্তা-জাল
        val token = ++speakToken
        val waitMs = (2500 + text.length * 90).toLong().coerceAtMost(30000)
        handler.postDelayed({
            if (token == speakToken && speaking) finishSpeaking()
        }, waitMs)
    }

    /** বাক্যে ভাগ (। ! ? .), খুব লম্বা বাক্য কমায় ভাগ — একটানা বলার জন্য। */
    private fun splitSentences(text: String): List<String> {
        val parts = text.split(Regex("(?<=[।!?])\\s+|(?<=\\.)\\s+(?=[A-Z\u0980-\u09FF])"))
            .map { it.trim() }.filter { it.isNotBlank() }
        val out = mutableListOf<String>()
        for (part in parts.ifEmpty { listOf(text) }) {
            var rest = part
            while (rest.length > 190) {
                val cut = rest.lastIndexOfAny(charArrayOf(',', '،', ' '), 190)
                    .takeIf { it > 80 } ?: 190
                out.add(rest.substring(0, cut).trim())
                rest = rest.substring(cut).trim()
            }
            if (rest.isNotBlank()) out.add(rest)
        }
        return out.ifEmpty { listOf(text) }
    }

    /** v2.6: কণ্ঠ শেখানো — recognizer থামিয়ে ৮ সেকেন্ড শুনি। */
    fun startEnroll() {
        recognizerActive = false
        listenGen++
        try { recognizer?.cancel() } catch (e: Exception) {}
        Prefs.setVoiceStatus(this,
            "🎙️ কণ্ঠ শেখাচ্ছি — বলো: আয়েশা, আমি আরাফাত, আমার কথা শোনো (৩ বার)")
        Thread {
            val result = VoicePrint.enroll(this) { status ->
                handler.post { Prefs.setVoiceStatus(this, status) } }
            handler.post {
                if (!destroyed) {
                    speak(result, thenListenCommand = true)
                }
            }
        }.start()
    }

    /** v2.5: অডিও রাউটিং একবার স্থির করি — MODE_NORMAL, earpiece/
     *  communication device নয়, যাতে মাইক আবার খুললেও শব্দ উপরের
     *  আর নিচের স্পিকারের মধ্যে বদলাতে না থাকে। */
    private fun stabilizeAudioRouting() {
        try {
            val am = getSystemService(AudioManager::class.java) ?: return
            if (am.mode != AudioManager.MODE_NORMAL)
                am.mode = AudioManager.MODE_NORMAL
            @Suppress("DEPRECATION")
            if (am.isSpeakerphoneOn) am.isSpeakerphoneOn = false
            if (Build.VERSION.SDK_INT >= 31) {
                try { am.clearCommunicationDevice() } catch (e: Exception) {}
            }
            if (am.isMicrophoneMute) am.isMicrophoneMute = false
        } catch (e: Exception) {}
    }

    // ------------------------------------------------------ শোনা লুপ
    @Volatile private var focusHeld = false
    private fun requestAudioFocus(): Boolean {
        // v2.5: focus একবারই নিই, প্রতি restart-এ নয় — বারবার
        // focus/mic খোলাই dual-speaker টপ/বটম সুইচিংয়ের কারণ ছিল।
        if (focusHeld) return true
        return try {
            val am = getSystemService(AudioManager::class.java) ?: return true
            val req = AudioFocusRequest.Builder(
                AudioManager.AUDIOFOCUS_GAIN_TRANSIENT_MAY_DUCK)
                .setAudioAttributes(AudioAttributes.Builder()
                    .setUsage(AudioAttributes.USAGE_MEDIA) // v2.5: ASSISTANT usage Pixel-এ উপরের (earpiece) স্পিকারে নিয়ে যেত — MEDIA-তে দুই স্পিকারই স্থির
                    .setContentType(AudioAttributes.CONTENT_TYPE_SPEECH)
                    .build())
                .build()
            audioFocus = req
            val granted = am.requestAudioFocus(req) ==
                AudioManager.AUDIOFOCUS_REQUEST_GRANTED
            focusHeld = granted
            granted
        } catch (e: Exception) { true }
    }

    private fun startListening(allowSpeaking: Boolean = false) {
        if (destroyed || (speaking && !allowSpeaking)) { pendingRestart = true; return }
        if (recognizerActive) return  // ইতিমধ্যে শুনছে — আবার চালু মানেই বিপ
        if (checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            Prefs.setVoiceStatus(this,
                "❌ মাইক অনুমতি নেই — অ্যাপে 🎤 বাটন চেপে Allow দাও")
            updateNotification("আয়েশা শুনতে পারছে না",
                "মাইক অনুমতি দিলেই শুনবে।")
            restartLater(10000)
            return
        }
        recognizerActive = true
        lastStartAt = System.currentTimeMillis()
        lastCallbackAt = lastStartAt
        val gen = ++listenGen
        muteBeeps(true)
        handler.post {
            if (gen != listenGen || destroyed || (speaking && !allowSpeaking)) {
                if (gen == listenGen) recognizerActive = false
                return@post
            }
            try {
                // v2.0: মাইক mute থাকলে খুলে দিই; audio focus না পেলেও
                // শোনা থামাই না — recognizer নিজে চেষ্টা করবে। আগে focus
                // না পেলেই ৪ সেকেন্ড করে আটকে থাকত, কথা শোনাই হতো না।
                try {
                    val am = getSystemService(AudioManager::class.java)
                    if (am?.isMicrophoneMute == true) am.isMicrophoneMute = false
                } catch (e: Exception) {}
                requestAudioFocus()
                if (recognizer == null) {
                    // v2.0: নির্দিষ্ট Google recognizer component ধরে বানাই;
                    // fail করলে rotateRecognizer() পরের service-এ যায়।
                    recognizer = makeRecognizer()
                    recognizer?.setRecognitionListener(this)
                }
                val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                        RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE, recogLang)
                    putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, recogLang)
                    putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                    putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 3)
                    putExtra(RecognizerIntent.EXTRA_CALLING_PACKAGE, packageName)
                    putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, false)
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 700L)
                    // v1.8: আগে ৮ সেকেন্ড minimum + ৫ সেকেন্ড নীরবতা ছিল —
                    // উত্তর আসতে এত দেরি হতো যে মনে হতো সাড়াই দিচ্ছে না।
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 2300L) // v2.6: মাঝে থামলেও কথা কেটে যায় না
                    putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 1500L)
                }
                recognizer?.startListening(intent)
                if (!speaking) Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
            } catch (e: Exception) {
                recognizerActive = false
                Prefs.setVoiceStatus(this,
                    "⚠️ শুনতে সমস্যা (${e.javaClass.simpleName}) — আবার চেষ্টা করছি")
                try { recognizer?.destroy() } catch (_: Exception) {}
                recognizer = null
                restartLater(2500)
            }
        }
    }

    private var restartToken = 0
    private fun restartLater(ms: Long) {
        if (destroyed) return
        if (speaking) { handler.postDelayed({
            if (speaking && !destroyed) startListening(allowSpeaking = true) }, ms); return }
        val token = ++restartToken
        handler.postDelayed({
            if (token == restartToken) startListening()
        }, ms)
    }

    // v2.2 wake logic: ঘুমন্ত (off) অবস্থায় শুধু নাম ধরে ডাকলেই
    // জাগবে — "আয়েশা", "আয়েশা ওঠো", "আয়েশা শোনো" (recognizer-এর
    // রূপ আইশা/উঠো/শুনোসহ), কিংবা একা "শোনো"/"ওঠো"। অন্য সব
    // নির্দেশ ঘুমন্ত অবস্থায় উপেক্ষা। জেগে (on) থাকলে সব শোনে।
    private fun isWakeWord(text: String): Boolean {
        val t = Fuzzy.normalize(text)
        if (listOf("আয়েশা", "আইশা", "ayesha", "aisha")
            .any { t.contains(it) }) return true
        return t in setOf("শোনো", "ওঠো", "এই শোনো", "এই ওঠো")
    }

    private fun isStopPhrase(text: String): Boolean {
        val t = text.lowercase()
        return listOf("বন্ধ হয়ে যাও", "শোনা বন্ধ", "ঘুমিয়ে যাও",
            "এখন ঘুমাও", "তুমি ঘুমাও", "ঘুমাতে যাও",
            "stop listening").any { t.contains(it) }
    }

    private fun wakeUp(rest: String) {
        conversationActive = true
        lastInteraction = System.currentTimeMillis()
        OverlayBubble.pulse()
        if (rest.length > 3 && !isStopPhrase(rest)) runCommand(rest)
        else speak("শুনতেছি", thenListenCommand = true)
    }

    private fun goToSleep() {
        conversationActive = false
        listeningForCommand = false
        speak("ঠিক আছে, ঘুমিয়ে গেলাম। আবার ডাকলেই জাগবো।")
    }

    private fun stripWake(text: String): String = text
        .replace(Regex("(?i)হেই\\s*আয়েশা|আয়েশা\\s*(শোনো|শুনো|ওঠো|উঠো|ওয়েক আপ|wake up)?|আইশা\\s*(শোনো|শুনো|ওঠো|উঠো)?|ayesha|aisha"), "")
        .trim(' ', ',', '।')

    /**
     * v2.7 নয়েজ/পাশের গান বাদ, আরাফাতের কথা পরিষ্কার শোনা:
     * - শুধু শব্দ/নয়েজে (onBeginningOfSpeech/RMS) শোনা শুরু হয় না,
     *   আসল শব্দ (transcript) এলেই কেবল কাজ।
     * - confidence থাকলে খুব কম (<0.30) আর চেনা শব্দ না থাকলে বাদ;
     *   কিন্তু ডাক/নির্দেশ/প্রশ্নের চেনা শব্দ থাকলে confidence কম
     *   হলেও শুনি — আরাফাতের কথা যেন কখনো বাদ না যায়।
     * - ফোনে গান বাজলে গানের লাইন নির্দেশ হবে না: তখন ডাক
     *   ("আয়েশা") বা ছোট স্পষ্ট নির্দেশ ("গান থামাও") লাগবে।
     */
    private fun meaningfulSpeech(text: String, conf: Float): Boolean {
        val t = Fuzzy.normalize(text)
        if (t.isBlank()) return false
        val words = t.split(" ").filter { it.isNotBlank() }
        val known = listOf("আয়েশা", "আইশা", "ayesha", "খোলো", "বন্ধ",
            "চালু", "থামাও", "গান", "টর্চ", "কল", "মেসেজ", "কি বার",
            "কী বার", "কত তারিখ", "কয়টা বাজে", "কেমন আছো", "মন",
            "গল্প", "শোনো", "ওঠো", "বলো", "করো", "দাও", "লক",
            "স্ক্রল", "ক্লিক", "লিখো", "ভয়েস", "কণ্ঠ", "লাইভ")
            .any { t.contains(it) }
        if (words.size == 1 && !known && words[0].length < 4) return false
        if (conf in 0f..0.30f && !known) return false
        // ফোনে গান বাজছে (নিজের TTS নয়): গানের কথা উপেক্ষা,
        // ডাক বা ছোট স্পষ্ট নির্দেশ হলেই শুনি
        if (!speaking && musicPlaying() && !VoicePrint.onlyMine(this)) {
            if (isWakeWord(text)) return true
            val shortCmd = words.size <= 4 && listOf("থামাও", "বন্ধ",
                "পরের গান", "আগের গান", "শব্দ বাড়াও", "শব্দ কমাও",
                "খোলো", "লক করো").any { t.contains(it) }
            if (!shortCmd) return false
        }
        return true
    }

    private fun musicPlaying(): Boolean = try {
        getSystemService(android.media.AudioManager::class.java)
            ?.isMusicActive == true
    } catch (e: Exception) { false }

    private fun onHeard(text: String, final: Boolean) {
        if (text.isBlank()) return
        Prefs.setLastHeard(this, text)
        if (isStopPhrase(text) && (conversationActive || isWakeWord(text))) {
            if (final) goToSleep()
            return
        }
        if (conversationActive && final) {
            // জেগে (on) থাকলে সব শোনে — প্রতিটা কথাই নির্দেশ,
            // বারবার নাম লাগবে না
            Prefs.setVoiceStatus(this, "💬 ভাবছি…")
            val cmd = stripWake(text)
            if (cmd.length > 2) runCommand(cmd) else restartLater(300)
            return
        }
        if (!listeningForCommand) {
            // ঘুমন্ত (off): শুধু "আয়েশা/আয়েশা ওঠো/শোনো" ডাকেই জাগবে,
            // অন্য সব নির্দেশ উপেক্ষা — কিন্তু শোনা লুপ চালু রাখি
            if (isWakeWord(text)) {
                if (final) wakeUp(stripWake(text))
            } else if (final) {
                Prefs.setVoiceStatus(this,
                    "💤 ঘুমিয়ে আছি — ‘আয়েশা’ বললেই জাগবো")
                restartLater(400)
            }
        } else if (final) {
            listeningForCommand = false
            conversationActive = true
            Prefs.setVoiceStatus(this, "💬 ভাবছি…")
            runCommand(text)
        }
    }

    @Volatile var lastInteraction: Long = System.currentTimeMillis()
    private fun runCommand(text: String) {
        lastInteraction = System.currentTimeMillis()
        updateNotification("আয়েশা কাজ করছে…", text)
        // v2.3: প্রতিটা কাজ আলাদা থ্রেডে — শুনতে থাকলেও/নতুন নির্দেশ
        // এলেও আগের ব্যাকগ্রাউন্ড কাজ থামে না
        Thread {
            val reply = try { CommandRouter.handle(this, text) }
            catch (e: Exception) { "দুঃখিত, কাজটা করতে গিয়ে সমস্যা হলো।" }
            handler.post {
                updateNotification("আয়েশা শুনছে 👂", "“আয়েশা” বললেই সাড়া দেবে।")
                speak(reply, thenListenCommand = conversationActive)
            }
        }.start()
    }

    // ------------------------------------------------ RecognitionListener
    override fun onResults(results: Bundle?) {
        recognizerActive = false
        lastCallbackAt = System.currentTimeMillis()
        errorStreak = 0
        val texts = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
            ?.filter { it.isNotBlank() } ?: emptyList()
        val confs = results?.getFloatArray(
            SpeechRecognizer.CONFIDENCE_SCORES)
        // v2.3 বোঝা বাড়ানো: শুধু প্রথম ফল নয়, সব বিকল্প দেখি —
        // যেটা echo নয় এবং কাজের নির্দেশের মতো, সেটাই নিই
        val inEchoWindow = speaking ||
            System.currentTimeMillis() < echoGuardUntil
        // v2.7: বিকল্পগুলোর মধ্যে যেটা অর্থপূর্ণ কথা (নয়েজ/গানের
        // টুকরো নয়) সেটাই নিই; আরাফাতের চেনা শব্দ থাকলে অগ্রাধিকার
        val bestIdx = texts.indices.firstOrNull { i ->
            (!inEchoWindow || !isEcho(texts[i])) &&
                meaningfulSpeech(texts[i],
                    confs?.getOrNull(i) ?: -1f)
        }
        val best = bestIdx?.let { texts[it] } ?: ""
        if (best.isBlank() && texts.isNotEmpty() && !inEchoWindow) {
            // নয়েজ/পাশের গান — শোনা শুরুই করি না, চুপচাপ আবার শুনি
            Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
            restartLater(250); return
        }
        if (inEchoWindow && best.isNotBlank()) {
            if (!isEcho(best) &&
                System.currentTimeMillis() - speakStartedAt > 500) {
                bargeIn(best, final = true); return
            }
            // নিজের কণ্ঠের প্রতিধ্বনি — কমান্ড নয়, উপেক্ষা করে আবার শুনি
            Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
            restartLater(if (speaking) 300 else 80); return
        }
        if (best.isNotBlank()) {
            getSharedPreferences("ayesha_voice", MODE_PRIVATE).edit()
                .putString("recog_lang", recogLang).apply()
            // v2.6: শুধু আরাফাতের কণ্ঠ — অন্য কেউ/নয়েজ হলে উপেক্ষা।
            // কণ্ঠ শেখানোর নির্দেশটা গেটের আগেই নিই।
            val normBest = Fuzzy.normalize(best)
            if (listOf("আমার কণ্ঠ শেখো", "আমার কণ্ঠ শেখাও",
                    "কণ্ঠ শেখাও", "আমার গলা শেখো")
                    .any { normBest.contains(it) }) {
                conversationActive = true
                enrollAfterSpeak = true
                speak("ঠিক আছে আরাফাত। আমি থামলেই তিনবার বলো: " +
                    "আয়েশা, আমি আরাফাত, আমার কথা শোনো।")
                return
            }
            if (!VoicePrint.accept(this)) {
                Prefs.setVoiceStatus(this,
                    "🔇 অন্য কণ্ঠ/নয়েজ উপেক্ষা করলাম — শুধু তোমার কথা শুনবো")
                restartLater(250)
                return
            }
            onHeard(best, final = true)
        }
        else {
            Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
            restartLater(80)
        }
    }

    override fun onPartialResults(partial: Bundle?) {
        val texts = partial?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
        val best = texts?.firstOrNull() ?: ""
        if (best.isNotBlank()) {
            Prefs.setLastHeard(this, best)
            Prefs.setVoiceStatus(this, "🎧 শুনছি… “$best”")
        }
        lastCallbackAt = System.currentTimeMillis()
        if (speaking && best.isNotBlank() &&
            meaningfulSpeech(best, -1f) &&
            System.currentTimeMillis() - speakStartedAt > 500 &&
            (!isEcho(best) || Fuzzy.normalize(best).split(" ")
                .any { it.length >= 3 && it !in recentTtsTokens() })) {
            bargeIn(best, final = false); return
        }
        // v2.2: আংশিক ফলে wake-cancel করি না — "আয়েশা ফেসবুক খোলো"
        // এক নিঃশ্বাসে বললে মাঝপথে cancel হয়ে নির্দেশ হারিয়ে যেত।
        // final ফলেই ডাক+নির্দেশ একসাথে নিই।
    }

    private fun errorText(error: Int): String = when (error) {
        SpeechRecognizer.ERROR_AUDIO -> "মাইকে সমস্যা"
        SpeechRecognizer.ERROR_CLIENT -> "recognizer আটকে গেছে"
        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> "মাইক অনুমতি নেই"
        SpeechRecognizer.ERROR_NETWORK -> "ইন্টারনেট নেই, অনলাইন শোনা যাচ্ছে না"
        SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> "ইন্টারনেট ধীর"
        SpeechRecognizer.ERROR_NO_MATCH -> "কথা বুঝলাম না"
        SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> "মাইক ব্যস্ত"
        SpeechRecognizer.ERROR_SERVER -> "সার্ভারে সমস্যা"
        SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "কোনো কথা শুনলাম না"
        12, 13 -> "এই ভাষা ($recogLang) এই ফোনে নেই"
        else -> "শুনতে সমস্যা (code $error)"
    }

    override fun onError(error: Int) {
        recognizerActive = false
        lastCallbackAt = System.currentTimeMillis()
        if (destroyed) return
        if (speaking) { handler.postDelayed({
            if (speaking && !destroyed) startListening(allowSpeaking = true) }, 250); return }
        // ভাষা সাপোর্ট না করলে bn-BD -> bn-IN -> en-US -> আবার bn-BD
        if (error == 9 || error == 12 || error == 13) {
            langTried++
            recogLang = when (langTried % 3) {
                1 -> "bn-IN"; 2 -> "en-US"; else -> "bn-BD" }
            try { recognizer?.destroy() } catch (e: Exception) {}
            recognizer = null
            Prefs.setVoiceStatus(this,
                "⚠️ ${errorText(error)} — ভাষা বদলে $recogLang-এ শুনছি")
            restartLater(800); return
        }
        if (error == SpeechRecognizer.ERROR_RECOGNIZER_BUSY ||
            error == SpeechRecognizer.ERROR_CLIENT ||
            error == SpeechRecognizer.ERROR_AUDIO ||
            error == SpeechRecognizer.ERROR_SERVER) {
            // v2.0: একই service বারবার fail করলে পরেরটায় ঘুরি
            if (errorStreak >= 1) rotateRecognizer()
            else {
                try { recognizer?.destroy() } catch (e: Exception) {}
                recognizer = null
            }
        }
        errorStreak++
        val reason = errorText(error)
        val quiet = error == SpeechRecognizer.ERROR_NO_MATCH ||
            error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT
        Prefs.setVoiceStatus(this,
            if (quiet) "🎧 শুনছি… কথা বলো"
            else "⚠️ $reason — আবার চেষ্টা করছি ($errorStreak)")
        if (!quiet) updateNotification("আয়েশা শুনতে চেষ্টা করছে", reason)
        // বারবার আসল error হলে মুখে একবার জানাই (৫ মিনিটে একবারের বেশি নয়)
        if (!quiet && errorStreak >= 3 &&
            System.currentTimeMillis() - lastErrorNoticeAt > 5 * 60 * 1000) {
            lastErrorNoticeAt = System.currentTimeMillis()
            errorStreak = 0
            speak("আরাফাত, শুনতে সমস্যা হচ্ছে: $reason। আমি আবার চেষ্টা করছি।",
                thenListenCommand = conversationActive)
            return
        }
        val backoff = (1000L shl minOf(errorStreak - 1, 3)).coerceAtMost(8000L)
        val delay = when (error) {
            SpeechRecognizer.ERROR_NO_MATCH,
            SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> 120L
            SpeechRecognizer.ERROR_RECOGNIZER_BUSY -> 2500L
            SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> 10000L
            SpeechRecognizer.ERROR_NETWORK,
            SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> maxOf(4000L, backoff)
            else -> maxOf(2000L, backoff)
        }
        restartLater(delay)
    }

    override fun onReadyForSpeech(params: Bundle?) {
        lastCallbackAt = System.currentTimeMillis()
        Prefs.setVoiceStatus(this, "🎧 শুনছি… কথা বলো")
    }
    override fun onBeginningOfSpeech() {
        lastCallbackAt = System.currentTimeMillis()
        // v2.7: শুধু শব্দ শুরু (নয়েজ/গানেও হয়) মানেই কথা নয় —
        // আসল শব্দ এলেই "শুনছি" দেখাই, নয়েজে trigger হয় না।
        if (conversationActive)
            Prefs.setVoiceStatus(this, "🎤 তোমার কথা শুনছি…")
        // v2.6: শুধু শব্দ শুরু হলেই (নয়েজেও হয়) হঠাৎ থামি না —
        // আসল কথা (partial, echo নয়) এলেই barge-in-এ থামি।
        // এতে নয়েজে কথা হঠাৎ কেটে যায় না, একটানা মসৃণ থাকে।
    }
    override fun onRmsChanged(rmsdB: Float) {
        lastCallbackAt = System.currentTimeMillis()
        val now = System.currentTimeMillis()
        if (conversationActive && now - lastRmsStatusAt > 600 && rmsdB > 4f) {
            lastRmsStatusAt = now
            val bars = "▂▄▆█".take(((rmsdB / 3).toInt()).coerceIn(1, 4))
            Prefs.setVoiceStatus(this, "🎤 শুনছি $bars")
        }
    }
    override fun onBufferReceived(buffer: ByteArray?) {}
    override fun onEndOfSpeech() {}
    override fun onEvent(eventType: Int, params: Bundle?) {}

    // ------------------------------------------------ PC নিজে খোঁজা
    private fun schedulePcCheck() {
        handler.postDelayed({
            if (destroyed) return@postDelayed
            Thread {
                val wasOnline = CommandRouter.pcOnline
                val queuedBefore = Prefs.queue(this).size
                val online = CommandRouter.checkPcAndSync(this)
                if (online && queuedBefore > 0 && Prefs.queue(this).isEmpty()) {
                    handler.post { speak("কম্পিউটার চালু হয়েছে, জমা থাকা নির্দেশগুলো করে দিলাম।") }
                }
                if (online && !wasOnline && pcCheckCount > 0) {
                    handler.post {
                        updateNotification("আয়েশা শুনছে 👂",
                            "কম্পিউটার জুড়ে গেছে — এখন কম্পিউটারের কাজও পারবো।")
                    }
                }
                pcCheckCount++
            }.start()
            schedulePcCheck()
        }, 45000)
    }

    private fun scheduleApprovalCheck() {
        handler.postDelayed({
            if (destroyed) return@postDelayed
            // watchdog: শুধু সত্যিই আটকে গেলে (শুনছে না + অনেকক্ষণ
            // কোনো start হয়নি) তবেই আবার চালু — v1.1-এ প্রতি ৮ সেকেন্ডে
            // startListening ডাকায় বারবার বিপ হতো, সেটাই মূল বাগ ছিল
            if (!speaking && !destroyed && !recognizerActive &&
                System.currentTimeMillis() - lastStartAt > 6000) startListening()
            // recognizer ঝুলে গেলে (active কিন্তু ১৫ সেকেন্ড কোনো callback নেই)
            // ভেঙে নতুন করে বানাই — নইলে চিরদিন নীরব থাকতো
            if (!speaking && !destroyed && recognizerActive &&
                System.currentTimeMillis() - lastCallbackAt > 12000 &&
                System.currentTimeMillis() - lastStartAt > 12000) {
                Prefs.setVoiceStatus(this, "⚠️ শোনা আটকে গিয়েছিল — নতুন করে চালু করলাম")
                recognizerActive = false
                listenGen++
                try { recognizer?.destroy() } catch (e: Exception) {}
                recognizer = null
                startListening()
            }
            Thread {
                Approval.check(this)
                checkBatteryAndMorning()
            }.start()
            scheduleApprovalCheck()
        }, 8000)
    }

    private var lastBatteryWarn = 0L
    private var lastMorningDay = -1
    private fun checkBatteryAndMorning() {
        try {
            if (Extras.toggle(this, "low_battery_alert", true) &&
                !Extras.isQuietHour(this)) {
                val intent = registerReceiver(null,
                    android.content.IntentFilter(
                        android.content.Intent.ACTION_BATTERY_CHANGED))
                val level = intent?.getIntExtra(
                    android.os.BatteryManager.EXTRA_LEVEL, -1) ?: -1
                val status = intent?.getIntExtra(
                    android.os.BatteryManager.EXTRA_STATUS, -1) ?: -1
                val charging = status ==
                    android.os.BatteryManager.BATTERY_STATUS_CHARGING
                if (level in 1..20 && !charging &&
                    System.currentTimeMillis() - lastBatteryWarn > 30 * 60 * 1000) {
                    lastBatteryWarn = System.currentTimeMillis()
                    handler.post { speak("আরাফাত, ব্যাটারি মাত্র $level শতাংশ। চার্জে বসাও।") }
                }
            }
            val cal = java.util.Calendar.getInstance()
            if (Extras.toggle(this, "morning_briefing") &&
                cal.get(java.util.Calendar.HOUR_OF_DAY) == 8 &&
                lastMorningDay != cal.get(java.util.Calendar.DAY_OF_YEAR)) {
                lastMorningDay = cal.get(java.util.Calendar.DAY_OF_YEAR)
                val briefing = Extras.morningBriefing(this)
                handler.post { speak(briefing) }
            }
            // অনেকক্ষণ চুপ থাকলে খোঁজ নেওয়া (দিনে, নীরব মোডে নয়)
            val hour = cal.get(java.util.Calendar.HOUR_OF_DAY)
            val silenceHours = getSharedPreferences("ayesha_extras",
                MODE_PRIVATE).getInt("checkin_hours", 3)
            if (Extras.toggle(this, "checkin", true) &&
                !Extras.isQuietHour(this) && hour in 8..22 &&
                System.currentTimeMillis() - lastInteraction >
                    silenceHours * 60 * 60 * 1000L) {
                lastInteraction = System.currentTimeMillis()
                // নিজে থেকে খোঁজ + সময় অনুযায়ী কাজের পরামর্শ (মানুষের মতো)
                val lines = when (hour) {
                    in 8..11 -> listOf(
                        "আরাফাত, অনেকক্ষণ সাড়া নেই। সকালের খবর শুনবে? বললেই শোনাচ্ছি।",
                        "কী করছো? চা খেয়েছো? আজকের কাজের তালিকাটা গুছিয়ে দেবো?")
                    in 12..16 -> listOf(
                        "আরাফাত, দুপুর গড়িয়ে গেল। খাওয়া হয়েছে? একটু বিশ্রাম নাও।",
                        "অনেকক্ষণ চুপচাপ। মন খারাপ নাকি? গল্প শোনাবো, নাকি গান চালাবো?")
                    in 17..20 -> listOf(
                        "সন্ধ্যা হয়ে গেল আরাফাত। হাঁটতে বেরোবে? আমি গান চালিয়ে দিচ্ছি চাইলে।",
                        "কেমন গেল দিনটা? আমাকে বলো, শুনছি।")
                    else -> listOf(
                        "আরাফাত, অনেকক্ষণ তোমার সাড়া পাইনি। কোথায় আছো, কী করছো?",
                        "কেমন আছো? অনেকক্ষণ কথা হয়নি, একটু খোঁজ নিলাম।",
                        "আরাফাত, ঠিক আছো তো? পানি খেয়েছো?")
                }
                handler.post { speak(lines.random()) }
            }
            if (Extras.toggle(this, "auto_backup", true)) {
                LocalMemory.syncToPc(this)
            }
        } catch (e: Exception) {}
    }

    // --------------------------------------------------- নোটিফিকেশন
    private fun notification(title: String, text: String): Notification {
        val manager = getSystemService(NotificationManager::class.java)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            val channel = NotificationChannel(CHANNEL_ID, "আয়েশা শুনছে",
                NotificationManager.IMPORTANCE_LOW)
            channel.description = "আয়েশা ডাক শুনছে কিনা দেখায়"
            channel.setShowBadge(false)
            manager.createNotificationChannel(channel)
        }
        val open = PendingIntent.getActivity(this, 0,
            Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        return Notification.Builder(this, CHANNEL_ID)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(R.mipmap.ic_launcher)
            .setContentIntent(open)
            .setOngoing(true)
            .build()
    }

    private fun startForegroundWithNotification(title: String, text: String) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(NOTIF_ID, notification(title, text),
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE)
            } else startForeground(NOTIF_ID, notification(title, text))
        } catch (e: Throwable) {
            // type ছাড়া আরেকবার — তাও না হলে উপরের catch নিরাপদে থামাবে
            startForeground(NOTIF_ID, notification(title, text))
        }
    }

    private fun updateNotification(title: String, text: String) {
        try {
            getSystemService(NotificationManager::class.java)
                .notify(NOTIF_ID, notification(title, text))
        } catch (e: Exception) {}
    }

    companion object {
        private const val CHANNEL_ID = "ayesha_listening"
        private const val NOTIF_ID = 1001
        @Volatile var instance: VoiceService? = null

        fun start(ctx: Context) {
            try {
                if (ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
                    != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                    Prefs.setVoiceStatus(ctx,
                        "❌ মাইক অনুমতি নেই — 🎤 বাটন চেপে Allow দাও")
                    return
                }
                val intent = Intent(ctx, VoiceService::class.java)
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O)
                    ctx.startForegroundService(intent)
                else ctx.startService(intent)
            } catch (e: Throwable) {
                Prefs.setVoiceStatus(ctx,
                    "❌ শোনা চালু হলো না (${e.javaClass.simpleName}) — অ্যাপ খুলে 🎤 চাপো")
            }
        }

        fun stop(ctx: Context) {
            ctx.stopService(Intent(ctx, VoiceService::class.java))
        }

        fun isRunning() = instance != null
    }
}
