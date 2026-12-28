"""install_app.py — legacy alias for installer.py.

একটাই installer রাখা হয়েছে: ``installer.py`` (অনুমতি নিয়ে শুধু
requirements.txt ইনস্টল করে)। এই ফাইল সেটাই চালায়।
"""

from installer import main

if __name__ == "__main__":
    raise SystemExit(main())
