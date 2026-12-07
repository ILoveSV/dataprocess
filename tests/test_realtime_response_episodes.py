from experiments.realtime_response.episodes import PulseActivity, SpectralEpisodes


def test_pulse_state_reports_confirmation_and_silence_separately():
    detector=PulseActivity()
    assert detector.step(.1,[.08])==[]
    assert detector.step(.2,[.15])==[]
    start,=detector.step(.3,[.29])
    assert start["start_s"]==.08 and start["confirmed_s"]==.3
    assert detector.step(.6,[])==[]
    end,=detector.step(1.1,[])
    assert end["last_pulse_s"]==.29 and end["confirmed_s"]==1.1


def test_spectral_episodes_require_matching_band_and_direction():
    d=SpectralEpisodes(confirm=2,release=2)
    r={(0,"candidate_band_gain",3):{},(1,"candidate_band_loss",3):{},
       (1,"candidate_band_gain",4):{}}
    for t in (.1,.2,.3):
        assert d.step(t,r)==[]
    assert d.flush()==[]
    r[(1,"candidate_band_gain",3)]={}
    for t in (.4,.5):
        assert d.step(t,r)==[]
    assert d.step(.6,{})==[]
    episode,=d.step(.7,{})
    assert episode["band_hz"]==[1000,1250] and episode["confirmed_s"]==.5
    assert episode["channels"]==[1,2] and episode["status"]=="exploratory"
