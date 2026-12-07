"""Local TDMS response monitor, backed by the same frame engine as the CLI."""
import argparse
from collections import deque
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
from threading import Condition, Thread
from time import monotonic, sleep
from urllib.parse import parse_qs, urlsplit
import webbrowser

from .band_view import BandView, HISTORY_WINDOWS, MAX_PANES, selection
from .band_backfill import backfill
from .offline_analysis import OfflineJob
from .replay import replay_frames

ROOT=Path(__file__).resolve().parents[2]
WEB=Path(__file__).with_name("dashboard_web")
PUMP=ROOT/"analysis/realtime_response_v02/pump_tc2_20261111.json"
LIVE_DIR=Path("D:/data")
RATES=(.5,1.,2.,4.,8.,16.)
TIME_MODES={"fast","levels","ewma"}


def tdms_path(value):
    p=Path(str(value or "").strip().strip('"'))
    if not p.is_absolute() or str(p).startswith("\\\\") or p.suffix.lower()!=".tdms" or not p.is_file():
        raise ValueError("请选择本机存在的 TDMS 文件")
    return p


def number(data,key,lo,hi):
    value=float(data[key])
    if not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError(f"{key}: {lo}–{hi} s")
    return value


def options(data, live_dir=LIVE_DIR):
    config=dict(ch6_profile=bool(data.get("ch6")),follow=bool(data.get("follow")))
    if config["follow"] and not str(data.get("input") or "").strip():
        if not live_dir.is_dir():
            raise ValueError(f"找不到实时采集目录：{live_dir}。也可以手动输入采集文件路径。")
        path=None
    else:
        path=tdms_path(data.get("input"))
    mode=data.get("mode","none")
    if mode=="file":
        full=data.get("referenceFull",False)
        if not isinstance(full,bool):
            raise ValueError("背景读取模式无效")
        config.update(background=tdms_path(data.get("background")),
                      reference_limit=None if full else number(data,"referenceSeconds",1.5,60))
        if path is not None and config["background"].resolve()==path.resolve():
            raise ValueError("独立背景不能与输入是同一个文件")
    elif mode=="prefix":
        config["background_prefix"]=number(data,"prefix",1.5,60)
    elif mode!="none":
        raise ValueError("Unknown reference mode")
    if data.get("pump"):
        if not PUMP.is_file():
            raise ValueError("缺少 TC2 泵模型")
        config.update(pump_model=PUMP,pump_stop_prefix=number(data,"stopSeconds",10,60))
        if config["pump_stop_prefix"]%5:
            raise ValueError("通电停机标定秒数须为 5 的倍数")
    speed=float(data.get("speed",1))
    if speed not in RATES:
        raise ValueError("Unsupported replay rate")
    return path,config,speed


def discover_record(folder, *, cancelled, status, exclude=None, interval=.35):
    """Select one file only after two consecutive observations of size growth."""
    previous={}
    candidate=None
    while not cancelled():
        snapshot={}
        with os.scandir(folder) as entries:
            for entry in entries:
                if not entry.name.lower().endswith(".tdms"):
                    continue
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    # Windows directory entries can cache size while the writer stays open.
                    info=os.stat(entry.path,follow_symlinks=False)
                except FileNotFoundError:
                    continue
                path=Path(entry.path)
                if path!=exclude:
                    snapshot[path]=(info.st_dev,info.st_ino,info.st_size)
        growing=[p for p,stamp in snapshot.items() if p in previous and
                 stamp[:2]==previous[p][:2] and stamp[2]>previous[p][2]]
        if len(growing)==1 and growing[0]==candidate:
            return candidate
        candidate=growing[0] if len(growing)==1 else None
        status("multiple_recordings" if len(growing)>1 else "waiting_for_recording")
        previous=snapshot
        sleep(interval)
    raise InterruptedError("Live monitor stopped")


