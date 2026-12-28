"""Wake-on-LAN (WoL) helpers for Ayesha's phone remote.

Honest physics
--------------
A magic packet is a LAN broadcast.  It must be *sent by a device that is
already on the same LAN* (the phone on the same Wi-Fi, the router, or an
always-on device at home).  If the PC is fully off, Ayesha's server is off
too, so nothing on the PC can receive a "turn on" request -- this module
running on the PC can only wake *another* machine, or prove the packet
format.  For waking Arafat's own PC from his phone he needs a WoL sender
app on the phone (same Wi-Fi) configured with this PC's MAC address --
see ``remote/server.py``'s module docstring for the full setup, including
BIOS / Device Manager settings and router / Tailscale options.

WoL also only works if the PC's network adapter stays powered while the
PC sleeps / is shut down (wired Ethernet is far more reliable than Wi-Fi;
many laptops cannot wake from full shutdown over Wi-Fi at all).
"""

from __future__ import annotations

import re
import socket
import uuid
from typing import Dict

__all__ = ["build_magic_packet", "send_magic_packet", "get_own_mac",
           "normalize_mac"]

_MAC_HEX = re.compile(r"^[0-9A-Fa-f]{12}$")


def normalize_mac(mac: str) -> str:
    """Return ``AA:BB:CC:DD:EE:FF`` form, or raise ``ValueError``.

    Accepts ``AA:BB:CC:DD:EE:FF``, ``AA-BB-CC-DD-EE-FF``,
    ``AABB.CCDD.EEFF`` and bare ``AABBCCDDEEFF``.
    """
    cleaned = re.sub(r"[:\-.\s]", "", str(mac or ""))
    if not _MAC_HEX.match(cleaned):
        raise ValueError(
            f"MAC address ঠিক নয়: {mac!r} "
            "(উদাহরণ: AA:BB:CC:DD:EE:FF)")
    cleaned = cleaned.upper()
    return ":".join(cleaned[i:i + 2] for i in range(0, 12, 2))


def build_magic_packet(mac: str) -> bytes:
    """Build a WoL magic packet for *mac* (pure function, testable).

    Format: 6 bytes of 0xFF followed by the 6-byte MAC repeated 16 times
    (102 bytes total).  Raises ``ValueError`` for a malformed MAC.
    """
    mac_bytes = bytes.fromhex(normalize_mac(mac).replace(":", ""))
    return b"\xff" * 6 + mac_bytes * 16


def send_magic_packet(mac: str, broadcast: str = "255.255.255.255",
                      port: int = 9) -> Dict[str, object]:
    """Broadcast a magic packet for *mac* over UDP.

    Returns ``{"ok": bool, "message": str}`` and never raises for a bad
    MAC or a socket error.  The packet is sent a few times because UDP
    broadcast is fire-and-forget -- there is no acknowledgement, so
    ``ok: True`` only means "sent", not "the PC woke up".

    Remember: this only wakes a PC if the sender is on the same LAN as
    the target.  Sending from outside the home network (mobile data,
    another Wi-Fi) will not reach it unless the router forwards it or an
    always-on LAN device relays it.
    """
    try:
        packet = build_magic_packet(mac)
        target_mac = normalize_mac(mac)
    except ValueError as exc:
        return {"ok": False, "message": str(exc)}
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            for _ in range(3):
                sock.sendto(packet, (broadcast, int(port)))
    except OSError as exc:
        return {"ok": False,
                "message": f"Magic packet পাঠানো গেল না: {exc}"}
    return {"ok": True,
            "message": f"{target_mac}-এ Wake-on-LAN packet পাঠালাম। "
                       "PC জাগতে কয়েক সেকেন্ড লাগতে পারে।"}


def get_own_mac() -> str:
    """This PC's MAC address as ``AA:BB:CC:DD:EE:FF``.

    Uses :func:`uuid.getnode`, which returns the hardware address of a
    network interface.  Caveat: if Python cannot find a real MAC it
    invents a random one (recognisable by the multicast bit being set in
    the first octet) -- if WoL with this address does not work, check the
    real address with ``ipconfig /all`` (Windows) and use the Ethernet
    adapter's "Physical Address".
    """
    node = uuid.getnode()
    return ":".join(f"{(node >> shift) & 0xFF:02X}"
                    for shift in range(40, -1, -8))
