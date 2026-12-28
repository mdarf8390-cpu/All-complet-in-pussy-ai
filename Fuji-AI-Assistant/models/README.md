# models/ — অফলাইন ভয়েস মডেল / Offline voice models

এই ফোল্ডারে অফলাইন wake-word মডেল রাখা যায়। বড় মডেল ফাইল git-এ
commit কোরো না (`.gitignore`-এ `models/*.onnx`, `models/*.tflite` রাখো)।
Offline wake-word models can live here. Do not commit large model files.

## 1. Offline Bangla STT — faster-whisper (সবচেয়ে সহজ / easiest)

```
pip install faster-whisper PyAudio
set AYESHA_STT_ENGINE=offline
set AYESHA_WHISPER_MODEL=small      (default; tiny/base/small/medium/large-v3)
```

প্রথমবার চালালে মডেল HuggingFace থেকে নিজে ডাউনলোড হয় (small ≈ 500 MB),
তারপর সম্পূর্ণ অফলাইনে চলে — অডিও কম্পিউটারের বাইরে যায় না।
On first use the model auto-downloads from HuggingFace (small ≈ 500 MB);
after that it runs fully offline and audio never leaves the PC.
বাংলার জন্য `small` ভালো শুরু; ধীর PC-তে `base`, ভালো নির্ভুলতায় `medium`।

## 2. Offline Bangla STT — Vosk (হালকা / lightweight alternative)

```
pip install vosk PyAudio
```

বাংলা মডেল ডাউনলোড করো Vosk-এর মডেল পেজ থেকে:
<https://alphacephei.com/vosk/models> — Bengali বিভাগে
`vosk-model-small-bn-0.22` (নাম/সংস্করণ পেজে যাচাই করে নাও)।
Download the Bengali model (check the current name/version on that page),
unzip it, then point the env var at the unzipped folder:

```
set AYESHA_STT_ENGINE=offline
set AYESHA_VOSK_MODEL=C:\path\to\vosk-model-small-bn-0.22
```

faster-whisper ইনস্টল থাকলে সেটাই আগে ব্যবহার হয়; Vosk হলো fallback।

## 3. Offline wake word — openWakeWord

```
pip install openwakeword PyAudio
```

**সৎ কথা:** "আয়েশা / ayesha" নামে তৈরি (pretrained) কোনো wake-word মডেল
নেই। openWakeWord-এর সাথে কিছু generic phrase-এর মডেল আসে
(যেমন "hey jarvis", "alexa")। দুটো পথ:

- **এখনই:** generic phrase মডেল ব্যবহার করো — মডেল ফাইলটা এই `models/`
  ফোল্ডারে রাখো অথবা `AYESHA_WAKE_MODEL=C:\path\to\model.onnx` সেট করো।
  তখন সেই phrase বললেই আয়েশা জাগবে, তারপর কমান্ড বাংলায় বলা যাবে।
- **আসল "আয়েশা" wake word:** নিজের মডেল train করতে হবে।
  openWakeWord-এর training notebook/pipeline দিয়ে synthetic TTS অডিও
  থেকে custom মডেল বানানো যায়:
  <https://github.com/dscripka/openWakeWord> (docs-এ "training new models")।
  Train করে পাওয়া `.onnx` ফাইলটা এখানে রাখলেই listener সেটা ব্যবহার করবে।

**Honest note:** no pretrained "ayesha" wake-word model exists.
openWakeWord ships generic phrases (e.g. "hey jarvis", "alexa"). Either
drop one of those model files in this folder / set `AYESHA_WAKE_MODEL`,
or train a custom "ayesha" model with openWakeWord's training pipeline
(link above) and put the resulting `.onnx` here.

মডেল না থাকলেও অফলাইন পথ চলে: VAD gate → offline STT → লেখায় wake-word
মিলিয়ে দেখা (একটু বেশি CPU লাগে, কিন্তু অডিও PC-তেই থাকে)।
Without a wake model the offline path still works: VAD gate → offline
STT → wake word matched on the text (more CPU, audio stays local).

## Env vars (সংক্ষেপে / summary)

| Variable | Default | কাজ |
|---|---|---|
| `AYESHA_STT_ENGINE` | `google` | `offline` = অডিও PC-তে থাকে; `google` = Google সার্ভারে যায়; `none` = বন্ধ |
| `AYESHA_WHISPER_MODEL` | `small` | faster-whisper মডেলের নাম/পথ |
| `AYESHA_VOSK_MODEL` | — | Vosk বাংলা মডেল ফোল্ডারের পথ |
| `AYESHA_WAKE_MODEL` | — | openWakeWord `.onnx`/`.tflite` মডেলের পথ |
| `AYESHA_WAKE_WORDS` | built-in | কমা দিয়ে আলাদা wake word তালিকা |
| `AYESHA_LISTENER_ENABLED` | off | `1` হলে main app listener চালু করে |
| `AYESHA_TTS_VOICE` | `bn-BD-NabanitaNeural` | Edge-TTS কণ্ঠ |
