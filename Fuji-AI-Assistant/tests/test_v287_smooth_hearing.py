import math, struct, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from voice.audio_processing import FrameProcessor, normalize_utterance, rms, VADConfig
from voice.stt import SpeechToText

def tone(amp, sec=0.6, freq=180):
    return struct.pack('<%dh' % int(16000*sec),
        *[int(32767*amp*math.sin(2*math.pi*freq*i/16000)) for i in range(int(16000*sec))])

def test_faint_voice_detected_and_lifted():
    p = FrameProcessor()
    states=[]
    data=tone(0.004)  # very faint, far voice
    for i in range(0,len(data),960):
        out,st=p.process(data[i:i+960]); states.append(st)
    assert 'speech' in states, states
    assert rms(normalize_utterance(data)) > 0.08

def test_preroll_not_attenuated():
    p=FrameProcessor(); out,st=p.process(tone(0.002,0.03))
    assert rms(out) > 0.002  # gained, not 0.3x cut

def test_persistent_processor_and_config():
    stt=SpeechToText(); assert hasattr(stt,'_processor')
    c=VADConfig(); assert c.threshold_factor<=1.2 and c.min_rms<=0.0008
    assert 600<=c.end_silence_ms<=700
