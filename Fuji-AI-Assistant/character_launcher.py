"""character_launcher.py — legacy alias.

Ayesha-র একটাই আসল entry point হলো ``main.py``। এই ফাইলটা শুধু পুরোনো
অভ্যাস/শর্টকাটের জন্য রাখা হয়েছে; এটি সরাসরি ``main.main()`` চালায়।
নতুন করে ``python main.py`` ব্যবহার করুন।
"""

from main import main

if __name__ == "__main__":
    main()
