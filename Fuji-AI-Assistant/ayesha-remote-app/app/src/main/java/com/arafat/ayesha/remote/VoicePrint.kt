package com.arafat.ayesha.remote

import android.content.Context
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.media.audiofx.AcousticEchoCanceler
import android.media.audiofx.AutomaticGainControl
import android.media.audiofx.NoiseSuppressor
import android.os.Build
import kotlin.math.*

/**
 * v2.6: শুধু আরাফাতের কণ্ঠ চেনা + নয়েজ বাদ।
 *
 * কীভাবে কাজ করে (সৎভাবে): Google recognizer কাঁচা অডিও দেয় না,
 * তাই পাশাপাশি একটা হালকা AudioRecord মনিটর চলে —
 * VOICE_COMMUNICATION সোর্স (ফোনের হার্ডওয়্যার নয়েজ-ক্যানসেলিং)
 * + NoiseSuppressor / EchoCanceler / AGC ইফেক্ট। মনিটরটা
 * privacySensitive=false, যাতে recognizer-এর শোনা বন্ধ না হয়;
 * মনিটর নিজে নীরব হয়ে গেলে (concurrent capture) গেট fail-open —
 * অর্থাৎ আরাফাতের নির্দেশ কখনো আটকে যাবে না।
 *
 * "আমার কণ্ঠ শেখাও" চাপলে ৮ সেকেন্ড শুনে কণ্ঠের ছাপ (pitch,
 * spectral band, centroid — শুধু সংখ্যা, কোনো রেকর্ডিং নয়)
 * ফোনেই সেভ হয়, কোথাও পাঠানো হয় না। এরপর প্রতিটা কথায়
 * মিল মাপা হয়: ভারী নয়েজে শুধু harmonic/voiced ফ্রেম
 * (pitch পাওয়া যায় এমন) ওজন দিয়ে নেওয়া হয়, নয়েজের ফ্রেম
 * বাদ। মিল খুব কম হলে অন্য মানুষ/নয়েজ ধরে উপেক্ষা করে;
 * সন্দেহ হলে (কম SNR, কম ফ্রেম) সবসময় শোনে — ভুল করে
 * আরাফাতকে আটকানোর চেয়ে মাঝে মাঝে অন্যের কথা শোনা ভালো।
 */
object VoicePrint {
    private const val SR = 16000
    private const val FRAME = 512          // 32 ms
    private const val RING_SEC = 8

    @Volatile var lastScore: Float = -1f   // -1 = মাপা হয়নি
    @Volatile var lastDecision: String = ""
    @Volatile var speakingNow: Boolean = false
    @Volatile private var monitorOn = false
    private var monitorThread: Thread? = null
    private var recorder: AudioRecord? = null

    // ring buffer: শেষ ৮ সেকেন্ড PCM + কোন অংশ TTS বলার সময়ের
    private val ring = ShortArray(SR * RING_SEC)
    private val ringTts = BooleanArray(SR * RING_SEC)
    @Volatile private var ringPos = 0
    @Volatile private var ringFilled = 0L
    @Volatile private var noiseFloor = 0.004f

    private fun prefs(ctx: Context) =
        ctx.getSharedPreferences("ayesha_voiceprint", Context.MODE_PRIVATE)

    fun isEnrolled(ctx: Context): Boolean =
        prefs(ctx).getString("template", null) != null

    fun onlyMine(ctx: Context): Boolean =
        isEnrolled(ctx) && prefs(ctx).getBoolean("only_mine", true)

    fun setOnlyMine(ctx: Context, v: Boolean) =
        prefs(ctx).edit().putBoolean("only_mine", v).apply()

    fun forget(ctx: Context) = prefs(ctx).edit().clear().apply()

    private fun template(ctx: Context): FloatArray? {
        val raw = prefs(ctx).getString("template", null) ?: return null
        return try {
            raw.split(",").map { it.toFloat() }.toFloatArray()
                .takeIf { it.size == FEAT }
        } catch (e: Exception) { null }
    }

