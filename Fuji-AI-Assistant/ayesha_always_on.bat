@echo off
chcp 65001 >nul
title Ayesha - সবসময় চালু
rem আয়েশা ২৪ ঘণ্টা চালু থাকবে: বন্ধ হয়ে গেলে নিজে আবার উঠবে (watchdog)।
rem কম্পিউটার চালু হলেই উঠতে setup-এর সময় Windows startup-এ নাম লেখা হয়।
cd /d "%~dp0"
:loop
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" main.py
) else (
  python main.py
)
echo আয়েশা বন্ধ হয়েছিল, ৫ সেকেন্ডে আবার চালু হচ্ছে...
timeout /t 5 /nobreak >nul
goto loop
