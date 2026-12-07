import numpy as np
from scipy.signal import periodogram

from experiments.realtime_response.band_envelope import BandEnvelope, POWER_SCALE, SIZE, TAPER


def test_shorter_hop_retains_fast_modulation_and_slow_path_suppresses_alias():
    track=BandEnvelope(32750,33000,200)
    for i in range(160):
        t=i/10+np.arange(SIZE)/400000
        x=(1+.15*np.sin(2*np.pi*2.375*t)+.45*np.sin(2*np.pi*9.5*t))*np.sin(2*np.pi*32850*t)
        aligned=abs(np.fft.rfft((x-x.mean())*TAPER))**2*POWER_SCALE
        track.append((i+1)/10,x,aligned)
    assert len(track.fast)==637 and len(track.slow)==160
    fast=np.array([v for t,v in track.fast if t>2])
    slow=np.array([v for t,v in track.slow if t>2])
    def power(y,fs,freq):
        f,p=periodogram(y,fs,window="hann")
        return p[np.abs(f-freq)<.10].max()
    assert power(fast,40,9.5)>power(fast,40,.5)*100
    assert power(slow,10,.5)<power(slow,10,2.375)*.02