    private fun saveTemplate(ctx: Context, f: FloatArray) {
        prefs(ctx).edit()
            .putString("template", f.joinToString(","))
            .putBoolean("only_mine", true).apply()
    }

    // ------------------------------------------------------------ মনিটর
    fun startMonitor(ctx: Context) {
        if (monitorOn) return
        if (ctx.checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
            != android.content.pm.PackageManager.PERMISSION_GRANTED) return
        monitorOn = true
        monitorThread = Thread {
            var rec: AudioRecord? = null
            try {
                rec = makeRecorder()
                if (rec == null || rec.state != AudioRecord.STATE_INITIALIZED) {
                    monitorOn = false; return@Thread
                }
                recorder = rec
                attachEffects(rec.audioSessionId)
                rec.startRecording()
                val buf = ShortArray(FRAME * 2)
                while (monitorOn) {
                    val n = try { rec.read(buf, 0, buf.size) }
                            catch (e: Exception) { -1 }
                    if (n <= 0) { Thread.sleep(30); continue }
                    // নয়েজ ফ্লোর: শান্ত ফ্রেমে ধীরে ধীরে মানিয়ে নেয়
                    var sum = 0.0
                    for (i in 0 until n) { val v = buf[i] / 32768.0; sum += v * v }
                    val rms = sqrt(sum / n).toFloat()
                    if (rms < noiseFloor * 1.6f)
                        noiseFloor = noiseFloor * 0.98f + rms * 0.02f
                    synchronized(ring) {
                        for (i in 0 until n) {
                            ring[ringPos] = buf[i]
                            ringTts[ringPos] = speakingNow
                            ringPos = (ringPos + 1) % ring.size
                        }
                        ringFilled += n
                    }
                }
            } catch (e: Throwable) {
                // মনিটর না চললে গেট fail-open, শোনা চলতেই থাকে
            } finally {
                try { rec?.stop() } catch (e: Exception) {}
                try { rec?.release() } catch (e: Exception) {}
                recorder = null
                monitorOn = false
            }
        }.apply { isDaemon = true; start() }
    }

    fun stopMonitor() {
        monitorOn = false
        try { recorder?.stop() } catch (e: Exception) {}
    }

    private fun makeRecorder(): AudioRecord? {
        val minBuf = AudioRecord.getMinBufferSize(SR,
            AudioFormat.CHANNEL_IN_MONO, AudioFormat.ENCODING_PCM_16BIT)
        if (minBuf <= 0) return null
        val bufSize = max(minBuf, SR)  // অন্তত ১ সেকেন্ড
        return try {
            val b = AudioRecord.Builder()
                .setAudioSource(MediaRecorder.AudioSource.VOICE_COMMUNICATION)
                .setAudioFormat(AudioFormat.Builder()
                    .setSampleRate(SR)
                    .setChannelMask(AudioFormat.CHANNEL_IN_MONO)
                    .setEncoding(AudioFormat.ENCODING_PCM_16BIT).build())
                .setBufferSizeInBytes(bufSize)
            // recognizer-এর শোনা যেন বন্ধ না হয়
            if (Build.VERSION.SDK_INT >= 29) b.setPrivacySensitive(false)
            b.build()
        } catch (e: Throwable) {
            try {
                @Suppress("MissingPermission")
                AudioRecord(MediaRecorder.AudioSource.VOICE_RECOGNITION, SR,
                    AudioFormat.CHANNEL_IN_MONO,
                    AudioFormat.ENCODING_PCM_16BIT, bufSize)
            } catch (e2: Throwable) { null }
        }
    }

    private fun attachEffects(sessionId: Int) {
        try {
            if (NoiseSuppressor.isAvailable())
                NoiseSuppressor.create(sessionId)?.enabled = true
        } catch (e: Throwable) {}
        try {
            if (AcousticEchoCanceler.isAvailable())
                AcousticEchoCanceler.create(sessionId)?.enabled = true
        } catch (e: Throwable) {}
        try {
            if (AutomaticGainControl.isAvailable())
                AutomaticGainControl.create(sessionId)?.enabled = true
        } catch (e: Throwable) {}
    }

