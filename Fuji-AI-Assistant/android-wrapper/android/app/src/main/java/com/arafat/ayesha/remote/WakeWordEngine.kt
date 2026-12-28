package com.arafat.ayesha.remote

import android.content.Context

/**
 * Wake-word engine abstraction for the 24h listening service.
 *
 * SKELETON: no engine is bundled yet. Pick ONE and finish its TODO:
 *
 * Option A -- Picovoice Porcupine (easiest, on-device, low battery):
 *   1. Create a free Picovoice account, get an AccessKey.
 *   2. Train a custom wake word "আয়েশা" / "Ayesha" in the Picovoice
 *      Console, download the Android .ppn keyword file.
 *   3. Add dependency: implementation("ai.picovoice:porcupine-android:3.x")
 *      and put the .ppn in app/src/main/assets/.
 *   4. TODO: implement PorcupineWakeWordEngine with PorcupineManager.
 *      The AccessKey is a secret: keep it out of git (local.properties /
 *      BuildConfig), never commit it.
 *
 * Option B -- openWakeWord (free/open, needs a model + ONNX runtime):
 *   1. Train/collect an "Ayesha" wake-word model (.onnx) -- there is no
 *      ready-made Bengali "আয়েশা" model; training data must be recorded.
 *   2. Add ONNX Runtime Android + an audio feature pipeline (mel
 *      spectrogram) feeding the model on 16 kHz PCM frames.
 *   3. TODO: implement OpenWakeWordEngine. More work, more battery,
 *      but no vendor key and fully offline.
 *
 * Either way the engine runs ON THE PHONE and only the short command
 * after the wake word is sent to the PC -- audio is not streamed 24h.
 */
interface WakeWordEngine {
    /** Called on the engine thread when "আয়েশা" is heard. */
    fun interface Listener {
        fun onWakeWord()
    }

    /** Start listening. Caller must already hold RECORD_AUDIO permission. */
    fun start(context: Context, listener: Listener)

    /** Stop listening and release the microphone. */
    fun stop()
}

/** Placeholder until Porcupine is wired up (see file header, Option A). */
class PorcupineWakeWordEngine(
    // TODO: pass the Picovoice AccessKey from BuildConfig (not hardcoded).
    private val accessKey: String = "",
    // TODO: asset path of the trained "Ayesha" keyword file.
    private val keywordAsset: String = "ayesha_android.ppn"
) : WakeWordEngine {
    override fun start(context: Context, listener: WakeWordEngine.Listener) {
        // TODO: build PorcupineManager with accessKey + keywordAsset,
        //       forward its keyword callback to listener.onWakeWord().
        throw NotImplementedError(
            "Porcupine not wired yet: add the SDK, AccessKey and .ppn model."
        )
    }

    override fun stop() {
        // TODO: porcupineManager.stop() / delete().
    }
}

/** Placeholder until openWakeWord is wired up (see file header, Option B). */
class OpenWakeWordEngine(
    // TODO: asset path of the trained "Ayesha" .onnx model.
    private val modelAsset: String = "ayesha.onnx",
    private val threshold: Float = 0.5f
) : WakeWordEngine {
    override fun start(context: Context, listener: WakeWordEngine.Listener) {
        // TODO: AudioRecord 16 kHz mono -> mel features -> ONNX session;
        //       call listener.onWakeWord() when score > threshold.
        throw NotImplementedError(
            "openWakeWord not wired yet: train a model and add ONNX runtime."
        )
    }

    override fun stop() {
        // TODO: stop AudioRecord loop, close ONNX session.
    }
}
