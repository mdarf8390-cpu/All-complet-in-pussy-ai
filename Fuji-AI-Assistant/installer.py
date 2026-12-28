"""Ayesha installer — শুধু requirements.txt ইনস্টল করে, তাও অনুমতি নিয়ে।

কোনো silent install নেই: আগে জিজ্ঞেস করা হয়, ``y`` লিখলেই
``pip install -r requirements.txt`` চলবে। Ollama আলাদা করে ইনস্টল করতে
হয় (README.md দেখুন) — এই স্ক্রিপ্ট সেটা করে না।
"""

import subprocess
import sys
from pathlib import Path


def main() -> int:
    req = Path(__file__).resolve().parent / "requirements.txt"
    if not req.exists():
        print("requirements.txt পাওয়া যায়নি।")
        return 1
    print("এটি নিচের কমান্ডটি চালাবে:")
    print(f"  {sys.executable} -m pip install -r {req.name}")
    answer = input("চালাবো? (y/N): ").strip().lower()
    if answer not in ("y", "yes"):
        print("বাতিল করা হলো। কিছুই ইনস্টল হয়নি।")
        return 0
    return subprocess.call([sys.executable, "-m", "pip", "install", "-r", str(req)])


if __name__ == "__main__":
    raise SystemExit(main())