class ReplayJob:
    def __init__(self, path, cfg, speed, live_dir=LIVE_DIR, restart_at=0.):
        self.path,self.cfg,self.speed=path,cfg,speed
        self.auto_folder=live_dir if path is None else None
        self.restart_at,self.rebuilt_s=restart_at,0.
        self.cv=Condition()
        self.status="searching" if self.auto_folder is not None else "loading"
        self.paused=self.stopped=False
        self.step_budget=0
        self.frames=deque(maxlen=HISTORY_WINDOWS)
        self.time_rows=deque(maxlen=HISTORY_WINDOWS)
        self.events=deque(maxlen=3000)
        self.header=self.reference=self.summary=None
        self.calibration=None
        self.error=None
        self.serial=0
        self.event_serial=0
        self.rate=None
        self.maw_state=None
        self.source_state=None
        self.last_arrival=None
        self.band_view=BandView()
        self.pending_bands=None
        self.history_revision=0
        self.history_request=None
        self.history_thread=None
        self.history_status={}
        self.worker=Thread(target=self.run,daemon=True)

    def act(self,data):
        op=data.get("op")
        with self.cv:
            if self.cfg.get("follow") and op!="stop":
                raise ValueError("实时跟随只能停止，避免暂停造成处理积压")
            if op=="stop":
                self.history_revision+=1
                self.history_request=None
                self.history_status.clear()
            if op=="speed":
                speed=float(data["speed"])
                if speed not in RATES:
                    raise ValueError("Unsupported replay rate")
                self.speed=speed
            elif op in ("stop","pause","resume","step"):
                if self.status not in ("done","error","stopped","stopping"):
                    if op=="stop":
                        self.stopped=True
                        self.status="stopping"
                    elif op=="resume":
                        self.paused=False
                        self.step_budget=0
                    else:
                        self.paused=True
                        self.step_budget=int(op=="step")
            else:
                raise ValueError("Unknown control")
            self.cv.notify_all()

    def state(self,cursor=0,event_cursor=0,include_bands=False,band_mode="legacy",band_after=0,time_request=None):
        with self.cv:
            frames=[f for f in self.frames if f["seq"]>cursor][:240]
            if cursor==0:
                frames=list(self.frames)
            return dict(status="paused" if self.paused and self.status=="running" else self.status,
                        error=self.error,header=self.header,reference=self.reference,summary=self.summary,
                        calibration=self.calibration,
                        speed=self.speed,frames=frames,events=[e for e in self.events if e["seq"]>event_cursor],
                        latest_seq=self.serial,latest_event_seq=self.event_serial,compute_ratio=self.rate,
                        source=self.source_state, follow=bool(self.cfg.get("follow")),
                        input_path=str(self.path) if self.path is not None else None,
                        auto_folder=str(self.auto_folder) if self.auto_folder is not None else None,
                        restart_at=self.restart_at,rebuilt_s=self.rebuilt_s,
                        band_view=self.band_snapshot(band_mode,band_after) if include_bands else None,
                        time_view=self.time_snapshot(*time_request) if time_request else None,
                        since_arrival_s=monotonic()-self.last_arrival if self.last_arrival is not None else None)

    def time_snapshot(self,mode,channels,after):
        series=[[] for _ in channels]
        for seq,end,trends in self.time_rows:
            if seq<=after or (data:=trends[mode]) is None:
                continue
            for ch,rows in zip(channels,series):
                if ch<len(data):
                    rows.append([end,data[ch]])
        return dict(mode=mode,channels=channels,seq=self.serial,series=series)

    def configure_bands(self,data):
        with self.cv:
            keys=selection(data)
            changed=set(keys)!=set(self.band_view.requested)
            self.band_view.configure(keys,snapshot=False)
            if changed and self.frames and not self.cfg.get("follow"):
                self.queue_history(keys)
            after=number(data,"after",0,1e8) if "after" in data else 0
            return self.band_snapshot(data.get("mode","legacy"),after)

    def band_snapshot(self,mode,after):
        result=self.band_view.snapshot(mode,after)
        result["history"]=[self.history_status.get(k) for k in result["keys"]]
        return result

    def queue_history(self,keys):
        first,last=(round(self.frames[i]["end_s"]*10) for i in (0,-1))
        names=tuple(self.header["channels"])
        needed=[]
        for key in keys:
            rows=self.band_view.voltage[key].rows
            if key[0]<len(names) and (not rows or round(rows[0][0]*10)>first):
                needed.append(key)
        self.history_revision+=1
        self.history_status={key:{"state":"loading"} for key in needed}
        self.history_request=(self.history_revision,needed,first,last,names) if needed else None
        if needed and self.history_thread is None:
            self.history_thread=Thread(target=self.build_history,daemon=True)
            self.history_thread.start()

    def build_history(self):
        while True:
            with self.cv:
                request=self.history_request
                self.history_request=None
                if request is None:
                    self.history_thread=None
                    return
            rev,keys,first,last,names=request
            def superseded():
                return self.history_revision!=rev
            try:
                result=backfill(self.path,keys,first,last,names,HISTORY_WINDOWS,superseded)
            except Exception as exc:
                with self.cv:
                    if not superseded():
                        self.history_status={key:{"state":"error","message":str(exc)} for key in keys}
                continue
            with self.cv:
                if superseded():
                    continue
                for key,(env,voltage) in result.items():
                    current=self.band_view.envelope[key]
                    volts=self.band_view.voltage[key]
                    # If replay advanced, keep its filter state and later windows.
                    if volts.rows and volts.rows[-1][0]>last/10+.001:
                        for old,new in ((current.fast,env.fast),(current.slow,env.slow),(volts.rows,voltage.rows)):
                            later=[row for row in old if row[0]>last/10+.001]
                            old.clear()
                            old.extend(new)
                            old.extend(later)
                        for t,_,fixed,_,_,power in current.track.rows:
                            if t>last/10+.001:
                                env.track.add_local(t,power,fixed)
                        current.track=env.track
                    else:
                        self.band_view.envelope[key]=env
                        self.band_view.voltage[key]=voltage
                    self.history_status[key]={"state":"ready"}

    def update_bands(self,*args):
        self.pending_bands=args

    def update_reference(self,seconds,total):
        with self.cv:
            self.calibration=dict(seconds=seconds,total=total)

    def voltage_detail(self,key,end):
        with self.cv:
            trace=self.band_view.voltage.get(key)
            return trace.detail(end) if trace else None

    def discovery_status(self,reason):
        with self.cv:
            self.source_state=dict(state="searching",reason=reason)

    def update_source(self,state,reason,seconds,utc):
        with self.cv:
            self.source_state=dict(state=state,reason=reason,source_s=seconds,start_utc=utc)
            if state=="receiving":
                self.last_arrival=monotonic()

    def run(self):
        try:
            if self.auto_folder is not None:
                exclude=self.cfg.get("background")
                path=discover_record(self.auto_folder,cancelled=lambda:self.stopped,status=self.discovery_status,
                                     exclude=exclude.resolve() if exclude else None)
                with self.cv:
                    if self.stopped:
                        raise InterruptedError("Live monitor stopped")
                    self.path=path
                    self.status="loading"
                    self.source_state=None
            last=monotonic()
            target=replay_frames(self.path,**self.cfg,cancelled=lambda:self.stopped,source_status=self.update_source,
                                 spectrum_sink=self.update_bands,time_trends=True,reference_progress=self.update_reference)
            with closing(target):
                for row in target:
                    now=monotonic()
                    with self.cv:
                        if self.stopped:
                            break
                        rec=row["record"]
                        if rec=="header":
                            self.header=row
                            self.status="calibrating" if row["background"] or row["background_prefix"] else "running"
                        elif rec=="reference":
                            self.reference=row
                            self.calibration=None
                            self.status="warming" if self.restart_at else "running"
                        elif rec=="window":
                            compute=max(now-last,1e-5)
                            while self.paused and not self.step_budget and not self.stopped:
                                self.cv.wait()
                            if self.stopped:
                                break
                            if self.step_budget:
                                self.step_budget-=1
                            if self.pending_bands is not None:
                                compute_start=monotonic()
                                self.band_view.append(*self.pending_bands)
                                self.pending_bands=None
                                compute+=monotonic()-compute_start
                            if row["end_s"]<self.restart_at-1e-9:
                                self.rebuilt_s=row["end_s"]
                                last=monotonic()
                                continue
                            if self.status=="warming":
                                self.rebuilt_s=row["end_s"]
                                self.status="running"
                            speed=.1/compute
                            self.rate=speed if self.rate is None else self.rate*.9+speed*.1
                            self.serial+=1
                            row["seq"]=self.serial
                            self.time_rows.append((self.serial,row["end_s"],row.pop("time_trends")))
                            # The live view keeps confirmed rules and merged array episodes.
                            detections=[e for e in row.pop("events") if e["status"]!="exploratory"]
                            result=row["maw"]
                            if result and (result["state"],tuple(result["flagged"]))!=self.maw_state:
                                old=self.maw_state
                                self.maw_state=result["state"],tuple(result["flagged"])
                                if result["flagged"] or (old and old[1]):
                                    detections.append(dict(status="qc",kind="maw_"+result["state"],
                                                           confirmed_s=row["end_s"],channels=result["flagged"]))
                            episodes=[e for e in row.pop("episodes") if e["confirmed_s"]>=self.restart_at-1e-9]
                            self.push_events(detections,episodes)
                            self.frames.append(row)
                            if not self.paused and not self.cfg.get("follow"):
                                self.cv.wait(timeout=max(0,.1/self.speed-compute))
                        elif rec=="summary":
                            self.push_events([], [e for e in row.pop("episodes") if e["confirmed_s"]>=self.restart_at-1e-9])
                            self.summary=row
                        last=monotonic()
            with self.cv:
                self.status="stopped" if self.stopped else "done"
        except InterruptedError:
            with self.cv:
                self.status="stopped"
        except Exception as exc:
            with self.cv:
                self.status="error"
                self.error=str(exc) or type(exc).__name__

    def push_events(self,events,episodes):
        for event in events+episodes:
            self.event_serial+=1
            self.events.append(dict(**event,seq=self.event_serial))


