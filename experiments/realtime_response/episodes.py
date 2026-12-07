"""Causal activity labels from pulse clusters and exploratory spectral candidates."""
from collections import deque


class PulseActivity:
    def __init__(self, confirmation_span=1., min_clusters=3, release_gap=.8):
        self.span=confirmation_span
        self.minimum=min_clusters
        self.release_gap=release_gap
        self.pending=deque()
        self.on=False
        self.last=None

    def step(self,end,pulses):
        events=[]
        for t in pulses:
            if self.on and self.last is not None and t-self.last>=self.release_gap:
                events.append(self.close(end))
            while self.pending and self.pending[0]<t-self.span:
                self.pending.popleft()
            self.pending.append(t)
            self.last=t
            if not self.on and len(self.pending)>=self.minimum:
                self.on=True
                events.append(dict(kind="pulse_activity_start",start_s=self.pending[0],
                                   evidence_end_s=t,confirmed_s=end,cluster_count=len(self.pending)))
        if self.on and end-self.last>=self.release_gap:
            events.append(self.close(end))
        return events

    def close(self,end):
        self.on=False
        self.pending.clear()
        return dict(kind="pulse_activity_end",last_pulse_s=self.last,confirmed_s=end)


class SpectralEpisodes:
    """Compress candidate snapshots into array-band episodes, not alarms."""
    def __init__(self,band_width=250,scan_from=250,confirm=5,minimum_channels=2,release=3,window_s=.1):
        self.band_width=band_width
        self.scan_from=scan_from
        self.confirm=confirm
        self.minimum=minimum_channels
        self.release=release
        self.window_s=window_s
        self.streak={}
        self.open={}

    def step(self,end,active):
        grouped={}
        for channel,kind,band in active:
            if not kind.startswith("candidate_") or band<0:
                continue
            low=self.scan_from+band*self.band_width
            grouped.setdefault(low,{}).setdefault(kind,set()).add(channel+1)
        present={(kind,lo):chs for lo,item in grouped.items() for kind,chs in item.items()
                 if len(chs)>=self.minimum}
        previous=self.streak
        self.streak={}
        for key,chs in present.items():
            n,start=previous.get(key,(0,end-self.window_s))
            self.streak[key]=(n+1,start)
            if key in self.open:
                r=self.open[key]
                r["channels"].update(chs)
                r["last_s"]=end
                r["missing"]=0
            elif n+1>=self.confirm:
                self.open[key]=dict(start_s=start,confirmed_s=end,last_s=end,missing=0,channels=set(chs))
        done=[]
        for key,r in list(self.open.items()):
            if key not in present:
                r["missing"]+=1
                if r["missing"]>=self.release:
                    done.append(self.finish(key,end))
        return done

    def finish(self,key,end):
        kind,lo=key
        r=self.open.pop(key)
        return dict(kind="spectral_episode",direction="gain" if kind.endswith("gain") else "loss",
                    band_hz=[lo,lo+self.band_width],start_s=r["start_s"],confirmed_s=r["confirmed_s"],
                    last_s=r["last_s"],closed_s=end,channels=sorted(r["channels"]),
                    status="exploratory")

    def flush(self):
        return [self.finish(key,None) for key in list(self.open)]