    // ------------------------------------------------------- ফিচার বের করা
    private const val FEAT = 10
    // [logPitch, centroid/4000, zcr, band0..5 (log ratio), rolloff/6000]
    // pitch প্রধান; ভারী নয়েজে উঁচু band/centroid বদলে যায় বলে ওজন কম
    private val WEIGHTS = floatArrayOf(
        5.0f, 0.35f, 0.4f, 0.9f, 0.9f, 0.5f, 0.25f, 0.15f, 0.1f, 0.25f)

    /** PCM থেকে কণ্ঠের ছাপ; voiced ফ্রেম কম হলে null। */
    fun features(pcm: ShortArray, ttsMask: BooleanArray? = null):
            Pair<FloatArray, Int>? {
        val pitches = ArrayList<Float>()
        val centroids = ArrayList<Float>()
        val zcrs = ArrayList<Float>()
        val rolloffs = ArrayList<Float>()
        val bands = Array(6) { ArrayList<Float>() }
        val bandEdges = intArrayOf(100, 300, 600, 1200, 2400, 4000, 7000)
        // অভিযোজিত থ্রেশহোল্ড: এই অংশেরই শান্ত ফ্রেম থেকে নয়েজ মাপি
        val frameRms = ArrayList<Float>()
        var i = 0
        while (i + FRAME <= pcm.size) {
            var s = 0.0
            for (j in i until i + FRAME) { val v = pcm[j] / 32768.0; s += v * v }
            frameRms.add(sqrt(s / FRAME).toFloat()); i += FRAME
        }
        if (frameRms.isEmpty()) return null
        val sorted = frameRms.sorted()
        val floor = max(sorted[sorted.size / 5], 0.002f)
        val voicedThresh = max(floor * 1.4f, 0.007f)

        i = 0; var fi = 0
        while (i + FRAME <= pcm.size) {
            val rms = frameRms[fi++]
            val isTts = ttsMask != null &&
                (i until i + FRAME).any { ttsMask[it] }
            if (rms >= voicedThresh && !isTts) {
                val frame = FloatArray(FRAME) { pcm[i + it] / 32768f }
                // pitch (autocorrelation 70–400 Hz) + harmonic কিনা
                val (pitch, conf) = pitchOf(frame)
                var zc = 0
                for (j in 1 until FRAME)
                    if ((frame[j] >= 0) != (frame[j - 1] >= 0)) zc++
                val zcr = zc.toFloat() / FRAME
                // ভারী নয়েজে: শুধু harmonic (কণ্ঠের) ফ্রেমই বিশ্বাস করি।
                // নয়েজ/অন্য শব্দে pitch confidence কম, ZCR বেশি।
                if (pitch > 0 && conf > 0.35f && zcr < 0.42f) {
                    val mag = spectrum(frame)
                    var total = 0.0; var weighted = 0.0
                    for (k in mag.indices) {
                        val f = k * SR.toDouble() / FRAME
                        total += mag[k]; weighted += f * mag[k]
                    }
                    if (total > 0) {
                        pitches.add(ln(pitch))
                        centroids.add((weighted / total / 4000.0).toFloat())
                        zcrs.add(zcr)
                        var cum = 0.0; var roll = 6000.0
                        for (k in mag.indices) {
                            cum += mag[k]
                            if (cum >= total * 0.85) {
                                roll = k * SR.toDouble() / FRAME; break }
                        }
                        rolloffs.add((roll / 6000.0).toFloat())
                        for (b in 0 until 6) {
                            var e = 0.0
                            val k0 = bandEdges[b] * FRAME / SR
                            val k1 = min(bandEdges[b + 1] * FRAME / SR, mag.size)
                            for (k in k0 until k1) e += mag[k]
                            bands[b].add(ln(max(e / total, 0.05)).toFloat())
                        }
                    }
                }
            }
            i += FRAME
        }
        if (pitches.size < 12) return null   // ~০.৪ সেকেন্ডের কম কণ্ঠ
        fun med(l: List<Float>): Float {
            val s = l.sorted(); return s[s.size / 2] }
        val out = FloatArray(FEAT)
        out[0] = med(pitches); out[1] = med(centroids); out[2] = med(zcrs)
        for (b in 0 until 6) out[3 + b] = med(bands[b])
        out[9] = med(rolloffs)
        return out to pitches.size
    }

