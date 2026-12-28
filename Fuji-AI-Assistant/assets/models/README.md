# আয়েশার 3D মডেল (VRM) — এখানে রাখো

এই ফোল্ডারে আয়েশার **সত্যিকারের 3D avatar**-এর মডেল ফাইল থাকে:

```
assets/models/ayesha.vrm
```

> **সৎ কথা:** রিপোতে কোনো sample 3D মডেল দেওয়া হয়নি। অন্যের বানানো anime
> মডেল বিলিয়ে দেওয়ার লাইসেন্স আমাদের নেই, আর ফাইলগুলো বড়ও হয়।
> তাই মডেলটা তোমাকেই বানাতে/জোগাড় করতে হবে — নিচে ফ্রি উপায় দেওয়া আছে।
> মডেল না থাকলে কিছু ভাঙবে না: আগের 2D sprite avatar-ই চলবে, আর 3D
> চালু করতে চাইলে অ্যাসিস্ট্যান্ট পরিষ্কার করে বলবে মডেল পাওয়া যায়নি।

## ফ্রি anime মডেল বানাও — VRoid Studio

1. **VRoid Studio** ডাউনলোড করো (ফ্রি, Windows/macOS):
   <https://vroid.com/en/studio>
2. নতুন character বানাও — চুল, চোখ, পোশাক, মুখের ভাব নিজের মতো সাজাও।
   আয়েশা যেমন দেখতে চাও, তেমনই বানাও! 🌸
3. উপরের মেনু থেকে **Export → Export as VRM** বেছে নাও।
   - Title/author-এ নিজের নাম দাও।
   - License সেটিংস নিজের পছন্দমতো রাখো (নিজের বানানো মডেল, তোমারই অধিকার)।
4. এক্সপোর্ট করা ফাইলটার নাম বদলে **`ayesha.vrm`** করে এই ফোল্ডারে রাখো:
   `assets/models/ayesha.vrm`

অন্য জায়গা থেকে মডেল নিলে (যেমন VRoid Hub) সেই মডেলের লাইসেন্স/শর্ত
আগে পড়ে নিও — সব মডেল সব কাজে ব্যবহারের অনুমতি থাকে না।

## 3D avatar চালু করো

মডেল রাখার পর environment variable দিয়ে চালু করো:

```powershell
# Windows PowerShell
$env:AYESHA_AVATAR_3D = "1"
python main.py
```

```bash
# Linux / macOS
AYESHA_AVATAR_3D=1 python main.py
```

মডেল অন্য কোথাও রাখতে চাইলে পথটা বলে দাও:

```powershell
$env:AYESHA_VRM_MODEL = "D:\models\my-ayesha.vrm"
```

```bash
AYESHA_VRM_MODEL=/home/you/models/my-ayesha.vrm AYESHA_AVATAR_3D=1 python main.py
```

## কেমন দেখাবে?

- `pywebview` ইনস্টল থাকলে (`pip install pywebview`) আয়েশা **transparent,
  সবসময় উপরে থাকা** ছোট জানালায় ভাসবে — ডেস্কটপের উপর সত্যিকারের 3D।
- না থাকলে ডিফল্ট browser-এ খুলবে। সেখানেও সব চলবে: চোখের পলক, মাউসের
  দিকে তাকানো, কথা বলার সময় মুখ নাড়ানো, emotion অনুযায়ী মুখের ভাব।
- নতুন মডেল পরীক্ষা করতে `.vrm` ফাইলটা viewer পেজে **drag & drop** করলেই
  হবে, double-click করলে file picker খুলবে।
- Viewer প্রথমবার three.js লাইব্রেরি CDN থেকে নামায়, তাই **প্রথম লোডে
  ইন্টারনেট লাগবে**। অফলাইনে চালাতে চাইলে `ui/vrm_avatar/viewer.html`-এর
  উপরের comment-এ লাইব্রেরি local-এ রাখার (vendoring) নির্দেশ আছে।

## Git-এ মডেল যাবে না

`.vrm` ফাইল বড় এবং ব্যক্তিগত, তাই সেটা git-এ commit করা উচিত নয়
(`.gitignore`-এ `assets/models/*.vrm` রাখা হয় — coordinator সেটা দেখবে)।
এই README-টাই শুধু রিপোতে থাকে, যাতে ফোল্ডারটা খালি না থাকে।