def demos():
    items=[]
    def existing(root,name):
        return next(root.rglob(name),None) if root.is_dir() else None
    base=Path("D:/Lab/raw")
    src=existing(base,"20261130170252.118115-1.tdms")
    bg=existing(base,"20261130170542.413774-1.tdms")
    if src and bg:
        items.append(dict(label="海试样件 · 3 m",input=str(src),background=str(bg),mode="file",referenceSeconds=10))
    src=existing(Path("E:/Lab/raw/11.12"),"20261112221636.655241-1.tdms")
    if src and PUMP.is_file():
        items.append(dict(label="水泵 · TC2 / 4 m",input=str(src),mode="prefix",prefix=10,pump=True,stopSeconds=10))
    return items


class MonitorServer(ThreadingHTTPServer):
    daemon_threads=True

    def __init__(self,address,live_dir=LIVE_DIR):
        super().__init__(address,Handler)
        self.live_dir=live_dir.resolve()
        self.lock=Condition()
        self.job=None
        self.session=0
        self.offline=None
        self.offline_session=0
        self.samples=demos()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def send(self,data,code=200,content="application/json; charset=utf-8"):
        raw=data if isinstance(data,bytes) else json.dumps(data,ensure_ascii=False,allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type",content)
        self.send_header("Content-Length",str(len(raw)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Content-Security-Policy","default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(raw)

    def local(self):
        port=self.server.server_port
        allowed={f"127.0.0.1:{port}",f"localhost:{port}"}
        host=self.headers.get("Host")
        origin=self.headers.get("Origin")
        return host in allowed and (origin is None or origin in {"http://"+a for a in allowed})

    def do_GET(self):
        if not self.local():
            return self.send({"error":"Loopback only"},403)
        url=urlsplit(self.path)
        query=parse_qs(url.query)
        if url.path in ("/","/app.js","/offline.js","/style.css"):
            name,ctype={"/":("index.html","text/html"),"/app.js":("app.js","text/javascript"),
                        "/offline.js":("offline.js","text/javascript"),
                        "/style.css":("style.css","text/css")}[url.path]
            return self.send((WEB/name).read_bytes(),content=ctype+"; charset=utf-8")
        if url.path=="/api/demos":
            return self.send(self.server.samples)
        if url.path=="/api/offline/state":
            with self.server.lock:
                offline=self.server.offline
            return self.send(offline.state() if offline else {"session":0,"status":"idle"})
        if url.path=="/api/state":
            with self.server.lock:
                job=self.server.job
                session=self.server.session
            try:
                cursors=[max(0,int(query.get(key,["0"])[0])) for key in ("cursor","events","session")]
                band_mode=query.get("band_mode",["legacy"])[0]
                band_after=number({"after":query.get("band_after",["0"])[0]},"after",0,1e8)
                time_mode=query.get("time_mode",[""])[0]
                time_request=None
                if time_mode:
                    channels=tuple(int(ch) for ch in query.get("time_channels",[""])[0].split(","))
                    if time_mode not in TIME_MODES or not 1<=len(channels)<=MAX_PANES or not all(0<=ch<256 for ch in channels):
                        raise ValueError("Invalid time trend selection")
                    channels=tuple(dict.fromkeys(channels))
                    after=max(0,int(query.get("time_after",["0"])[0])) if cursors[2]==session else 0
                    time_request=(time_mode,channels,after)
            except ValueError:
                return self.send({"error":"Invalid cursor"},400)
            if cursors[2]!=session:
                cursors[:2]=[0,0]
            return self.send(dict(session=session,**(job.state(*cursors[:2], include_bands=query.get("bands")==["1"],
                                                               band_mode=band_mode,band_after=band_after,time_request=time_request)
                                                     if job else {"status":"idle"})))
        if url.path=="/api/band_detail":
            try:
                with self.server.lock:
                    job=self.server.job
                    if job is None or int(query["session"][0])!=self.server.session:
                        raise ValueError("当前记录已切换")
                values={name:int(query[name][0]) for name in ("channel","low_hz","high_hz")}
                key,=selection({"bands":[values]})
                end=number({"end":query["end"][0]},"end",0,1e8)
                return self.send({"detail":job.voltage_detail(key,end)})
            except (KeyError,ValueError) as exc:
                return self.send({"error":str(exc)},400)
        if url.path=="/api/files":
            try:
                raw=query.get("folder",[""])[0]
                roots=[str(p) for p in [self.server.live_dir,Path("D:/Lab/raw"),Path("E:/Lab/raw"),ROOT] if p.is_dir()]
                if not raw:
                    return self.send(dict(folder="",parent="",entries=[dict(name=x,path=x,dir=True) for x in roots]))
                folder=Path(raw)
                if not folder.is_absolute() or not folder.is_dir() or str(folder).startswith("\\\\"):
                    raise ValueError("请选择本机目录")
                entries=[]
                for p in folder.iterdir():
                    if p.is_dir() or (p.is_file() and p.suffix.lower()==".tdms"):
                        entries.append(dict(name=p.name,path=str(p),dir=p.is_dir()))
                return self.send(dict(folder=str(folder),parent=str(folder.parent),entries=sorted(entries,key=lambda e:(not e["dir"],e["name"].lower()))[:1500]))
            except (ValueError,OSError) as exc:
                return self.send({"error":str(exc)},400)
        return self.send({"error":"Not found"},404)

    def do_POST(self):
        if not self.local():
            return self.send({"error":"Loopback only"},403)
        try:
            n=int(self.headers.get("Content-Length","0"))
            if not 0<n<=12000 or self.headers.get_content_type()!="application/json":
                raise ValueError("Invalid request")
            data=json.loads(self.rfile.read(n))
            if not isinstance(data,dict):
                raise ValueError("Invalid request")
            if self.path in ("/api/offline/inspect","/api/offline/spectrum"):
                with self.server.lock:
                    offline=self.server.offline
                if offline is None or data.get("session")!=offline.session:
                    raise ValueError("离线记录已切换")
                return self.send(offline.spectrum(data) if self.path.endswith("/spectrum") else offline.inspect(data))
            with self.server.lock:
                if self.path=="/api/offline/start":
                    path=tdms_path(data.get("input"))
                    active=self.server.job
                    if active and active.cfg.get("follow") and active.path and active.path.resolve()==path.resolve() and active.status not in ("stopped","done","error"):
                        raise ValueError("请选已写完的 TDMS，或先结束当前实时记录")
                    if self.server.offline:
                        self.server.offline.stop.set()
                    self.server.offline_session+=1
                    offline=self.server.offline=OfflineJob(path,self.server.offline_session)
                    offline.worker.start()
                    return self.send(offline.state())
                elif self.path=="/api/offline/stop":
                    if self.server.offline and data.get("session")==self.server.offline.session:
                        self.server.offline.stop.set()
                    return self.send({"ok":True})
                elif self.path=="/api/start":
                    path,cfg,speed=options(data,self.server.live_dir)
                    selected=selection(data)
                    before=self.server.job
                    if before:
                        before.act({"op":"stop"})
                    self.server.session+=1
                    self.server.job=ReplayJob(path,cfg,speed,live_dir=self.server.live_dir)
                    self.server.job.band_view.configure(selected)
                    self.server.job.worker.start()
                elif self.path=="/api/restart_at" and self.server.job:
                    before=self.server.job
                    if data.get("session")!=self.server.session:
                        raise ValueError("记录已经切换")
                    with before.cv:
                        if before.cfg.get("follow") or not before.frames:
                            raise ValueError("只有已保存的回放记录可以从查看位置重播")
                        at=round(number(data,"at",0,before.frames[-1]["end_s"])*10)/10
                        selected=selection(data) if "bands" in data else list(before.band_view.requested)
                        job=ReplayJob(before.path,before.cfg.copy(),before.speed,live_dir=self.server.live_dir,restart_at=at)
                    before.act({"op":"stop"})
                    self.server.session+=1
                    self.server.job=job
                    job.band_view.configure(selected)
                    job.worker.start()
                elif self.path=="/api/control" and self.server.job:
                    self.server.job.act(data)
                elif self.path=="/api/bands" and self.server.job:
                    if data.get("session")!=self.server.session:
                        raise ValueError("记录已经切换，请重选频带")
                    return self.send(self.server.job.configure_bands(data))
                else:
                    return self.send({"error":"No active job"},404)
            return self.send({"ok":True,"session":self.server.session})
        except (TypeError,KeyError,ValueError,OSError) as exc:
            return self.send({"error":str(exc)},400)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=8765)
    p.add_argument("--no-open",action="store_true")
    p.add_argument("--live-dir",type=Path,default=LIVE_DIR,help="Directory to watch when the live capture field is blank")
    args=p.parse_args()
    with MonitorServer(("127.0.0.1",args.port),live_dir=args.live_dir) as server:
        url=f"http://127.0.0.1:{server.server_port}"
        print(url,flush=True)
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__=="__main__":
    main()