    private fun pitchOf(frame: FloatArray): Pair<Float, Float> {
        val minLag = SR / 400; val maxLag = SR / 70
        var energy = 0.0
        for (v in frame) energy += v * v
        if (energy <= 0) return 0f to 0f
        var bestLag = -1; var best = 0.0
        for (lag in minLag..maxLag) {
            var corr = 0.0; var e1 = 0.0; var e2 = 0.0
            for (j in 0 until FRAME - lag) {
                corr += frame[j] * frame[j + lag]
                e1 += frame[j] * frame[j]
                e2 += frame[j + lag] * frame[j + lag]
            }
            val norm = if (e1 > 0 && e2 > 0) corr / sqrt(e1 * e2) else 0.0
            if (norm > best) { best = norm; bestLag = lag }
        }
        if (bestLag <= 0) return 0f to 0f
        // octave ভুল রোধ: প্রায় সমান মিলের সবচেয়ে ছোট lag-টাই আসল pitch
        for (lag in minLag until bestLag) {
            var corr = 0.0; var e1 = 0.0; var e2 = 0.0
            for (j in 0 until FRAME - lag) {
                corr += frame[j] * frame[j + lag]
                e1 += frame[j] * frame[j]
                e2 += frame[j + lag] * frame[j + lag]
            }
            if (e1 > 0 && e2 > 0 && corr / sqrt(e1 * e2) >= best * 0.92) {
                bestLag = lag; break
            }
        }
        return (SR.toFloat() / bestLag) to best.toFloat()
    }

    private fun spectrum(frame: FloatArray): DoubleArray {
        // 512-পয়েন্ট FFT (radix-2) — হালকা, মূল থ্রেড আটকায় না
        val n = FRAME
        val re = DoubleArray(n); val im = DoubleArray(n)
        for (j in 0 until n) {
            val win = 0.5 - 0.5 * cos(2.0 * PI * j / (n - 1))
            re[j] = frame[j] * win
        }
        var j = 0
        for (i in 1 until n) {
            var bit = n shr 1
            while (j and bit != 0) { j = j xor bit; bit = bit shr 1 }
            j = j or bit
            if (i < j) {
                var t = re[i]; re[i] = re[j]; re[j] = t
                t = im[i]; im[i] = im[j]; im[j] = t
            }
        }
        var len = 2
        while (len <= n) {
            val ang = -2.0 * PI / len
            val wr = cos(ang); val wi = sin(ang)
            var i = 0
            while (i < n) {
                var cwr = 1.0; var cwi = 0.0
                for (k in 0 until len / 2) {
                    val ur = re[i + k]; val ui = im[i + k]
                    val vr = re[i + k + len / 2] * cwr -
                        im[i + k + len / 2] * cwi
                    val vi = re[i + k + len / 2] * cwi +
                        im[i + k + len / 2] * cwr
                    re[i + k] = ur + vr; im[i + k] = ui + vi
                    re[i + k + len / 2] = ur - vr
                    im[i + k + len / 2] = ui - vi
                    val nwr = cwr * wr - cwi * wi
                    cwi = cwr * wi + cwi * wr; cwr = nwr
                }
                i += len
            }
            len = len shl 1
        }
        return DoubleArray(n / 2) { sqrt(re[it] * re[it] + im[it] * im[it]) }
    }

    fun similarity(a: FloatArray, b: FloatArray): Float {
        var d = 0.0
        for (i in 0 until FEAT) {
            val diff = (a[i] - b[i]).toDouble()
            d += WEIGHTS[i] * diff * diff
        }
        return exp(-sqrt(d) * 0.7).toFloat()
    }

