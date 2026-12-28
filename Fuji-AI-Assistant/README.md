# আয়েশা (Ayesha) — Bangla AI Assistant

Arafat-এর নিজের কম্পিউটার পার্সোনাল অ্যাসিস্ট্যান্ট। বাংলায় কথা বলে,
বাংলা বোঝে, আর কম্পিউটারের সাধারণ কাজ (অ্যাপ/ওয়েবসাইট খোলা, টাইপ করা,
ক্লিপবোর্ড ইত্যাদি) করে দিতে পারে। মস্তিষ্ক হিসেবে নিজের কম্পিউটারেই
চলা **Ollama**-র লোকাল মডেল ব্যবহার করে — চ্যাটের লেখা কোনো ক্লাউডে যায় না।

## সৎ অবস্থা (Honest status)

- **Default avatar 2D sprite** — পালিশ করা ভাসমান 2D চরিত্র, emotion
  অনুযায়ী মুখ বদলায়, কথা বললে ঠোঁট নড়ে।
- **সত্যিকারের 3D-ও আছে (ঐচ্ছিক):** VRoid দিয়ে নিজের `.vrm` anime
  চরিত্র বানিয়ে `assets/models/ayesha.vrm`-এ রেখে
  `AYESHA_AVATAR_3D=1` বসালে three-vrm ওয়েব-ভিউতে 3D আয়েশা আসবে
  (blink/look-at/lipsync/expression সহ)। Sample মডেল বান্ডল করা হয়নি
  (লাইসেন্সের কারণে) — `assets/models/README.md` দেখো।
- একটাই entry point: **`main.py`**। বাকি পুরোনো launcher ফাইলগুলো শুধু
  legacy alias — সবাই `main.main()`-ই চালায়।

## ইনস্টল (Windows) — সবচেয়ে সহজ উপায় ⭐

শুধু দুটো জিনিস আগে থেকে থাকলেই হবে: **Python 3.10+** আর ইন্টারনেট।
তারপর ডাউনলোড করা ফোল্ডারে গিয়ে ডাবল-ক্লিক করো:

```
setup_and_run.bat
```

এটা নিজে নিজে: `.venv` বানাবে → যা package নেই ইনস্টল করবে →
Ollama আছে কিনা দেখবে (না থাকলে winget দিয়ে ইনস্টলের চেষ্টা) →
মডেল `qwen3:1.7b` না থাকলে ডাউনলোড করবে → offline STT/OCR-এর
ঐচ্ছিক অংশ পরীক্ষা করবে → মাইক/স্পিকার দেখবে → **Ayesha চালু করবে**।
প্রতিটা ধাপে বাংলায় বার্তা আসবে; সমস্যা হলে কারণ + করণীয় বাংলায়
বলবে আর `ayesha_setup.log`-এ লগ থাকবে। বড় ডাউনলোডের আগে অনুমতি চায়।

পরের বার থেকে শুধু **`run.bat`** ডাবল-ক্লিক করলেই চলবে।

