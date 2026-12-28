# Legacy manual tests

এই ফোল্ডারের স্ক্রিপ্টগুলো Arafat-এর পুরোনো **manual** পরীক্ষার স্ক্রিপ্ট —
import করে print করে দেখা, মাইক শোনা, `input()` লুপ ইত্যাদি। এগুলো
Ayesha অ্যাপের অংশ **নয়**, automated test suite-ও নয়, এবং অনেকগুলোই
পুরোনো/বদলে যাওয়া API-র ওপর লেখা, তাই চালালে error আসতে পারে।

ইতিহাস হিসেবে রাখা হয়েছে, মুছে ফেলা হয়নি। আসল entry point হলো
রুটের `main.py`; নতুন automated test এখানে নয়, আলাদা `tests/`-এ যাবে।

- রুট থেকে আনা: ৩৪টি `*_test.py`, `INTEGRATION_TESTS.py`,
  `PERFORMANCE_TEST.py`, `DEPLOYMENT_GUIDE.py`, `ocr_debug.py`,
  `plugins/plugin_test.py`
- `tests_old/` — আগের `tests/` ফোল্ডারটা হুবহু (manual স্ক্রিপ্টই ছিল)
