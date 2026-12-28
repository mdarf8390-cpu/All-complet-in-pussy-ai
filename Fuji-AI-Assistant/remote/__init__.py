"""Phone remote for Ayesha: LAN server + Wake-on-LAN helpers.

See ``remote/server.py`` for the security model, honest Wake-on-LAN
limits, PWA/HTTPS caveats and the optional Tailscale setup.
"""

from .server import RemoteServer
from .wol import build_magic_packet, get_own_mac, send_magic_packet

__all__ = ["RemoteServer", "build_magic_packet", "get_own_mac",
           "send_magic_packet"]
