"use strict";
{
  const colors=["#087b6a","#b25326","#62538d","#2b709e","#a23865","#665830","#394b50"];
  const stateNames={idle:"待分析",loading:"扫描整文件",ready:"已就绪",stopped:"已停止",error:"分析失败"};
  let job={session:0,status:"idle"},data=null,start=0,end=0,channel=0,band=[4000,4250],pins=[],overview=null,
      zoom=null, generation=0,timer=null,statusTimer=null,drag=null,spectrumDrag=null;
  let cursor=.1,frame=null,frameSeq=0,frameBusy=false,framePending=false;
  const frameMode=()=>$("offlineSpectrumMode").value==="frame";
  const zoomDomain=()=>zoom||[0,200000];
  const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
  const keyString=key=>key.join(":");
  const ft=t=>n(t,1);
  const selectionKey=()=>[channel,...band];

  function showError(message){fail(message,"offlineError");}
  function setJob(next){
    const changed=next.session!==job.session, wasReady=job.status==="ready";
    job=next;
    if(changed){data=overview=frame=null;pins=[];zoom=null;channel=0;band=[4000,4250];cursor=.1;generation++;frameSeq++;}
    const busy=job.status==="loading";
    show("offlineStatus",busy&&job.record_s?`${stateNames[job.status]} · ${ft(job.processed_s)} / ${ft(job.record_s)} s`:
      job.status==="ready"?`${ft(job.duration_s)} s · ${job.channels.length} 路`:stateNames[job.status]||job.status);
    $("offlineStop").hidden=!busy;$("offlineProgress").hidden=!busy;
    $("offlineProgress").value=job.record_s?job.processed_s/job.record_s:0;
    $("offlineWorkspace").hidden=job.status!=="ready";
    if(job.error)showError(job.error);
    if(job.input&&(!$("offlinePath").value||changed))$("offlinePath").value=job.input;
    if(job.status==="ready"&&(changed||!wasReady)){
      $("offlineChannel").replaceChildren(...job.channels.map((_,i)=>new Option(chText(i),i)));
      [start,end]=[0,job.duration_s];
      updateBandFields();syncTime();syncSpectrum();request(0);requestFrame();
    }
    clearTimeout(statusTimer);
    if(busy)statusTimer=setTimeout(readStatus,500);
  }
  async function readStatus(){
    try{setJob(await api("/api/offline/state"));}catch(e){showError(e.message);}
  }
  $("offlineSetup").onsubmit=async e=>{
    e.preventDefault();showError(null);
    const input=$("offlinePath").value.trim();
    if(!input){showError("请选择已保存的 TDMS 文件");return;}
    try{setJob(await api("/api/offline/start",{input}));}catch(e){showError(e.message);}
  };
  $("offlineCurrent").onclick=()=>{
    const input=model.header?.input||$("input").value.trim();
    if(!input){showError("当前没有已选的回放文件");return;}
    $("offlinePath").value=input;$("offlineSetup").requestSubmit();
  };
  $("offlineStop").onclick=async()=>{
    try{await api("/api/offline/stop",{session:job.session});}catch(e){showError(e.message);}
  };

  function request(delay=85){
    clearTimeout(timer); const change=++generation;
    if(job.status!=="ready")return;
    timer=setTimeout(async()=>{
      const unique=new Map([selectionKey(),...pins.map(p=>p.key)].map(key=>[keyString(key),key]));
      const bands=[...unique.values()].map(([channel,low_hz,high_hz])=>({channel,low_hz,high_hz}));
      try{
        const next=await api("/api/offline/inspect",{session:job.session,start,end,channel,bands,overview:!overview});
        if(change!==generation)return;
        data=next;if(next.overview)overview=next.overview;
        drawOffline();renderLegend();
        if(next.bands?.some(b=>b.status==="loading"))request(500);
      }catch(e){if(change===generation)showError(e.message);}
    },delay);
  }

  function syncTime(){
    $("offlineFrom").value=ft(start);$("offlineTo").value=ft(end);
    const el=$("offlinePosition"),span=moveSpan(),max=Math.max(0,job.duration_s-span);
    el.max=max;el.value=start;el.disabled=max<.099;
    show("offlineWindowLabel",`移动 ${n(span,1)} s 窗`);
  }
  const moveSpan=()=>end-start<job.duration_s-.05?end-start:Math.min(20,job.duration_s);
  function setTime(lo,hi){
    const d=job.duration_s,min=Math.min(d,job.step_s);
    if(!Number.isFinite(lo)||!Number.isFinite(hi)||hi<=lo||!d)return syncTime();
    lo=Math.round(clamp(lo,0,d-min)*10)/10;
    hi=Math.round(clamp(hi,lo+min,d)*10)/10;
    [start,end]=[lo,hi];syncTime();drawOffline();request();
  }
  $("offlineFrom").onchange=()=>setTime($("offlineFrom").valueAsNumber,end);
  $("offlineTo").onchange=()=>setTime(start,$("offlineTo").valueAsNumber);
  $("offlinePosition").oninput=e=>{const a=e.target.valueAsNumber;setTime(a,a+moveSpan());};
  $("offlineShort").onclick=()=>{const span=Math.min(20,job.duration_s),a=Math.min(start,job.duration_s-span);setTime(a,a+span);};
  $("offlineAll").onclick=()=>setTime(0,job.duration_s);
  $("offlineChannel").onchange=e=>{channel=Number(e.target.value);overview=frame=null;updateBandFields();request(0);requestFrame();drawOffline();};

  function updateBandFields(){
    [$("offlineLow").value,$("offlineHigh").value]=band.map(v=>n(v/1000,2));
    $("offlinePin").disabled=pins.length>=6||pins.some(p=>keyString(p.key)===keyString(selectionKey()));
  }
  function setBand(lo,hi){
    if(!Number.isFinite(lo)||!Number.isFinite(hi)||lo<10||hi>200000||hi<=lo){showError("频带须在 0.01–200 kHz 内，且上限大于下限");return;}
    showError(null);band=[lo,hi];
    if(zoom&&(lo<zoom[0]||hi>zoom[1]))setZoom(localDomain());
    updateBandFields();drawOffline();request(0);
  }
  $("offlineBand").onsubmit=e=>{e.preventDefault();setBand(...["offlineLow","offlineHigh"].map(k=>Math.round($(k).valueAsNumber*100)*10));};
  $("offlinePin").onclick=()=>{
    const key=selectionKey();
    if(pins.length>=6||pins.some(p=>keyString(p.key)===keyString(key)))return;
    pins.push({key,start,end,color:colors.find(c=>c!==colors[0]&&!pins.some(p=>p.color===c))});
    updateBandFields();renderLegend();drawOffline();request(0);
  };
  function localDomain(){
    const margin=Math.max(750,(band[1]-band[0])*.4);
    return [Math.max(0,band[0]-margin),Math.min(200000,band[1]+margin)];
  }
  function syncSpectrum(){
    const [lo,hi]=zoomDomain();
    $("offlineZoomLow").value=n(lo/1000,2);$("offlineZoomHigh").value=n(hi/1000,2);
    for(const id of ["offlineCursor","offlineCursorTime"]){$(id).max=job.duration_s;$(id).value=ft(cursor);}
    $("offlineCursorTools").hidden=!frameMode();
  }
  function setZoom(domain){zoom=domain;frame=null;syncSpectrum();requestFrame();drawOffline();}
  $("offlineZoom").onclick=()=>setZoom(localDomain());
  $("offlineFullSpectrum").onclick=()=>setZoom(null);
  $("offlineZoomForm").onsubmit=e=>{
    e.preventDefault();
    const lo=Math.round($("offlineZoomLow").valueAsNumber*100)*10,hi=Math.round($("offlineZoomHigh").valueAsNumber*100)*10;
    if(!Number.isFinite(lo)||!Number.isFinite(hi)||lo<0||hi>200000||hi-lo<10){showError("频谱显示上限必须大于下限");return;}
    showError(null);setZoom([lo,hi]);
  };
  $("offlineSpectrumMode").onchange=()=>{syncSpectrum();requestFrame();drawOffline();};
  function moveCursor(t){
    if(Number.isFinite(t))cursor=Math.round(clamp(t,.1,job.duration_s)*10)/10;
    $("offlineCursor").value=$("offlineCursorTime").value=ft(cursor);requestFrame();drawOffline();
  }
  $("offlineCursor").oninput=e=>moveCursor(e.target.valueAsNumber);
  $("offlineCursorTime").onchange=e=>moveCursor(e.target.valueAsNumber);
  function requestFrame(){
    frameSeq++;
    if(job.status!=="ready"||!frameMode())return;
    framePending=true;
    if(!frameBusy)loadFrame();
  }
  async function loadFrame(){
    frameBusy=true;
    try{
      while(framePending&&frameMode()&&job.status==="ready"){
        framePending=false;
        const seq=frameSeq,fromSession=job.session,fromChannel=channel,[low_hz,high_hz]=zoomDomain();
        try{
          const next=await api("/api/offline/spectrum",{session:job.session,channel,time:cursor,low_hz,high_hz});
          const [lo,hi]=zoomDomain();
          if(frameMode()&&fromSession===job.session&&fromChannel===channel&&lo===low_hz&&hi===high_hz){
            frame=next;drawOffline();
          }
        }catch(e){if(seq===frameSeq)showError(e.message);}
      }
    }finally{frameBusy=false;}
  }
  const find=key=>data?.bands?.find(b=>keyString(b.key)===keyString(key));
  function series(){
    const all=pins.map(p=>({...p,item:find(p.key)})),key=selectionKey();
    if(!all.some(p=>keyString(p.key)===keyString(key)))all.unshift({key,color:colors[0],item:find(key)});
    return all;
  }
  function renderLegend(){
    const rows=series().map(s=>{
      const [ch,lo,hi]=s.key,row=el("div"),swatch=el("span",undefined,"offlineSwatch");swatch.style.background=s.color;
      const q=s.item?.q;
      row.append(swatch,el("strong",`${chText(ch)} · ${n(lo/1000,2)}–${n(hi/1000,2)} kHz`),
        el("small",q?(Number.isFinite(q[1])?`中位 ${n(q[1],2)} µV · P90−P10 ${n(q[2]-q[0],2)} µV`:"无有效窗"):
          s.item?.error?`补算失败：${s.item.error}`:s.item?.status==="loading"?"整段精算中…":"读取中"));
      if(s.start!==undefined){
        const go=el("button",`${ft(s.start)}–${ft(s.end)} s`),remove=el("button","移除");
        go.title="回到固定时的时间窗";go.onclick=()=>setTime(s.start,s.end);
        remove.onclick=()=>{pins=pins.filter(p=>keyString(p.key)!==keyString(s.key));updateBandFields();renderLegend();drawOffline();request(0);};
        row.append(go,remove);
      }
      return row;
    });
    $("offlineLegend").replaceChildren(...rows);
  }

  function axes(id,[a,b],ys,xLabel,yUnit){
    const c=surface(id);if(!c)return null;
    const {g,w,h}=c,left=58,right=w-12,top=10,bottom=h-23;
    let y0=Infinity,y1=-Infinity;
    for(const v of ys)if(Number.isFinite(v)){y0=Math.min(y0,v);y1=Math.max(y1,v);}
    if(!Number.isFinite(y0)){y0=0;y1=1;}
    const margin=Math.max(.0001,(y1-y0)*.09);y0-=margin;y1+=margin;
    if(yUnit==="µV")y0=Math.max(0,y0);
    const x=v=>left+(v-a)*(right-left)/(b-a),y=v=>bottom-(v-y0)*(bottom-top)/(y1-y0);
    g.font="10px Segoe UI, sans-serif";g.fillStyle="#526861";
    for(let i=0;i<=3;i++){
      const v=y0+(y1-y0)*i/3,yy=y(v);g.strokeStyle="#e1eae5";g.beginPath();g.moveTo(left,yy);g.lineTo(right,yy);g.stroke();
      g.textAlign="right";g.fillText(n(v,Math.abs(y1-y0)<10?2:0),left-5,yy+3);
    }
    const ticks=w<350?3:5;
    for(let i=0;i<=ticks;i++){
      const v=a+(b-a)*i/ticks,xx=x(v);g.beginPath();g.moveTo(xx,top);g.lineTo(xx,bottom);g.stroke();
      g.textAlign=i===ticks?"right":i===0?"left":"center";g.fillText(xLabel(v,i===ticks),xx,h-6);
    }
    g.textAlign="left";g.fillText(yUnit,4,h-6);
    return {g,left,right,top,bottom,x,y};
  }
  function clipped(a,fn){
    const {g,left,right,top,bottom}=a;g.save();g.beginPath();g.rect(left,top,right-left,bottom-top);g.clip();fn(g);g.restore();
  }
  function highlight(a,lo,hi,brush){
    const {g,x,top,bottom}=a;
    g.fillStyle="#19867529";g.fillRect(x(lo),top,x(hi)-x(lo),bottom-top);
    g.fillStyle="#087b6a";
    const edge=brush?3:1;g.fillRect(x(lo),top,edge,bottom-top);g.fillRect(x(hi)-edge,top,edge,bottom-top);
  }
  const timeLabel=(t,last)=>ft(t)+(last?" s":"");
  function drawOffline(){
    if(job.status!=="ready")return;
    const step=job.step_s, duration=job.duration_s;
    const o=axes("offlineOverview",[0,duration],(overview||[]).map(p=>p[1]),timeLabel,"µV");
    if(o)clipped(o,g=>{
      highlight(o,start,end,true);trace(g,overview||[],o.x,o.y,Math.max(step*1.6,duration/450),"#087b6a",1.05);
      if(frameMode()){g.fillStyle="#b25326";g.fillRect(o.x(cursor)-1,o.top,2,o.bottom-o.top);}
    });
    const domain=zoomDomain(),spec=frameMode()?(frame?.points||[]):
      (data?.psd||[]).map((v,i)=>[(i+.5)*job.grid_hz,v]).filter(([f])=>f>=domain[0]&&f<=domain[1]);
    show("offlineSpectrumInfo",frameMode()?(frame?.interval?
      `${ft(frame.interval[0])}–${ft(frame.interval[1])} s · 10 Hz FFT${frame.step_hz>10?" · 全频保峰":""}`:"读取频谱…"):"250 Hz 分带");
    const p=axes("offlineSpectrum",domain,spec.map(d=>d[1]),(v,last)=>n(v/1000,domain[1]-domain[0]<7000?2:0)+(last?" kHz":""),"dB(V²/Hz)");
    if(p)clipped(p,g=>{const choice=spectrumDrag?[Math.min(spectrumDrag.anchor,spectrumDrag.at),Math.max(spectrumDrag.anchor,spectrumDrag.at)]:band;
      highlight(p,...choice,false);trace(g,spec,p.x,p.y,frameMode()?(frame?.step_hz||10)*2:job.grid_hz*1.2,"#2b709e",1.2);});
    const s=series(),values=s.flatMap(o=>(o.item?.points||[]).filter(([t])=>t>=start&&t<=end).map(r=>r[1]));
    const a=axes("offlineRms",[start,end],values,timeLabel,"µV");
    if(a)clipped(a,g=>{for(const s of series())trace(g,s.item?.points||[],a.x,a.y,Math.max(step*1.6,(end-start)/1600),s.color,1.25);});
    const actual=data?.interval;
    const interval=step>.10001&&actual?` · 计算覆盖 ${ft(actual[0])}–${ft(actual[1])} s`:"";
    show("offlineBin",`每点 ${n(step,1)} s · 同一 µV 纵轴${interval}`);
  }

  function coord(e,element,lo,hi){
    const box=element.getBoundingClientRect();return lo+(hi-lo)*clamp((e.clientX-box.left-58)/(box.width-70),0,1);
  }
  const nav=$("offlineOverview"), psd=$("offlineSpectrum");
  nav.onpointerdown=e=>{
    if(job.status!=="ready"||e.button!==0)return;
    const t=coord(e,nav,0,job.duration_s), snap=job.duration_s*9/(nav.getBoundingClientRect().width-70);
    const edge=Math.abs(start-t)<=snap?"left":Math.abs(end-t)<=snap?"right":t>start&&t<end?"move":"new";
    drag={id:e.pointerId,edge,t,start,end};nav.setPointerCapture(e.pointerId);
  };
  nav.onpointermove=e=>{
    if(!drag||drag.id!==e.pointerId)return;
    const t=coord(e,nav,0,job.duration_s), span=drag.end-drag.start, min=Math.min(job.step_s,job.duration_s);
    if(drag.edge==="left")setTime(Math.min(t,drag.end-min),drag.end);
    else if(drag.edge==="right")setTime(drag.start,Math.max(t,drag.start+min));
    else if(drag.edge==="move"){const a=clamp(drag.start+t-drag.t,0,job.duration_s-span);setTime(a,a+span);}
    else setTime(Math.min(t,drag.t),Math.max(t,drag.t));
  };
  nav.onpointerup=e=>{
    if(drag?.id===e.pointerId&&frameMode()){
      const t=coord(e,nav,0,job.duration_s);
      if(Math.abs(t-drag.t)<job.duration_s*4/nav.clientWidth)moveCursor(t);
    }
    drag=null;
  };
  nav.onpointercancel=()=>{drag=null;};
  psd.onpointerdown=e=>{
    if(job.status!=="ready"||e.button!==0)return;
    const f=coord(e,psd,...zoomDomain());spectrumDrag={id:e.pointerId,anchor:f,at:f};psd.setPointerCapture(e.pointerId);
  };
  psd.onpointermove=e=>{if(spectrumDrag?.id===e.pointerId){spectrumDrag.at=coord(e,psd,...zoomDomain());drawOffline();}};
  psd.onpointerup=e=>{
    if(spectrumDrag?.id!==e.pointerId)return;
    const a=spectrumDrag.anchor,b=coord(e,psd,...zoomDomain()), grid=frameMode()?(frame?.step_hz||10):job.grid_hz;
    spectrumDrag=null;const lo=Math.floor(Math.min(a,b)/grid)*grid;
    setBand(Math.max(10,lo),Math.min(200000,Math.max(lo+grid,Math.ceil(Math.max(a,b)/grid)*grid)));
  };
  psd.onpointercancel=()=>{spectrumDrag=null;drawOffline();};
  new ResizeObserver(drawOffline).observe(nav);
  readStatus();
}
