"""Audio service — minimal, lazy imports, graceful degradation.

কোনো ভারী dependency import-time-এ লোড হয় না। Volume নিয়ন্ত্রণ
Windows-এ pycaw থাকলে কাজ করে; না থাকলে পরিষ্কারভাবে False/None ফেরত দেয়।
"""


class AudioService:
    def _endpoint(self):
        try:
            from ctypes import POINTER, cast

            from comtypes import CLSCTX_ALL
            from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume

            devices = AudioUtilities.GetSpeakers()
            interface = devices.Activate(
                IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
            return cast(interface, POINTER(IAudioEndpointVolume))
        except Exception:
            return None

    def get_volume(self):
        """0.0–1.0 volume, অথবা নিয়ন্ত্রণ সম্ভব না হলে None।"""
        endpoint = self._endpoint()
        if endpoint is None:
            return None
        try:
            return endpoint.GetMasterVolumeLevelScalar()
        except Exception:
            return None

    def set_volume(self, level: float) -> bool:
        endpoint = self._endpoint()
        if endpoint is None:
            return False
        try:
            endpoint.SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
            return True
        except Exception:
            return False

    def is_muted(self):
        endpoint = self._endpoint()
        if endpoint is None:
            return None
        try:
            return bool(endpoint.GetMute())
        except Exception:
            return None