> সৎ কথা: প্রথমবার Python নিজে ইনস্টল করতে হবে
> (https://www.python.org/downloads/ — "Add python.exe to PATH" টিক দিও)।
> Ollama/মডেল ডাউনলোডে ইন্টারনেট লাগবে। Offline STT মডেল আর 3D VRM
> মডেল ঐচ্ছিক — নিচে দেখো। কোনো setup-ই ১০০% সমস্যাহীন হওয়ার
> গ্যারান্টি দিতে পারে না, তবে ব্যর্থ হলে এটা বাংলায় বুঝিয়ে বলবে।

### হাতে ইনস্টল (বিকল্প)

```bat
pip install -r requirements.txt
ollama pull qwen3:1.7b
python main.py
```

Bootstrap সরাসরি: `python bootstrap.py --help`
(`--check-only` = শুধু কী আছে/নেই দেখাও, `--yes` = অনুমতি ধরে নাও)।

মডেল/ঠিকানা বদলাতে চাইলে environment variable:
`AYESHA_OLLAMA_MODEL` (default `qwen3:1.7b`),
`AYESHA_OLLAMA_URL` (default `http://127.0.0.1:11434`)। `.env.example` দেখো।

## চালানো

```bat
python main.py
```

## Wake-word listener, Offline শোনা ও Privacy ⚠️

"আয়েশা" ডাক শুনে সাড়া দেওয়ার listener **default অবস্থায় বন্ধ**।
GUI-র toggle দিয়ে বা `AYESHA_LISTENER_ENABLED=1` দিয়ে চালু করা যায়।

**সেরা উপায় — সম্পূর্ণ অফলাইন (কথা PC-র বাইরে যায় না):**

```bat
pip install faster-whisper
set AYESHA_STT_ENGINE=offline
set AYESHA_LISTENER_ENABLED=1
python main.py
```

প্রথমবার Whisper মডেল (`small`, ~500 MB) নিজে নেমে যাবে, তারপর
ইন্টারনেট ছাড়াই বাংলা বুঝবে। openWakeWord থাকলে wake-word-ও
লোকালি ধরা পড়ে। বিস্তারিত: `models/README.md`।

**সতর্কতা:** `AYESHA_STT_ENGINE=google` (default) হলে মাইকের অডিও
**Google-এর সার্ভারে যায়**। Privacy চাইলে offline-ই ব্যবহার করো।

## ফিচার

- বাংলা চ্যাট (লোকাল Ollama মডেল, `qwen3:1.7b`)
- বাংলা কণ্ঠে উত্তর (Edge-TTS, `bn-BD` voice; ইন্টারনেট লাগে)
- ভাসমান 2D avatar, emotion expression সহ
- কম্পিউটার automation: অ্যাপ/সাইট খোলা (YouTube, Google, Notepad,
  VS Code, WhatsApp, Telegram, Discord, Spotify ইত্যাদি), টাইপিং, ক্লিপবোর্ড
- **নিরাপত্তা:** delete/send/system-এর মতো ঝুঁকিপূর্ণ কাজে আয়েশা আগে
  তোমার confirmation চায় — অনুমতি ছাড়া করে না
- স্মৃতি (memory): আগের কথা/পছন্দ মনে রাখে (লোকাল ফাইলে; `.gitignore`-এ
  আছে, repo-তে ওঠে না)
- ঐচ্ছিক cloud LLM plugin: OpenAI / Gemini / DeepSeek — env-এ যথাক্রমে
  `OPENAI_API_KEY` / `GEMINI_API_KEY` / `DEEPSEEK_API_KEY` বসালে কাজ করে;
  key না থাকলে plugin পরিষ্কার জানিয়ে দেয়, ভুয়া উত্তর দেয় না
- **রিমাইন্ডার:** "১০ মিনিট পরে আমাকে পানি খেতে মনে করিয়ে দিও",
  "আগামীকাল সকাল ৯টায় …", "আমার রিমাইন্ডারগুলো দেখাও" — SQLite-এ
  থাকে, restart হলেও থাকে, সময় হলে কণ্ঠে + avatar দিয়ে মনে করায়
- **স্ক্রিন দেখা:** "স্ক্রিনে কী আছে দেখো" — আগে অনুমতি চায়, তারপর
  screenshot + OCR (বাংলা+ইংরেজি); `AYESHA_VISION_MODEL=llava` জাতীয়
  vision মডেল থাকলে Ollama দিয়ে বর্ণনাও দেয়
- **Offline wake word + বাংলা STT** (faster-whisper/Vosk/openWakeWord)
- **3D VRM avatar** (ঐচ্ছিক, নিজের `.vrm` মডেল লাগবে — উপরে দেখো)
- **Local API:** `python main.py --api` — localhost-এ `/health`, `/chat`

## Project structure

```
main.py                  # একটাই entry point (chat window + avatar + voice)
core/                    # brain, memory, intent, assistant (process(text) -> {'reply': ...})
automation/              # কম্পিউটার চালানোর skill (automation/skills/)
ai/                      # সহায়ক AI মডিউল
ui/                      # floating avatar (2D sprite)
voice/                   # STT/TTS
background_listener.py   # wake-word listener (default বন্ধ, উপরে privacy নোট)
plugins/                 # Qwen (Ollama, default) + OpenAI/Gemini/DeepSeek
services/                # keyboard/mouse/clipboard/window/audio/screen
system/                  # window_manager
database/                # লোকাল স্মৃতি (git-এ ওঠে না)
assets/                  # avatar ছবি/সাউন্ড
vision/                  # স্ক্রিন দেখা (screenshot + OCR + vision model)
api/                     # local HTTP API + Ollama/OpenAI client
utils/                   # helper/decorator/timer
skills/                  # skill registry (JSON সংজ্ঞা + runner)
models/                  # offline STT/wake-word মডেলের নির্দেশ
tests/                   # automated test (python -m unittest discover -s tests)
legacy/manual_tests/     # পুরোনো manual পরীক্ষার স্ক্রিপ্ট (অ্যাপের অংশ নয়)
bootstrap.py             # setup: যা নেই খুঁজে ইনস্টল করে চালু করে
setup_and_run.bat        # ⭐ প্রথমবার ডাবল-ক্লিক
run.bat                  # পরের বার ডাবল-ক্লিক
installer.py             # অনুমতি নিয়ে requirements ইনস্টল করে
build_app.spec, build.bat# PyInstaller দিয়ে .exe বানানো (Ollama আলাদা লাগবেই)
```

**Cleanup note (2026-12):** আগে যেসব ফাইল খালি (0-byte) ছিল —
`api/`, `vision/`, `utils/`, `system/`, `skills/`, `plugins/plugins/`,
avatar lipsync, voice STT/TTS — সবগুলোতে এখন আসল working code আছে
আর অ্যাপের সাথে যুক্ত। শুধু খাঁটি ডুপ্লিকেট/ভাঙা entry point
(`ai.py` নাম-সংঘর্ষ, `main_fixed.py` escape-ভাঙা, `cpu/` নেস্টেড কপি)
সরানো হয়েছে। পুরোনো manual test স্ক্রিপ্ট মুছা হয়নি —
`legacy/manual_tests/`-এ রাখা আছে; আসল automated test `tests/`-এ।

## আয়েশাকে ছোঁয়া — ক্লিকের নিয়ম 🖱️

আয়েশা স্ক্রিনে ভাসে **কোনো উইন্ডো ফ্রেম ছাড়াই** — ক্রস (×) বাটন নেই,
মিনিমাইজ বাটন নেই, বর্ডার/টাইটেল বারও নেই।

- **একবার ক্লিক:** আয়েশা ব্যথা পাবে! 😣 অবাক/ব্যথার মুখ করে ছোট্ট
  ঝাঁকুনি দিয়ে বলবে, "আউচ! ব্যথা পেলাম তো"।
- **টেনে ধরে নাড়ানো (drag):** আয়েশাকে স্ক্রিনের যেকোনো জায়গায়
  সরানো যাবে (এতে ব্যথা পাবে না)।
- **ডাবল ক্লিক:** আয়েশা মিনিমাইজ হয়ে Windows taskbar-এ চলে যাবে।
  Taskbar-এর আইকনে ক্লিক করলেই আবার ফিরে আসবে।
- **তাড়াতাড়ি ৪–৫ বার ক্লিক:** আয়েশা বিদায় বলে অ্যাপটা পুরোপুরি
  বন্ধ হয়ে যাবে।
- **রাইট ক্লিক:** মেনু আসবে (লুকানো/মিনিমাইজ/বন্ধ)।

## মাইক ও অস্পষ্ট কথা 🎤

আয়েশা সবসময় শোনার জন্য তৈরি: মাইকের শব্দে noise suppression আর
auto-gain (AGC) থাকে, voice activity detection দিয়ে কথা আর নীরবতা
আলাদা করে, "আয়েশা" ডাকটা একটু ভুল শুনলেও (আইশা/আয়সা…) বুঝে নেয়।
কথা একটু অস্পষ্ট হলেও বাংলা normalization + fuzzy intent matching
দিয়ে সঠিক কমান্ড বোঝার চেষ্টা করে — যেমন "ইউটুব খলো" বললেও
YouTube-ই খুলবে। সত্যিই বুঝতে না পারলেই কেবল আবার বলতে বলবে।
ঝুঁকিপূর্ণ কাজে আগের মতোই অনুমতি চাইবে।

ভালো ফলের জন্য: মাইক মুখের কাছাকাছি রাখো, Windows Settings →
Privacy → Microphone-এ Python-কে অনুমতি দাও, আর সম্ভব হলে
`AYESHA_STT_ENGINE=offline` (faster-whisper) ব্যবহার করো — বাংলায়
সবচেয়ে নির্ভুল আর কথা PC-র বাইরে যায় না।

## আয়েশা নিজে থেকে খোঁজ নেবে 💗

আয়েশা শুধু ডাকলেই সাড়া দেয় না — নিজে থেকেও খোঁজ নেয়:
সকালে শুভেচ্ছা জানিয়ে দিনের পরিকল্পনা জিজ্ঞেস করে, মাঝে মাঝে
"কেমন আছো? পানি খেয়েছো তো?" বলে, অনেকক্ষণ কাজ করলে বিরতি/চোখের
বিশ্রামের কথা মনে করায়, আগের কথা ধরে ফলো-আপ করে ("কাল বলেছিলে…")।
রাতে (quiet hours, default রাত ১১টা–সকাল ৭টা) বিরক্ত করবে না।

নিয়ন্ত্রণ: `AYESHA_PROACTIVE=0` (বন্ধ), `AYESHA_PROACTIVE_LEVEL=
low|normal|high`, `AYESHA_QUIET_START` / `AYESHA_QUIET_END`।
ঝুঁকিপূর্ণ কোনো কাজ নিজে থেকে করে না — আগে জিজ্ঞেস করে।

## ক্যারেক্টার বদলানো 👗 (আলাদা আলাদা মেয়ে!)

দুজন **আলাদা ক্যারেক্টার** আছে — অ্যাপে avatar বদলানোর মতোই:
বদলালে অন্য মেয়ে আসবে, তার নিজের চেহারা আর নাম নিয়ে।
মস্তিষ্ক আর স্মৃতি দুজনেরই একই থাকবে।

1. **কিমোনো আয়েশা** (ডিফল্ট) — ক্রিম কিমোনোয় লাল ফুল, কালো-লাল
   ওবি, ছোট বব চুলে লাল ফুলের কাঁটা, খুব কিউট চিবি মেয়ে।
2. **কালো ড্রেসের নীলা** — ছোট বাদামি বব চুল, কালো হাই-নেক
   স্লিভলেস ড্রেস।

দুজনেই লাইভ অ্যানিমেটেড: চোখ পিটপিট, শ্বাসের দোল, কাপড় ও চুলের
হালকা দোল, কথা বললে মুখ নড়ে, "হাত নাড়ো / নাচো / দৌড়াও / হাঁটো"
সব কমান্ডে নড়ে। আরও সাজ: ক্লাসিক, গোলাপি, আকাশি, উৎসবের সাজ।

বদলানোর উপায়:
- ভাসমান মেয়েটায় **রাইট ক্লিক → ক্যারেক্টার বদলাও / সাজ** → নাম বেছে নাও
- মুখে বলো: **"ক্যারেক্টার বদলাও"**, **"নীলাকে আনো"**, **"আয়েশাকে আনো"**
- আকার আর স্বচ্ছতাও রাইট ক্লিক মেনু থেকেই; পছন্দটা সেভ থাকে।
সবাইকে একসাথে দেখতে: `assets/previews/all_variants.png`।

## নিজের ছবি যোগ করো ➕🖼️

তুমি নিজেও নতুন ক্যারেক্টার যোগ করতে পারো, খুব সহজ:

1. মূল উইন্ডোর **"➕ আমার ছবি যোগ করো"** বাটনে ক্লিক করো
   (অথবা রাইট ক্লিক → ক্যারেক্টার বদলাও → "আমার ছবি যোগ করো",
   অথবা মুখে বলো **"আমার ছবি যোগ করো"**)।
2. তোমার ছবিটা বেছে নাও (png / jpg / webp)।
3. তার নাম লেখো, যেমন "রিয়া"।
4. ব্যস! ব্যাকগ্রাউন্ড নিজে নিজে মুছে যাবে, চোখ পিটপিট/নাচ/হাত
   নাড়াসহ সব অ্যানিমেশন তৈরি হয়ে সে স্ক্রিনে এসে যাবে, আর
   ক্যারেক্টার তালিকাতেও থেকে যাবে।

ভালো ফলের জন্য: সাদা বা একরঙা ব্যাকগ্রাউন্ডে পুরো শরীরের
সামনের দিকে তাকানো অ্যানিমে ছবি (স্টিকার ধরনের) সবচেয়ে ভালো।

## আয়েশার কণ্ঠ বাছাই 🎙️

অনেকগুলো কণ্ঠ আছে — বেশিরভাগই মেয়েলি কিউট: **কিউট আয়েশা, মিষ্টি,
নরম, নবনীতা, তানিশা কিউট, তানিশা, ছোট্ট আয়েশা**, আর ছেলেলি
**প্রদীপ, ভাস্কর**। মূল উইন্ডোর কণ্ঠ-তালিকা থেকে বেছে **"শুনে দেখো"**
চাপলেই preview শুনতে পাবে। পছন্দটা সেভ থাকে। মুখে বললেও হবে:
**"ভয়েস বদলাও"** বললেই পরের কণ্ঠে চলে যাবে।

## আয়েশাকে নাড়ানো 💃

মুখে বা লিখে বললেই আয়েশা নড়বে:
**"হাত নাড়ো"**, **"নাচো"** (নাচ), **"দৌড়াও"**, **"হাঁটো"**, **"লাফ দাও"**,
**"ঘুরো"**, **"এদিকে যাও / ওদিকে যাও / উপরে যাও / নিচে যাও"**,
**"বসো"**, **"ঘুমাও"**, **"থামো"**। প্রতিবার মিষ্টি করে সাড়াও দেবে।
3D VRM avatar থাকলে একই কমান্ডে সেও নড়বে।

## আয়েশা কম্পিউটারে যা যা করতে পারে 🖥️

তুমি বসে থাকবে, মুখে বলবে — আয়েশা কাজটা করে দেবে। **বড়/ঝুঁকির কাজে
আগে সে বুঝে বলবে কী করতে যাচ্ছে, জিজ্ঞেস করবে "করবো?", তুমি "হ্যাঁ"
বললেই করবে।** সব কাজ `ayesha_actions.log`-এ লেখা থাকে।

- **অ্যাপ/ওয়েবসাইট:** "Chrome খোলো", "নোটপ্যাড খোলো/বন্ধ করো",
  "Facebook খোলো", "এটা search দাও: …", "গুগলে আবহাওয়া খুঁজো",
  "ইউটিউবে লালন গান চালাও", "নতুন ট্যাব খোলো", "পেছনে যাও",
  "নিচে স্ক্রল করো", "পেজটা পড়ে শোনাও"। পরপরও বলা যায়:
  "Chrome খোলো তারপর ইউটিউবে গান খুঁজো"।
- **ফাইল/ফোল্ডার:** খোলা, নতুন ফোল্ডার/ফাইল বানানো, নাম বদল, সরানো,
  কপি, মুছে ফেলা (মুছতে গেলে অবশ্যই অনুমতি নেবে), "ফাইল খুঁজো report"।
- **সিস্টেম:** "ভলিউম বাড়াও/কমাও/৫০ করো", brightness, "স্ক্রিনশট নাও",
  "লক করো", "ঘুম পাড়াও" (sleep), "রিস্টার্ট করো",
  **"কম্পিউটার বন্ধ করো" (shutdown)** — অনুমতির পর ১৫ সেকেন্ড সময়
  থাকবে, "শাটডাউন বাতিল করো" বললেই বাতিল।
- **টাইপ/মাউস:** "টাইপ করো হ্যালো" (অনুমতি নিয়ে), কপি/পেস্ট/সেভ শর্টকাট।
- **কমান্ড:** "কমান্ড চালাও: ipconfig" — ঠিক কী চলবে দেখিয়ে অনুমতি নেবে।
  ডিস্ক ফরম্যাট জাতীয় ধ্বংসাত্মক কমান্ড অনুমতি দিলেও চলবে না।

## মেসেজ পাঠানো 💬

"WhatsApp-এ রহিমকে মেসেজ দাও: কাল আসবো" বললে আয়েশা WhatsApp খুলে
রহিমকে খুঁজে মেসেজ লিখবে — কিন্তু **পাঠানোর আগে পুরো মেসেজ আর কার
কাছে যাচ্ছে পড়ে শোনাবে, তুমি "হ্যাঁ" বললেই পাঠাবে।** Messenger,
Facebook, Gmail-ও একইভাবে। প্রথমবার তোমাকেই নিজে লগইন করে রাখতে হবে
(WhatsApp QR স্ক্যানসহ) — আয়েশা কখনো পাসওয়ার্ড চায় না, রাখেও না।
মানুষ খুঁজে না পেলে ভুল মানুষকে পাঠানোর বদলে থেমে জানাবে।

## আইডি সেভ ও অটো-লগইন 🔐

"আমার আইডি সেভ করো" বললে একটা জানালা খুলবে — ওখানে সাইট, ইউজারনেম,
পাসওয়ার্ড (লুকানো থাকে) নিজে টাইপ করে সেভ করো। **পাসওয়ার্ড মুখে
বলো না, চ্যাটে লিখো না।** পাসওয়ার্ড Windows Credential Manager-এ
এনক্রিপ্ট হয়ে থাকে, কোনো ফাইলে সাধারণ লেখা হিসেবে থাকে না; আয়েশা
কখনো পাসওয়ার্ড পড়ে শোনায় না, দেখায় না, লগেও লেখে না।
তারপর "আমার Facebook আইডিটা লগইন করো" বললে অনুমতি নিয়ে নিজে লগইন
করে দেবে। OTP/2FA/captcha এলে থেমে তোমাকে করতে বলবে।
"কী কী আইডি সেভ আছে" / "Facebook আইডি মুছে দাও" বললেই তালিকা/মুছে যাবে।

## ডিজাইন ও এডিটিং 🎨

- **ছবি:** ক্রপ, সাইজ বদল, ফিল্টার (সাদা-কালো/সেপিয়া/ভিনটেজ…),
  ছবিতে বাংলা লেখা, ব্যাকগ্রাউন্ড ব্লার — বিল্ট-ইন।
  ব্যাকগ্রাউন্ড পুরো সরাতে optional `rembg` লাগবে।
- **ডিজাইন:** "পোস্টার বানাও: …", ব্যানার, YouTube থাম্বনেইল — বাংলা
  লেখাসহ তৈরি করে খুলে দেখাবে।
- **ডকুমেন্ট:** চিঠি/রচনা/ডকুমেন্ট (Word optional, txt/md বিল্ট-ইন),
  Excel/CSV টেবিল, PowerPoint (optional)।
- **ভিডিও:** কাটা/জোড়া/সাবটাইটেল — `ffmpeg` থাকলে
  (`winget install Gyan.FFmpeg`)।
- **কোড:** ফাইল লিখে VS Code/Notepad-এ খুলে দেওয়া।
সব আউটপুট `Documents/Ayesha-Output` ফোল্ডারে সেভ হয়।

## অসীম মেমোরি 🧠

"মনে রাখো আমার বোনের নাম রিয়া" বললেই আয়েশা চিরদিনের জন্য মনে রাখবে —
যত খুশি, কোনো সীমা নেই (SQLite ডেটাবেস)। গুরুত্বপূর্ণ কথা নিজে থেকেও
ধরে রাখে। "আমার বোনের নাম মনে আছে?" জিজ্ঞেস করলেই মনে থেকে উত্তর দেবে।
"তোমার কী কী মনে আছে", "মেমোরি খুঁজো …", "ওটা বদলে … রাখো",
"এটা ভুলে যাও" (অনুমতি নিয়ে), ভুলে মুছে ফেললে "ফিরিয়ে আনো" (undo),
"সব মেমোরি ডিলিট করো" (জোরালো অনুমতি নিয়ে), "মেমোরি ব্যাকআপ নাও"।
মেমোরি থাকে `Documents/Ayesha-Data` ফোল্ডারে — অ্যাপ আবার ইনস্টল
করলেও ওই ফোল্ডার থাকলেই সব মনে থাকবে। পাসওয়ার্ড মেমোরিতে কখনো
রাখা হয় না, ওটা শুধু vault-এ।

## গতি ও মসৃণতা ⚡

সাধারণ কমান্ড (অ্যাপ খোলা, ভলিউম, নাচো…) LLM ছাড়াই সঙ্গে সঙ্গে হয়।
ভাবতে হলে আয়েশা আগে ছোট্ট করে সাড়া দেয় ("হুম, এক সেকেন্ড…"), তারপর
উত্তর তৈরি হতে হতে বাক্য ধরে ধরে বলতে থাকে — পুরো উত্তর শেষ হওয়ার
অপেক্ষা করে না। মডেল মেমোরিতে গরম থাকে। গতি নির্ভর করে: PC-র RAM
(৮GB+ ভালো), GPU থাকলে অনেক দ্রুত, মডেলের সাইজ (ছোট `qwen3:1.7b`
default = fast mode), আর Edge-TTS-এর জন্য ইন্টারনেট (অফলাইন কণ্ঠ
`pyttsx3` দ্রুত কিন্তু কম মিষ্টি)। ভারী কাজ সব ব্যাকগ্রাউন্ডে চলে,
তাই আয়েশা/উইন্ডো কখনো আটকে যায় না। RAM কম হলে নিজে থেকে low-RAM
mode ধরে নেয়।

## একসাথে অনেক কাজ 🔀

বড় কাজ দিয়ে মাঝখানে অন্য প্রশ্ন করলেও আয়েশা উত্তর দেবে, পেছনের
কাজ চলতেই থাকবে; শেষ হলে নিজে জানাবে। "কাজটা কতদূর?" বললে অগ্রগতি
বলবে, "কাজটা বাতিল করো" / "থামিয়ে রাখো" / "আবার শুরু করো"ও চলবে।
সে বলার মাঝখানে তুমি বললেই সে থেমে তোমার কথা শুনবে (barge-in)।

## কম্পিউটার অন করা — সত্যি কথা 🔌

কম্পিউটার **পুরোপুরি বন্ধ (shutdown)** থাকলে আয়েশা ডাক শুনতে পায়
না — তখন কোনো সফটওয়্যারই চলে না, এটা কারো পক্ষেই সম্ভব নয়। যা সম্ভব:
- **"অটো স্টার্ট চালু করো"** — PC চালু করে লগইন করলেই আয়েশা নিজে আসবে।
- shutdown-এর বদলে **sleep**-এ রাখলে নির্দিষ্ট সময়ে (wake timer)
  PC জেগে উঠে আয়েশা আসতে পারে — রিমাইন্ডারের জন্যও।
- **ফোন থেকে Wake-on-LAN:** একই Wi-Fi-তে ফোনের Wake On Lan অ্যাপে
  PC-র MAC address বসিয়ে Wake চাপলেই PC জাগবে ("ফোন থেকে জাগানোর
  উপায় বলো" বললে আয়েশা MAC addressসহ বুঝিয়ে দেবে)। আগে Device
  Manager-এ network adapter-এর wake অনুমতি + BIOS-এ Wake on LAN
  চালু করতে হবে।
- **BIOS scheduled power-on:** BIOS সেটিংসে প্রতিদিন নির্দিষ্ট সময়ে
  PC নিজে চালু হওয়ার অপশন (Resume by RTC Alarm) থাকে।

## এক আয়েশা, দুই জায়গায় — PC + ফোন 📱💻

আয়েশার মস্তিষ্ক আর মেমোরি একটাই — কম্পিউটারে। ফোনের "আয়েশা রিমোট"
তারই মুখ আর হাত ফোনে। তাই ফোনে বললেও সে PC-তে কাজ করে, PC-তে
বললেও ফোনের খবর জানে, আর যা মনে রাখে দুই জায়গা থেকেই মনে থাকে।
"কম্পিউটারে Chrome খোলো" বললে PC-তে হবে, "ফোনে WhatsApp খোলো"
বললে ফোনে; কিছু না বললে সে বুঝে নেয় কোনটা কোথায় হওয়া উচিত।
ফোন রিমোট: একই Wi-Fi-তে PIN দিয়ে জোড়া লাগাও, হোম স্ক্রিনে
"আয়েশা রিমোট" অ্যাপ বসাও, মুখে বলো বা লিখো, বড় বোতামে লক/ঘুম/বন্ধ।
ফোনের কাজও করে: WhatsApp চ্যাট খুলে মেসেজ সাজিয়ে দেয় (পাঠানো
তুমি চাপবে), কল/SMS-এর জানালা খোলে (নিশ্চিত করা তোমার হাতে)।
বাইরে থেকে চালাতে Tailscale ব্যবহার করা যায় (দুই ডিভাইসেই বসালে
নিরাপদ ব্যক্তিগত নেটওয়ার্ক হয়)। সহজ ধাপ: `সেটআপ-গাইড.txt` পড়ো।
সত্যি কথা: PWA অ্যাপ খোলা থাকলেই "আয়েশা" ডাকে সাড়া দেয়; সারাদিন
ব্যাকগ্রাউন্ডে শোনার আসল উপায় APK foreground service
(`android-wrapper/`-এ কাঠামো + নির্দেশ আছে)।

## Troubleshooting

- **মাইক কাজ করে না:** Windows Settings → Privacy → Microphone-এ Python-কে
  অনুমতি দাও। ঠিক মাইক default কিনা দেখো।
- **PyAudio ইনস্টল হয় না:** Windows-এ সাধারণত wheel থেকে হয়। না হলে
  `pip install pipwin && pipwin install pyaudio`, অথবা Python 3.10/3.11
  ব্যবহার করো (নতুন Python-এ wheel দেরিতে আসে)।
- **Ollama নেই / বন্ধ:** আয়েশা crash করবে না — fallback উত্তর দেবে আর
  জানাবে Ollama চালু করতে। `ollama serve` চলছে কিনা আর
  `ollama pull qwen3:1.7b` করা আছে কিনা দেখো।
- **কণ্ঠ আসে না:** Edge-TTS-এর ইন্টারনেট লাগে; না থাকলে offline
  fallback (pyttsx3) চেষ্টা করা হয়।
- **.exe বানানো (Windows-এই বানাতে হয়):** `pip install pyinstaller`
  তারপর `build_setup.bat` — এতে `dist/AyeshaSetup.exe` (bootstrap:
  যা নেই ডাউনলোড/ইনস্টল করে Ayesha চালু করে) আর অ্যাপের exe দুটোই
  হবে। AyeshaSetup.exe প্রজেক্ট ফোল্ডারের পাশে রেখে চালাতে হয়।
  .exe-র ভেতরে Ollama/মডেল থাকে না — bootstrap সেগুলো নামিয়ে নেয়।

---

## English summary

**Ayesha** is Arafat's personal Bangla computer assistant: Bangla chat
powered by a local Ollama model (`qwen3:1.7b` at `http://127.0.0.1:11434`,
configurable via `AYESHA_OLLAMA_MODEL` / `AYESHA_OLLAMA_URL`), Bangla
Edge-TTS voice, a floating **2D sprite avatar** (a VRM 3D avatar via a
three-vrm web view is the future path, not current reality), and desktop
automation with confirmation prompts for risky actions. The wake-word
listener is **off by default**; offline Bangla STT via faster-whisper
(`AYESHA_STT_ENGINE=offline`) keeps audio on the PC, while Google STT
sends audio to Google — read the privacy warning above. Easiest install
on Windows: install Python 3.10+, then double-click
`setup_and_run.bat` (bootstrap installs missing packages/Ollama/model
and launches Ayesha); later launches use `run.bat`. Reminders, screen
vision (with confirmation), and an optional VRM 3D avatar are included.

## License

All rights reserved © 2026 Arafat. See `LICENSE`.

## 📱 আয়েশা রিমোট APK (ফোনের অ্যাপ) — v1.0

`AyeshaRemote.apk` এই জিপের ভেতরেও আছে, আলাদাও দেওয়া হয়েছে।
সোর্স: `ayesha-remote-app/`।

- **২৪ ঘণ্টা শোনে:** foreground service + boot restart + ব্যাটারি
  ছাড়। স্ক্রিন বন্ধ/লক/অন্য অ্যাপে (Facebook ইত্যাদি) থাকলেও
  "আয়েশা" ডাকলেই "বলো, শুনতেছি" — অ্যাপে ঢুকতে হয় না।
  ভাসমান ছোট আয়েশা (overlay bubble) অন্য অ্যাপের উপর থাকে।
- **ফোনের সব কাজ ফোনেই** (কম্পিউটার ছাড়া): কল, SMS, WhatsApp,
  টর্চ, অ্যাপ খোলা, স্মৃতি, নোট/টু-ডু/খরচ, গল্প/কৌতুক/খেলা,
  খবর/আবহাওয়া/নামাজ, ছবি বানানো, ফোন খুঁজো, SOS, রুটিন,
  অনেকক্ষণ চুপ থাকলে খোঁজ নেওয়া, ব্যাটারি কমলে জানানো।
- **ফোন থেকে কম্পিউটার:** PIN পেয়ারিং (পোর্ট 8765), বাসায় LAN,
  বাইরে Tailscale (ফ্রি, একই Wi-Fi লাগে না), Wake-on-LAN,
  অফলাইন কিউ, একই স্মৃতি সিঙ্ক। দিক একটাই: ফোন → কম্পিউটার।
- **অনুমতি:** বড় কাজে PC ও ফোন দুই জায়গাতেই জিজ্ঞেস করে;
  যেকোনো এক জায়গা থেকে হ্যাঁ/না দিলেই হয়, অন্যটা মিলিয়ে যায়।
  সময় পেরিয়ে গেলে বাতিল।
- **হেল্প বক্স:** অ্যাপের ভেতরের AI সহকারী। Muse নিজে বসানো
  যায় না — ফ্রি Gemini (প্রথম পছন্দ) / Groq / PC Ollama দিয়ে
  চলে, key ফোনে এনক্রিপ্ট করে থাকে। বদল ব্যাকআপ+undo সহ।
- **ছবি থেকে লাইভ ক্যারেক্টার:** ছবি দিলে/শেয়ার করলে
  ব্যাকগ্রাউন্ড মুছে পিটপিট/দোলসহ লাইভ অবতার।
- **কম্পিউটারে সবসময় চালু:** Windows startup-এ নাম লেখা হয়,
  `ayesha_always_on.bat` watchdog বন্ধ হলেও আবার তোলে।
- বসানো: APK ট্যাপ → "অজানা অ্যাপ" অনুমতি → সব অনুমতি →
  ব্যাটারি ছাড় → "সবসময় শোনা চালু করো"। বিস্তারিত বাংলা
  গাইডে (`সেটআপ-গাইড.txt`)।

## v1.3 (2026-12-28)
- Phone: recognizer beep suppressed (all beep streams muted/restored,
  offline recognizer, longer silence, restart backoff, watchdog fixed).
- One toggle mic button only (tap ON, tap again OFF, debounced).
- Fixed special access: accessibility/notification services now
  `exported=true` (system could not bind them before), correct
  restricted-settings sequence (try → denied → App info ⋮ → retry),
  deep-link intents, overlay auto-shows after grant, SMS read/receive
  permissions, permanently-denied runtime permissions route to App info.
- Brightness verifies the write and opens the correct settings page;
  phone lock uses accessibility GLOBAL_ACTION_LOCK_SCREEN first,
  then device admin, else opens activation.
- Trust: no ads/tracking, data stays on phone + own PC, full source
  included, same signing key as before so updates install over the old
  app. Play Protect / Windows Defender may warn because the app is
  sideloaded/unsigned — scripts are plain readable text, no obfuscation.
- PC: ultra-premium header, suggestion chips, single toggle mic.