    // ------------------------------------------------------------ গেট
    /**
     * true = শুনবে (আরাফাত / সন্দেহ / শেখানো নেই),
     * false = অন্য কণ্ঠ বা নয়েজ, উপেক্ষা করো।
     */
    fun accept(ctx: Context): Boolean {
        if (!onlyMine(ctx)) { lastDecision = "গেট বন্ধ"; return true }
        val tpl = template(ctx) ?: return true
        val (pcm, mask) = snapshot(4)
        val feat = features(pcm, mask)
        if (feat == null) {
            // মনিটর নীরব/কম কণ্ঠ — fail-open, আরাফাত আটকাবে না
            lastScore = -1f; lastDecision = "মাপা যায়নি, শুনলাম"
            return true
        }
        val score = similarity(feat.first, tpl)
        lastScore = score
        // ভারী নয়েজে মিল একটু কমে — থ্রেশহোল্ড নরম রাখি
        val ok = score >= 0.30f
        lastDecision = if (ok) "আরাফাতের কণ্ঠ (মিল ${"%.2f".format(score)})"
            else "অন্য কণ্ঠ/নয়েজ উপেক্ষা (মিল ${"%.2f".format(score)})"
        if (ok && score >= 0.55f) {
            // পরিবেশের সাথে ধীরে মানিয়ে নেওয়া (শুধু নিশ্চিত মিলে)
            val adapted = FloatArray(FEAT) {
                tpl[it] * 0.95f + feat.first[it] * 0.05f }
            saveTemplate(ctx, adapted)
        }
        return ok
    }

    private fun snapshot(seconds: Int): Pair<ShortArray, BooleanArray> {
        synchronized(ring) {
            val want = min(SR * seconds, ring.size)
            val avail = min(ringFilled, want.toLong()).toInt()
            val pcm = ShortArray(avail); val mask = BooleanArray(avail)
            var pos = (ringPos - avail + ring.size) % ring.size
            for (i in 0 until avail) {
                pcm[i] = ring[pos]; mask[i] = ringTts[pos]
                pos = (pos + 1) % ring.size
            }
            return pcm to mask
        }
    }

    // ------------------------------------------------------- শেখানো
    /** ৮ সেকেন্ড শুনে ছাপ সেভ। ব্যাকগ্রাউন্ড থ্রেড থেকে ডাকো। */
    fun enroll(ctx: Context, onStatus: (String) -> Unit): String {
        stopMonitor()
        Thread.sleep(250)
        val rec = makeRecorder() ?: return "মাইক খুলতে পারলাম না — আবার চেষ্টা করো।"
        return try {
            attachEffects(rec.audioSessionId)
            rec.startRecording()
            onStatus("🎙️ এখন বলো: “আয়েশা, আমি আরাফাত, আমার কথা শোনো” — ৩ বার, স্বাভাবিক গলায়")
            val total = SR * 8
            val pcm = ShortArray(total); var got = 0
            val buf = ShortArray(FRAME * 2)
            val deadline = System.currentTimeMillis() + 9000
            while (got < total && System.currentTimeMillis() < deadline) {
                val n = rec.read(buf, 0, min(buf.size, total - got))
                if (n > 0) { System.arraycopy(buf, 0, pcm, got, n); got += n }
                else Thread.sleep(20)
            }
            val feat = features(pcm.copyOf(got))
                ?: return "কণ্ঠটা ঠিকমতো পেলাম না — একটু কাছে এসে, আশেপাশে " +
                    "শব্দ কম থাকতে আবার ‘আমার কণ্ঠ শেখাও’ চাপো।"
            saveTemplate(ctx, feat.first)
            lastDecision = "কণ্ঠ শেখানো হয়েছে"
            "হয়ে গেছে আরাফাত ✅ এখন থেকে আশেপাশে নয়েজ বা অন্য কেউ " +
                "বললেও আমি শুধু তোমার কণ্ঠই বুঝবো। বন্ধ করতে চাইলে " +
                "বলো ‘শুধু আমার কণ্ঠ বন্ধ করো’।"
        } catch (e: Throwable) {
            "কণ্ঠ শেখাতে সমস্যা হলো (${e.javaClass.simpleName}) — আবার চেষ্টা করো।"
        } finally {
            try { rec.stop() } catch (e: Exception) {}
            try { rec.release() } catch (e: Exception) {}
            startMonitor(ctx)
        }
    }
}
