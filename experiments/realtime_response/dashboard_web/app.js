"use strict";
const $=s=>document.getElementById(s);
// Lucide icon geometry, ISC license (lucide.dev).
const paths={folder:["M20 11V8a2 2 0 0 0-2-2h-5.7a2 2 0 0 1-1.4-.6L9.6 4.1A2 2 0 0 0 8.2 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2h14.6a2 2 0 0 0 1.9-1.4l1.4-5a2 2 0 0 0-2-2.6H8a2 2 0 0 0-1.9 1.4L4 20"],
file:["M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8Z","M14 2v6h6","M8 13h8","M8 17h8"],
play:["M6 4.75a.75.75 0 0 1 1.14-.64l12 7.25a.75.75 0 0 1 0 1.28l-12 7.25A.75.75 0 0 1 6 19.25Z"],
pause:["M8 5v14","M16 5v14"],stop:["M7 7h10v10H7z"],step:["M6 4l10 8-10 8z","M19 5v14"],
close:["M18 6 6 18","m6 6 12 12"],up:["m6 11 6-6 6 6","M12 5v14"],download:["M12 3v12","m7 10 5 5 5-5","M5 17v4h14v-4"]};
Object.assign(paths,{
  maximize:["M8 3H5a2 2 0 0 0-2 2v3M16 3h3a2 2 0 0 1 2 2v3M21 16v3a2 2 0 0 1-2 2h-3M3 16v3a2 2 0 0 0 2 2h3"],
  minimize:["M8 3v3a2 2 0 0 1-2 2H3M16 3v3a2 2 0 0 0 2 2h3M21 16h-3a2 2 0 0 0-2 2v3M3 16h3a2 2 0 0 1 2 2v3"],
  layers:["M12 2 2 7l10 5 10-5-10-5ZM2 12l10 5 10-5M2 17l10 5 10-5"]
});
function icon(el,kind=el.dataset.icon){
  const make=t=>document.createElementNS("http://www.w3.org/2000/svg",t);
  const svg=make("svg"); svg.setAttribute("viewBox","0 0 24 24"); svg.setAttribute("aria-hidden","true");
  for(const d of paths[kind]||[]){const p=make("path");p.setAttribute("d",d);svg.append(p);}
  el.replaceChildren(svg);
}
document.querySelectorAll("[data-icon]").forEach(x=>icon(x));
const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x;};
const show=(name,text)=>{$(name).textContent=text;};
const n=(a,k=2)=>Number.isFinite(a)?a.toFixed(k):"—";
const chText=(i)=>"CH"+String(i+1).padStart(2,"0");
const label={
  idle:"待载入",searching:"等待开始采集",loading:"读取文件",calibrating:"标定中",warming:"从文件头重算",running:"回放中",paused:"已暂停",stopping:"正在停止",stopped:"已停止",done:"回放完成",error:"读取失败",
  uncalibrated:"未标定",insufficient:"有效参考不足",compatible:"与背景相容",check_channel:"通道偏离",deviation:"多通道偏离",
  isolated_band_gain:"窄带增强",line_and_neighbors_gain:"谱线及邻带增强",line_gain_with_neighbor_loss:"谱线增强／邻带下降",
  band_loss:"窄带减弱",local_broadband_gain:"邻域宽带增强",peak_drift:"峰位漂移",peak_drift_with_energy_change:"峰漂移伴能量变化",
  profile_ch6_42k:"CH6 42 kHz 专项",candidate_band_gain:"频带上升候选",candidate_band_loss:"频带下降候选",spectral_episode:"多道频带候选",
  synchronous_transient:"同步瞬态",synchronous_train:"同步脉冲串",pulse_activity_start:"脉冲活动进入",pulse_activity_end:"脉冲活动退出",
  repeated_voltage_dips:"反复下冲",unknown_deviation:"未知电平／RMS 偏离",pump_running_candidate:"水泵运行候选",
  maw_compatible:"M/A/W 恢复相容",maw_check_channel:"M/A/W 单通道偏离",maw_deviation:"M/A/W 多通道偏离",maw_insufficient:"M/A/W 参考不足",
  rule_match:"规则触发",release:"解除",exploratory:"探索候选",qc:"质检提醒",
  not_assessed:"未评估",run:"运行候选",stop:"停机候选",uncalibrated_stop:"无停机参考",insufficient_channels:"有效通道不足",incomplete_window:"未收齐窗口",
  nonfinite:"非有限值",flat:"恒值窗",near_rail:"接近 ±10 V"
};
let session=0, cursor=0, eventCursor=0, frames=[], events=[], model={status:"idle"}, metric="A_v", pickTarget="input", channelCount=0;
let epoch=0, starting=false;
let bandRate="slow";
let timeCache=null;
const timeModes=new Set(["fast","levels","ewma"]);
const usesBands=()=>metric==="band"||metric==="track";
const bandMode=()=>metric==="track"?"track":bandRate;
const timeKey=()=>`${session}/${metric}/${viewChannels().join(",")}`;
const historyWindows=2400;
let viewEnd=null, voltageDetail=null, detailEpoch=0;
const maxPanes=12, suffixes=Array.from({length:maxPanes},(_,i)=>i?String(i+1):"");
let paneCount=4, activeSlot=0;
const slots=suffixes.map((_,i)=>i), slotBands=[],bandTools=[],panes=[];
const referenceBand=[42200,42260];
const visibleSlots=()=>slots.slice(0,paneCount);
const viewChannels=()=>[...new Set(visibleSlots())].sort((a,b)=>a-b);
const narrowKinds=new Set(["isolated_band_gain","line_and_neighbors_gain","line_gain_with_neighbor_loss","band_loss","profile_ch6_42k"]);
let bandRequests=Promise.resolve();
const last=()=>frames.at(-1);
const dot=(id,kind)=>{$(id).className="dot "+kind;};
const pathName=p=>p.split(/[/\\]/).at(-1);
const statusLabel=s=>label[s]||s||"未评估";
async function api(url,body){
  const r=await fetch(url,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:undefined);
  const d=await r.json();
  if(!r.ok)throw Error(d.error||r.statusText);
  return d;
}
function fail(msg,id="error"){ $(id).hidden=!msg; show(id,msg||""); }
function clearSession(value){session=value;cursor=eventCursor=0;frames=[];events=[];timeCache=null;viewEnd=null;closeDetail();}
async function poll(){
  const snapshot=epoch;
  try{
    const after=Math.max(0,viewport().start-.15);
    const key=timeKey(), time=timeModes.has(metric)&&session?
      `&time_mode=${metric}&time_channels=${viewChannels().join(",")}&time_after=${timeCache?.key===key?timeCache.seq:0}`:"";
    const d=await api(`/api/state?cursor=${cursor}&events=${eventCursor}&session=${session}&bands=${Number(usesBands()||session===0)}&band_mode=${bandMode()}&band_after=${after}${time}`);
    if(starting||snapshot!==epoch)return;
    if(d.session!==session){
      const attached=session===0&&d.band_view?.keys?.length;
      clearSession(d.session);
      if(attached){
        d.band_view.keys.forEach(([ch,lo,hi],i)=>{slots[i]=ch;slotBands[i]=[lo,hi];});
        setPaneCount(Math.max(paneCount,d.band_view.keys.length));
        channelCount=0;
      }
    }
    frames=frames.concat(d.frames||[]).slice(-historyWindows);
    if(d.time_view&&timeKey()===key){
      const {seq,channels,series}=d.time_view, previous=timeCache?.key===key?timeCache.series:[];
      timeCache={seq,channels,key,series:series.map((rows,i)=>rows.length?
        (previous[i]||[]).concat(rows).slice(-historyWindows):previous[i]||[])};
    }
    events=events.concat(d.events||[]).slice(-3000);
    cursor=frames.at(-1)?.seq||0;
    eventCursor=events.at(-1)?.seq||0;
    model=d;
    if(d.error)fail(d.error);
    render();
  }catch(e){if(!starting&&snapshot===epoch)fail(e.message);}
  finally{setTimeout(poll,260);}
}
function setupPanes(){
  const template=$("chartTemplate"),grid=$("chartGrid");
  suffixes.forEach((s,i)=>{
    const pane=template.content.firstElementChild.cloneNode(true), picker=pane.querySelector("select"),
          value=pane.querySelector("small"),canvas=pane.querySelector("canvas"),empty=pane.querySelector(".chartWrap span");
    picker.id="channel"+s;value.id="plotValue"+s;canvas.id="chart"+s;empty.id="emptyPlot"+s;
    picker.setAttribute("aria-label",`图窗 ${i+1} 通道`);canvas.setAttribute("aria-label",`趋势图 ${i+1}`);
    pane.addEventListener("focusin",()=>{activeSlot=i;});
    picker.onchange=e=>pickChannel(i,Number(e.target.value));
    panes.push(pane);grid.append(pane);
  });
  $("paneCount").replaceChildren(...suffixes.map((_,i)=>new Option(`${i+1} 窗`,i+1)));
  setPaneCount(paneCount);
}
function setPaneCount(count){
  paneCount=count;activeSlot=Math.min(activeSlot,count-1);
  $("paneCount").value=count;
  $("chartGrid").dataset.columns=count===1?1:count<=4?2:count<=9?3:4;
  panes.forEach((p,i)=>{p.hidden=i>=count;});
}
function channels(count){
  if(count===channelCount&&$("channel").options.length)return;
  channelCount=count;
  const total=count||12;
  suffixes.forEach((s,slot)=>{
    const picker=$("channel"+s);
    if(slots[slot]>=total)slots[slot]=slot%total;
    picker.replaceChildren(...Array.from({length:total},(_,i)=>new Option(chText(i),i)));
    picker.value=slots[slot];
  });
}
function pickChannel(slot,i){
  slots[slot]=i;
  activeSlot=slot;
  closeDetail();
  $("channel"+suffixes[slot]).value=i;
  requestBands();
  render();
}
const selectedBand=i=>slotBands[i]||referenceBand;
const bandKey=(lo,hi)=>`${lo}:${hi}`;
const bandText=(lo,hi)=>`${n(lo/1000,3)}–${n(hi/1000,3)} kHz`;
const isCoarse=(lo,hi)=>lo>=250&&hi<=199750&&lo%250===0&&hi%250===0;
const indexForBand=(ch,lo,hi)=>model.band_view?.keys.findIndex(([c,l,h])=>c===ch&&l===lo&&h===hi)??-1;
const historyFor=(ch,lo,hi)=>model.band_view?.history?.[indexForBand(ch,lo,hi)];
const desiredBands=()=>[...new Map(visibleSlots().map((ch,i)=>{
  const [low_hz,high_hz]=selectedBand(i);return [`${ch}:${low_hz}:${high_hz}`,{channel:ch,low_hz,high_hz}];
})).values()];
function requestBands(){
  const id=session;
  if(!id||!usesBands())return;
  bandRequests=bandRequests.catch(()=>{}).then(async()=>{
    if(id!==session||!usesBands())return;
    const result=await api("/api/bands",{session,bands:desiredBands(),mode:bandMode(),after:Math.max(0,viewport().start-.15)});
    if(id===session){model.band_view=result;render();}
  }).catch(e=>{if(id===session)fail(e.message);});
}
function selectBand(slot,lo,hi){
  slotBands[slot]=[lo,hi];
  closeDetail();
  requestBands();render();
}
function selectLargestBands(preferDetected=false){
  const variations=model.band_view?.variations;
  const detected=model.band_view?.reference_hits;
  if(!usesBands())return;
  let changed=false;
  visibleSlots().forEach((ch,i)=>{
    const b=preferDetected?(detected?.[ch]!=null?{low_hz:referenceBand[0],high_hz:referenceBand[1]}:null):variations?.[ch]?.[0];
    if(!b)return;
    slotBands[i]=[b.low_hz,b.high_hz];
    bandTools[i].form.hidden=true;
    changed=true;
  });
  if(changed){closeDetail();requestBands();render();}
}
$("largestBands").onclick=()=>selectLargestBands();
$("detectedBands").onclick=()=>selectLargestBands(true);
function setupBandTools(){
  document.querySelectorAll(".chartHead").forEach((head,i)=>{
    const box=el("div",undefined,"bandTools"),select=el("select"),form=el("form",undefined,"bandForm"),hint=el("small");
    select.setAttribute("aria-label",`趋势图 ${i+1} 频带`);
    const inputs=["下限 Hz","上限 Hz"].map(title=>{
      const label=el("label",title),input=el("input");
      Object.assign(input,{type:"number",min:10,max:200000,step:10,required:true});
      input.oninput=()=>inputs[1].setCustomValidity("");
      label.append(input);form.append(label);return input;
    });
    form.append(el("button","应用")); form.hidden=true;
    select.onchange=()=>{
      if(select.value==="manual"){
        form.hidden=false;const [lo,hi]=selectedBand(i);inputs[0].value=lo;inputs[1].value=hi;
        return;
      }
      form.hidden=true;selectBand(i,...select.value.split(":").map(Number));
    };
    form.onsubmit=e=>{
      e.preventDefault();const [lo,hi]=inputs.map(input=>input.valueAsNumber);
      if(hi<=lo){inputs[1].setCustomValidity("上限必须大于下限");form.reportValidity();return;}
      form.hidden=true;selectBand(i,lo,hi);
    };
    const bgNote=el("small",undefined,"plotBackground");
    box.append(select,form,hint);head.after(bgNote,box);
    const trackPane=el("div",undefined,"trackPane"),trackCanvas=el("canvas"),trackNote=el("small",undefined,"trackReadout");
    trackCanvas.id="track"+suffixes[i];trackCanvas.setAttribute("aria-label",`图窗 ${i+1} 局部时频谱与峰位`);
    trackPane.append(trackNote,trackCanvas);box.after(trackPane);trackPane.hidden=true;
    const voltage=el("div",undefined,"voltagePane"), view=el("div",undefined,"chartWrap voltageWrap"),
          canvas=el("canvas"), empty=el("span"), inspect=el("button","2 ms 细节"),
          voltageHead=el("div",undefined,"voltageHead");
    canvas.id="voltage"+suffixes[i];canvas.setAttribute("aria-label",`趋势图 ${i+1} 带通电压范围`);
    inspect.type="button";inspect.title="查看窗口右端的带通电压细节";
    inspect.onclick=()=>openVoltageDetail(i,viewport().end);
    canvas.onclick=e=>{
      const {left,width}=canvas.getBoundingClientRect(), inset=width<230?42:61;
      const fraction=Math.min(1,Math.max(0,(e.clientX-left-inset)/Math.max(1,width-inset-10)));
      const {start,span}=viewport();openVoltageDetail(i,Math.ceil((start+fraction*span)*10-1e-9)/10);
    };
    voltageHead.append(el("span","带通电压 · µV"),inspect);
    const criterion=el("div",undefined,"criterionPane"), criterionHead=el("div",undefined,"criterionHead"),
          criterionTitle=el("strong","窄带判据"), criterionState=el("small"), criterionValues=el("small","","criterionValues"),
          criterionTarget=el("span","目标带","criterionTarget"), criterionNeighbor=el("span","邻带","criterionNeighbor"), criterionGate=el("span","幅度门槛"),
          criterionCanvas=el("canvas");
    criterionCanvas.id="criterion"+suffixes[i];
    criterionCanvas.setAttribute("aria-label",`趋势图 ${i+1} 目标带与邻带增益及窄带触发`);
    criterionHead.append(criterionTitle,criterionState);
    criterionValues.append(criterionTarget,criterionNeighbor,criterionGate);
    criterion.append(criterionHead,criterionValues,criterionCanvas);
    const raw=el("div",undefined,"rangePane"), rawNote=el("small","原始电压包络 · V"),rawCanvas=el("canvas");
    rawCanvas.id="rawRange"+suffixes[i];rawCanvas.setAttribute("aria-label",`趋势图 ${i+1} 原始电压最小至最大`);
    raw.append(rawNote,rawCanvas);raw.hidden=true;
    view.append(canvas,empty);voltage.append(voltageHead,view);head.parentElement.append(raw,criterion,voltage);
    bandTools.push({box,select,form,hint,inputs,voltage,empty,inspect,bgNote,raw,rawNote,trackPane,trackNote,criterion,criterionTitle,criterionState,criterionValues,criterionTarget,criterionNeighbor,criterionGate,ch:null,signature:null});
  });
}
function renderBandTools(){
  $("largestBands").disabled=!visibleSlots().some(ch=>model.band_view?.variations?.[ch]?.length);
  $("detectedBands").disabled=!visibleSlots().some(ch=>model.band_view?.reference_hits?.[ch]!=null);
  $("fastControls").hidden=metric!=="fast";
  $("levelLegend").hidden=metric!=="levels";
  $("driftLegend").hidden=metric!=="ewma";
  $("trackLegend").hidden=metric!=="track";
  $("chartGrid").classList.toggle("trackMode",metric==="track");
  $("plotAddons").hidden=!$("monitorView").classList.contains("expanded")||!["band","levels"].includes(metric);
  bandTools.forEach((tool,i)=>{
    if(i>=paneCount)return;
    const ch=slots[i];tool.criterion.hidden=tool.voltage.hidden=metric!=="band";
    tool.box.hidden=!usesBands();tool.trackPane.hidden=metric!=="track";
    tool.raw.hidden=metric!=="levels"||ch===null;
    tool.bgNote.hidden=usesBands()||ch===null;
    if(tool.box.hidden)return;
    const changed=ch!==tool.ch;tool.ch=ch;
    const [lo,hi]=selectedBand(i);
    const key=bandKey(lo,hi),ref=bandKey(...referenceBand);
    const hits=(model.band_view?.candidates?.[ch]||[]).filter(c=>bandKey(c.low_hz,c.high_hz)!==ref);
    const occupied=new Set([ref,...hits.map(c=>bandKey(c.low_hz,c.high_hz))]);
    const variation=(model.band_view?.variations?.[ch]||[]).filter(c=>!occupied.has(bandKey(c.low_hz,c.high_hz)));
    const rankedRef=model.band_view?.variations?.[ch]?.find(c=>bandKey(c.low_hz,c.high_hz)===ref);
    const hitRef=model.band_view?.reference_hits?.[ch];
    const signature=JSON.stringify([hits,variation,rankedRef,hitRef,key]);
    if(tool.signature!==signature&&document.activeElement!==tool.select){
      const opts=[new Option(`${hitRef!=null?"已检出":"参考"} · ${bandText(...referenceBand)}${rankedRef?` · 变化 ${n(rankedRef.db,1)} dB`:""}`,ref)];
      const add=(title,list,sign)=>{
        if(!list.length)return;
        const group=el("optgroup");group.label=title;
        for(const c of list)group.append(new Option(`${bandText(c.low_hz,c.high_hz)} · ${sign&&c.db>=0?"+":""}${n(c.db,1)} dB`,bandKey(c.low_hz,c.high_hz)));
        opts.push(group);
      };
      add("相对背景的扫描候选",hits,true);
      add("本记录波动较大的频带（不作判决）",variation,false);
      if(key!==ref&&!occupied.has(key)&&!variation.some(c=>bandKey(c.low_hz,c.high_hz)===key)){
        opts.push(new Option(`当前 · ${bandText(lo,hi)}`,key));
      }
      opts.push(new Option("自定义频带…","manual"));tool.select.replaceChildren(...opts);tool.signature=signature;
    }
    const listed=[...tool.select.options].some(o=>o.value===key);
    if(changed){tool.form.hidden=listed;tool.inputs[0].value=lo;tool.inputs[1].value=hi;}
    if(document.activeElement!==tool.select)tool.select.value=!tool.form.hidden||!listed?"manual":key;
    const history=historyFor(ch,lo,hi);
    tool.hint.textContent=[bandText(lo,hi),history?.state==="loading"?"正在补算已播放区段…":
      history?.state==="error"?`补算失败：${history.message}`:model.follow&&key!==ref?"在线模式从选中后记录":null,
      last()?.spectral_status?.[ch]==="artifact_or_flat"&&last()?.bands?.[ch]?"当前窗只显示 RMS，不作判决":null].filter(Boolean).join(" · ");
  });
}
function render(){
  const f=last(),h=model.header,q=model.reference,c=f?.maw,s=model.status;
  const live=!!model.follow;
  const searching=s==="searching";
  const multiple=model.source?.reason==="multiple_recordings";
  const failed=s==="error";
  const stale=live&&!failed&&(model.source?.state==="waiting")&&(model.since_arrival_s===null||model.since_arrival_s>=1);
  const pendingHeader=model.source?.reason==="header_being_written";
  const t=f?.end_s??(s==="warming"?model.rebuilt_s??0:h?.background_prefix?q?.seconds??0:0);
  const duration=h?.duration_s;
  show("topStatus",searching&&multiple?"检测到多个写入文件":stale&&["running","loading"].includes(s)?pendingHeader?"等待段头写入":"等待完整数据段":live&&s==="running"?"跟随中":statusLabel(s));
  const input=h?.input||model.input_path;
  show("fileName",input?pathName(input):searching?"等待 SyncDAQ 录制":live?"等待 TDMS 首段":"未选择记录");
  $("fileName").title=input||model.auto_folder||"";
  show("fileMeta",h?`${h.channels.length} 通道  ·  ${h.config.fs/1000} kSa/s  ·  ${h.channels[0].includes("1B5105D")?"TC2":h.channels[0].includes("1855C19")?"TC1":"TDMS"}`:model.auto_folder|| (live?"实时跟随":"本地 TDMS 回放"));
  const cal=s==="calibrating"?model.calibration:null;
  show("clock",cal?`整文件标定 ${n(cal.seconds,1)} s`:n(t,1)+" s");
  show("duration",cal?`/ ${n(cal.total,1)} s`:s==="warming"?`重算至 ${n(model.restart_at,1)} s 后开始播放`:live?"实时跟随":"/ "+(duration?n(duration,1)+" s":"—"));
  $("progress").value=cal?.total?Math.min(1,cal.seconds/cal.total):duration?Math.min(1,t/duration):0;
  const can=["running","paused","loading","calibrating","searching","warming"].includes(s);
  for(const b of ["play","step","stop"])$(b).disabled=!can;
  $("play").disabled=live||!can||s==="warming";
  $("step").disabled=live||!["running","paused"].includes(s);
  $("speed").disabled=live;
  icon($("play"),s==="paused"?"play":"pause");
  $("play").title=s==="paused"?"继续":"暂停"; $("play").setAttribute("aria-label",$("play").title);
  channels(h?.channels.length||0);
  const bg=c?.state||(s==="calibrating"?"calibrating":q?.maw_channels.length?"insufficient":"uncalibrated");
  show("bgState",f?.maw?statusLabel(bg):bg==="insufficient"?"等待 1 s 窗":statusLabel(bg));
  dot("bgDot",bg==="compatible"?"good":["deviation","check_channel","insufficient"].includes(bg)?"warn":"");
  show("refInfo",q?.seconds?`${h?.background&&h.reference_limit===null?"整文件参考":"参考"} ${n(q.seconds,1)} s · ${q.maw_channels.length} 路${c?.flagged.length?" · CH "+c.flagged.join(", "):""}`:cal?"正在读取完整背景记录":"无已知背景参考");
  const problems=f?.quality.filter(a=>a.flags.length).length;
  show("valid",f?`${f.quality.length-problems} / ${f.quality.length} 路`:"—");
  dot("validDot",f?(problems?"warn":"good"):"");
  show("validInfo",problems?`${problems} 路当前窗有质检标记`:"0.1 s 完整窗口");
  const unread=live&&f&&model.source?Math.max(0,model.source.source_s-f.end_s):null;
  show("rateTitle",live?"已读待判决":"处理余量");
  show("rateInfo",live?(failed?"读取已中断":stale?(pendingHeader?"等待段头写入":"等待下一完整数据段"):"已读样本与判决的时差"):"信号时长 / 计算耗时");
  show("rate",live?(Number.isFinite(unread)?n(unread,2)+" s":"—"):model.compute_ratio?n(model.compute_ratio,1)+"×":"—");
  dot("rateDot",live?(failed||stale||unread>1?"warn":f?"good":""):model.compute_ratio?(model.compute_ratio>=model.speed?"good":"warn"):"");
  const spectral=Object.entries(f?.spectral_active||{});
  const narrow=spectral.filter(([k])=>narrowKinds.has(k));
  const broadband=spectral.find(([k])=>k==="local_broadband_gain");
  const recent=kind=>{const a=f?.last_morph[kind];return a&&f.end_s-a.confirmed_s<1;};
  const pulse=f?.pulse_active;
  const run=f?.pump==="run";
  const shape=[narrow.length&&"窄带变化",pulse?"脉冲活动":recent("synchronous_transient")&&"同步瞬态",
    f?.dip_active?.length&&"反复下冲",broadband&&"邻域宽带增强",run&&"水泵运行候选",recent("unknown_deviation")&&"未知偏离"].filter(Boolean);
  const assessed=f&&(f.spectral_status.includes("assessed")||Object.values(f.morphology).includes("assessed")||["run","stop"].includes(f.pump));
  show("response",failed?"读取中断":stale?"等待数据":shape.length===1?shape[0]:shape.length?`${shape.length} 类响应`:assessed?"当前未触发":"未评估");
  show("responseInfo",failed||stale?(f?`最近判决：${n(f.end_s,1)} s`:"暂无可评窗口"):shape.length>1?shape.join(" · "):shape.length?"物理来源未定":assessed?"未触发不等于没有目标":"暂无已标定判据");
  dot("responseDot",failed||stale||shape.length?"warn":assessed?"good":"");
  $("pumpTimeline").hidden=!h?.pump_profile;
  $("bandRateTools").hidden=metric!=="band";
  show("bandRateInfo",bandRate==="fast"?"100 ms 窗 · 25 ms 步长":"先低通带内功率（3 Hz），再每 100 ms 输出 RMS");
  renderChannels(f,c);
  renderEvents();
  renderBandTools();
  draw();
}
function renderChannels(f,c){
  show("mawTime",c?`M / A · ${n(c.end_s,1)} s`:"M / A · 1 s");
  const rows=[];
  for(let i=0;i<(channelCount||12);i++){
    const info=c?.channels[i],q=f?.quality[i],b=f?.bands[i];
    const flags=q?.flags||[];
    const z=info?.z?.filter(Number.isFinite).map(Math.abs);
    const button=el("button",chText(i),"channelButton"); button.type="button";
    const shown=visibleSlots().indexOf(i);
    button.addEventListener("click",()=>pickChannel(shown<0?activeSlot:shown,i));
    const tr=el("tr",undefined,shown>=0?"current":"");
    const cell=el("td");cell.append(button);tr.append(cell);
    for(const a of [n(info?.M_v,6),n((info?.A_v??NaN)*1e3,3),n(b?.rms_uv,2),n(b?.gain_db,1),z?.length?n(Math.max(...z),1):"—"]){tr.append(el("td",a));}
    const qc=el("td");
    qc.append(el("span",flags.length?flags.map(statusLabel).join(" / "):
      c?.flagged.includes(i+1)?"背景偏离":info?.assessed?"无标记":"未标定",
      "badge "+(flags.length||c?.flagged.includes(i+1)?"warn":info?.assessed?"good":"")));
    tr.append(qc);rows.push(tr);
  }
  $("channels").replaceChildren(...rows);
}
function evidence(e){
  const out=[];
  if(e.band_hz)out.push(e.band_hz.map(v=>n(v/1000,3)).join("–")+" kHz");
  if(Number.isFinite(e.target_rms_uv))out.push(n(e.target_rms_uv)+" µV");
  if(Number.isFinite(e.target_db))out.push(n(e.target_db,1)+" dB");
  if(Number.isFinite(e.depth_v))out.push(n(e.depth_v,2)+" V 深度");
  if(Number.isFinite(e.peak_step_v))out.push(n(e.peak_step_v,3)+" V 跳变");
  if(Number.isFinite(e.cluster_count))out.push(e.cluster_count+" 簇");
  if(Number.isFinite(e.model_score))out.push("得分 "+n(e.model_score,3));
  return out.join(" · ")||"—";
}
function renderEvents(){
  const filter=$("filter").value;
  const subset=events.filter(e=>filter==="all"|| (filter==="qc"?e.status==="qc":e.status!=="exploratory"));
  show("eventCount",`${subset.length} / ${events.length}`);
  $("export").disabled=!events.length;
  const rows=subset.slice(-90).reverse().map(e=>{
    const tr=el("tr");
    const channels=e.channels||(e.channel?[e.channel]:[]);
    for(const x of [n(e.confirmed_s,2)+" s",statusLabel(e.kind),channels.map(x=>chText(x-1)).join(", ")||"—",evidence(e),statusLabel(e.status)])tr.append(el("td",x));
    return tr;
  });
  if(!rows.length){const tr=el("tr"),td=el("td","暂无事件");td.colSpan=5;tr.append(td);rows.push(tr);}
  $("events").replaceChildren(...rows);
}
function surface(id){
  const canvas=$(id),{width:w,height:h}=canvas.getBoundingClientRect(),r=devicePixelRatio||1;
  if(!w||!h)return null;
  const sw=Math.round(w*r),sh=Math.round(h*r);
  if(canvas.width!==sw||canvas.height!==sh){canvas.width=sw;canvas.height=sh;}
  const g=canvas.getContext("2d");g.setTransform(r,0,0,r,0,0);g.clearRect(0,0,w,h);return {w,h,g};
}
const metrics={A_v:[1e3,"mV"],band:[1,"µV"],track:[1,"µV"],fast:[1,"V"],levels:[1,"V"],ewma:[1,"V"]};
function trendRows(channel,start,end){
  if(timeCache?.key!==timeKey())return [];
  const slot=timeCache.channels.indexOf(channel);
  return (timeCache.series[slot]||[]).filter(([t])=>t>=start-.11&&t<=end+(metric==="fast"?.101:1e-6));
}
function viewport(){
  const span=Number($("span").value),latest=last()?.end_s||0;
  const oldest=Math.max(0,Math.round(((frames[0]?.end_s||.1)-.1)*10)/10);
  const minimum=Math.min(latest,oldest+span);
  const cursor=Math.max(minimum,Math.min(latest,viewEnd??latest));
  const end=Math.max(oldest+span,cursor);
  return {span,latest,minimum,end,start:end-span};
}
function draw(){
  const {span,start,end,latest,minimum}=viewport();
  const range=$("viewPosition"), digits=metric==="fast"?2:1, step=metric==="fast"?.01:.1;
  range.step=step;range.min=minimum;range.max=latest;range.value=Math.min(latest,end);
  range.disabled=latest-minimum<step*.9;
  range.setAttribute("aria-valuetext",`查看至 ${n(Math.min(latest,end),digits)} 秒`);
  $("followView").disabled=viewEnd===null;
  const restart=Math.min(latest,end);
  $("restartView").hidden=!!model.follow;
  $("restartView").disabled=starting||!last()||model.status==="warming";
  show("restartLabel",last()?`从 ${n(restart,1)} s 重播`:"从查看位置重播");
  $("restartView").title="从文件头重算，从查看窗口右端开始播放";
  show("viewRange",`${n(start,digits)}–${n(end,digits)} s`);
  suffixes.forEach((s,i)=>{
    if(i>=paneCount)return;
    drawPlot(s,slots[i],span,start,end);
    if(metric==="band"){drawCriterion(i,start,end);drawVoltage(i,start,end);}
    if(metric==="track")drawTrackHeat(i,start,end);
    if(metric==="levels")drawRawRange(s,slots[i],start,end);
  });
  drawTimeline(span,start,end);
  if($("backgroundDetails").open)renderBackgroundDetails(end);
  if(metric==="band")drawDetail();
}
function renderBackgroundDetails(end){
  const frame=frames.findLast(f=>f.end_s<=end+.001&&f.maw);
  const data=frame?.maw, refs=model.reference?.maw_reference||[];
  const state=data?statusLabel(data.state):"暂无完整窗口";
  show("backgroundWindow",data?`${n(data.end_s-1,1)}–${n(data.end_s,1)} s · ${state}`:state);
  const cutoff=data?.cutoff??8;
  show("backgroundThreshold",`各列下方为当前值 / 背景参考。|稳健分数| > ${cutoff} 为单项超限。CH08、CH11 可查看，但不参与阵列偏离汇总。`);
  const metrics=[["M_v","M",1e3,"V",6],["A_v","A",1e3,"mV",3],["W_v","W",1e6,"µV",2]];
  const rows=(data?.channels||[]).map((c,i)=>{
    const tr=el("tr"), ref=refs[i]||[], hits=[];
    tr.append(el("td",chText(i)+(i===7||i===10?" · 不计汇总":"")));
    metrics.forEach(([key,title,scale,unit,dp],j)=>{
      const now=c[key], base=ref[j], z=c.z?.[j], flag=Number.isFinite(z)&&Math.abs(z)>cutoff;
      const have=Number.isFinite(now)&&Number.isFinite(base)&&(j===0||base>0);
      const delta=have?(j===0?(now-base)*1e3:(now/base-1)*100):NaN;
      const d=Number.isFinite(delta)?`${delta>0?"+":""}${n(delta,j===0?3:2)} ${j===0?"mV":"%"}`:"—";
      const physicalScale=j===0?1:scale;
      const td=el("td",d,flag?"thresholdHit":undefined);
      td.append(el("small",`${n(Number.isFinite(now)?now*physicalScale:NaN,dp)} / ${n(Number.isFinite(base)?base*physicalScale:NaN,dp)} ${unit}`));
      if(Number.isFinite(z))td.title=`稳健分数 ${z>0?"+":""}${n(z,2)}`;
      if(flag)hits.push(`${title} ${z>0?"+":""}${n(z,1)}`);
      tr.append(td);
    });
    tr.append(el("td",hits.join(" · ")||(c.assessed?"—":"无参考或无有效窗"),hits.length?"thresholdHit":undefined));
    return tr;
  });
  $("backgroundRows").replaceChildren(...rows);
}
function drawTimeline(span,start,end){
  const pump=frames.findLast(f=>f.end_s<=end+.001)?.pump_metrics;
  $("linePump").title=pump?`${n(pump.end_s,1)} s · 得分 ${n(pump.score,3)} / 阈值 ${n(pump.threshold,3)}`:"水泵运行区段";
  const base=f=>f.morphology.pulse==="assessed";
  const bg=f=>f.maw?.state;
  const rows=[
    ["lineTransient",base,()=>false],
    ["linePulse",base,f=>f.pulse_active],
    ["lineBand",f=>f.spectral_status.includes("assessed"),f=>Object.keys(f.spectral_active).some(k=>narrowKinds.has(k))],
    ["lineDip",f=>f.morphology.dip==="assessed",f=>f.dip_active?.length>0],
    ["lineBg",f=>["compatible","check_channel","deviation"].includes(bg(f)),f=>["check_channel","deviation"].includes(bg(f))],
    ["linePump",f=>["run","stop"].includes(f.pump),f=>f.pump==="run"]
  ];
  for(const [id,assessed,active] of rows){
    const b=surface(id);if(!b)continue;
    const px=t=>(t-start)*b.w/span;
    for(const f of frames){
      if(f.end_s<=start||f.end_s>end+.001)continue;
      b.g.fillStyle=active(f)?"#ab562e":assessed(f)?"#b7d5cb":"#e1e6e3";
      const from=Math.max(0,px(f.end_s-.1));
      b.g.fillRect(from,0,px(f.end_s)-from+.2,b.h);
    }
    if(id==="lineTransient"){
      b.g.fillStyle="#ab562e";
      for(const e of events){
        if(e.kind!=="synchronous_transient"||e.start_s<start||e.start_s>end)continue;
        b.g.beginPath();b.g.arc(px(e.start_s),b.h/2,Math.min(2.7,b.h/2),0,2*Math.PI);b.g.fill();
      }
    }
  }
  const a=surface("lineAxis");if(!a)return;
  a.g.font="10px Segoe UI, sans-serif";a.g.fillStyle="#60746c";
  const count=a.w<340?3:6;
  for(let j=0;j<=count;j++){
    a.g.textAlign=j===0?"left":j===count?"right":"center";
    const t=start+span*j/count;
    a.g.fillText(`${n(t,Number.isInteger(t)?0:1)}${j===count?" s":""}`,a.w*j/count,11);
  }
}
function drawPlot(s,selected,span,start,end){
  const a=surface("chart"+s);if(!a)return;
  const {w,h,g}=a, left=w<230?42:61,right=10,top=12,bottom=23;
  const x=t=>left+(t-start)*(w-left-right)/span;
  const [scale,unit]=metrics[metric];
  let prior=-1; const points=[], second=[];
  const timed=timeModes.has(metric);
  const [loHz,hiHz]=selectedBand(suffixes.indexOf(s));
  const v=model.band_view, matching=v?.mode===bandRate?indexForBand(selected,loHz,hiHz):-1;
  const shownEnd=Math.min(end,last()?.end_s||0);
  if(metric==="track"){
    const track=getTrack(selected,loHz,hiHz);
    for(const [t,,fixed,moving] of track?.rows||[]){
      if(t<start-.11||t>shownEnd+.001)continue;
      points.push([t,fixed]);second.push([t,moving]);
    }
  }
  if(metric==="band"&&matching>=0)points.push(...(v.series[matching]||[]).filter(([t])=>t>=start-.11&&t<=shownEnd+.001));
  if(timed){
    const idx=Number($("fastWindow").value);
    for(const [t,v] of trendRows(selected,start,shownEnd)){
      if(metric==="fast")v.forEach((pair,i)=>{
        const rel=t-(v.length-1-i)/100;
        if(rel>=start-.011&&rel<=shownEnd+1e-6)points.push([rel,pair[idx]]);
      });
      else {points.push([t,v[0]]);second.push([t,v[1]]);}
    }
  }
  if(!timed&&!usesBands())for(const f of frames){
    if(f.end_s<start-.11||f.end_s>shownEnd+.001)continue;
    const z=f.maw;
    if(z&&z.end_s!==prior){points.push([z.end_s,(z.channels[selected]?.[metric]??NaN)*scale]);prior=z.end_s;}
  }
  const vals=points.concat(second).map(p=>p[1]).filter(Number.isFinite);
  const empty=$("emptyPlot"+s);empty.hidden=vals.length!==0;
  empty.textContent=usesBands()&&last()?historyFor(selected,loHz,hiHz)?.state==="loading"?"正在补算历史频带…":"所选频带暂无有效窗口":
    timed&&last()&&timeCache?.key!==timeKey()?"正在读取时域趋势…":"尚无采样窗口";
  const current=points.at(-1);
  const val=metric==="band"?(current&&Math.abs(current[0]-shownEnd)<.001?current[1]:null):
    metric==="track"||metric==="ewma"?second.at(-1)?.[1]:!timed?vals.at(-1):current?.[1];
  show("plotValue"+s,Number.isFinite(val)?`${n(val,unit==="V"?6:2)} ${unit}`:"—");
  let reference=null;
  if(timed){
    const note=bandTools[suffixes.indexOf(s)].bgNote;
    const raw=model.reference?.maw_reference?.[selected]?.[0];
    reference=Number.isFinite(raw)?raw:null;
    note.classList.remove("over");
    const delta=reference!==null&&Number.isFinite(val)?(val-reference)*1000:NaN;
    note.textContent=(metric==="levels"?`均值 / 中位数 ${n(val,6)} / ${n(second.at(-1)?.[1],6)} V · `:"")+
      `背景 ${n(reference,6)} V · 差值 ${signed(delta,3)} mV`;
  }else if(!usesBands()){
    const raw=model.reference?.maw_reference?.[selected]?.[1];
    const note=bandTools[suffixes.indexOf(s)].bgNote;
    const datum=frames.findLast(f=>f.end_s<=shownEnd+.001&&f.maw)?.maw?.channels[selected];
    const measured=datum?.[metric];
    const cut=frames.findLast(f=>f.end_s<=shownEnd+.001&&f.maw)?.maw?.cutoff??8;
    note.classList.toggle("over",Number.isFinite(datum?.z?.[1])&&Math.abs(datum.z[1])>cut);
    if(Number.isFinite(raw)){
      reference=raw*scale;
      const delta=Number.isFinite(measured)?(measured/raw-1)*100:null;
      note.textContent=`背景 ${n(reference,3)} ${unit} · 偏移 ${Number.isFinite(delta)?`${delta>=0?"+":""}${n(delta,2)} %`:"—"}`;
    } else note.textContent="背景 — · 偏移 —";
  }
  const bounds=reference===null?vals:[...vals,reference];
  let lo=bounds.length?Math.min(...bounds):0,hi=bounds.length?Math.max(...bounds):1;
  const margin=Math.max((hi-lo)*.11,unit==="V"?1e-6:.0001);
  lo-=margin;hi+=margin;if(unit!=="V")lo=Math.max(0,lo);
  const y=v=>h-bottom-(v-lo)/(hi-lo)*(h-top-bottom);
  g.font="11px Segoe UI, sans-serif";g.fillStyle="#576e65";g.strokeStyle="#dfebe4";g.lineWidth=1;
  const ycount=w<230?3:4, xcount=w<230?2:5;
  for(let j=0;j<=ycount;j++){
    const tick=lo+(hi-lo)*j/ycount,yy=y(tick);
    g.beginPath();g.moveTo(left,yy);g.lineTo(w-right,yy);g.stroke();
    if(bounds.length){g.textAlign="right";g.fillText(n(tick,unit==="V"?(w<230?4:6):2),left-5,yy+4);}
  }
  for(let j=0;j<=xcount;j++){
    const tt=start+j*span/xcount,xx=x(tt);
    g.beginPath();g.moveTo(xx,top);g.lineTo(xx,h-bottom);g.stroke();g.textAlign="center";
    if(j===xcount)g.textAlign="right";
    g.fillText(n(tt,span<=2?2:tt%1?1:0)+(j===xcount?" s":""),xx,h-bottom+15);
  }
  g.save();g.beginPath();g.rect(left,top,w-left-right,h-top-bottom);g.clip();
  if(reference!==null){
    g.strokeStyle="#a25a34";g.setLineDash([5,3]);g.beginPath();g.moveTo(left,y(reference));
    g.lineTo(w-right,y(reference));g.stroke();g.setLineDash([]);
  }
  const gap=metric==="fast"?.015:["levels","track"].includes(metric)?.15:metric==="band"?(bandRate==="fast"?.04:.16):1.5;
  trace(g,points,x,y,gap,metric==="track"?"#ab562e":"#087b6a",metric==="ewma"?1:1.5);
  trace(g,second,x,y,gap,metric==="track"?"#087b6a":"#615491",1.5);
  g.restore();
}
function trace(g,points,x,y,maxGap,color,width){
  if(!points.length)return;
  g.strokeStyle=g.fillStyle=color;g.lineWidth=width;g.beginPath();
  let prev=null, only=null, count=0;
  for(const [t,v] of points){
    if(!Number.isFinite(v)){prev=null;continue;}
    if(prev===null||t-prev>maxGap)g.moveTo(x(t),y(v));else g.lineTo(x(t),y(v));
    only=[t,v];count++;prev=t;
  }
  g.stroke();
  if(count===1){g.beginPath();g.arc(x(only[0]),y(only[1]),3,0,Math.PI*2);g.fill();}
}
function getTrack(ch,lo,hi){
  const v=model.band_view;
  return v?.mode==="track"?v.tracks?.[indexForBand(ch,lo,hi)]:null;
}
function heatImage(tool,heat){
  if(tool.heatKey===heat.data&&tool.heat?.width===heat.width&&tool.heat?.height===heat.height)return tool.heat;
  const raw=atob(heat.data),{width,height}=heat;
  const canvas=tool.heat||el("canvas");canvas.width=width;canvas.height=height;
  const ctx=canvas.getContext("2d"),image=ctx.createImageData(width,height);
  let maximum=1;for(let i=0;i<raw.length;i++)maximum=Math.max(maximum,raw.charCodeAt(i));
  for(let col=0;col<width;col++)for(let row=0;row<height;row++){
    const value=raw.charCodeAt(col*height+row),v=value?Math.max(0,(value-maximum+100)/100):0;
    const p=((height-row-1)*width+col)*4;
    image.data[p]=24+231*v*v;image.data[p+1]=44+154*v;image.data[p+2]=56+42*v;image.data[p+3]=255;
  }
  ctx.putImageData(image,0,0);tool.heat=canvas;tool.heatKey=heat.data;return canvas;
}
function drawTrackHeat(i,start,end){
  const tool=bandTools[i],a=surface("track"+suffixes[i]);if(!a)return;
  const {g,w,h}=a,left=w<230?42:61,right=w-10,top=5,bottom=h-12;
  const [lo,hi]=selectedBand(i),track=getTrack(slots[i],lo,hi);
  const now=track?.rows.findLast(r=>r[0]<=end+.001&&r[0]>=start);
  const state=now?.[4], text={locked:"带内",outside:"已出固定带",ambiguous:"多峰，未锁定",lost:"丢峰，未锁定"};
  tool.trackNote.textContent=now?`${text[state]}${Number.isFinite(now[1])?` · 峰位 ${n(now[1]/1000,4)} kHz`:""} · 固定 ${n(now[2],1)} / 追踪 ${n(now[3],1)} µV`:
    historyFor(slots[i],lo,hi)?.state==="loading"?"补算谱线轨迹…":"暂无谱线轨迹";
  tool.trackNote.classList.toggle("warn",state!=="locked");
  if(!track||!track.heat)return;
  const x=t=>left+(right-left)*(t-start)/(end-start);
  const y=f=>bottom-(bottom-top)*(f-track.from_hz)/(track.to_hz-track.from_hz);
  const heat=track.heat, img=heatImage(tool,heat);
  g.save();g.beginPath();g.rect(left,top,right-left,bottom-top);g.clip();g.imageSmoothingEnabled=false;
  const step=heat.step_s;
  for(let j=0;j<heat.width;j++){
    const t=heat.time[j]-.1,stop=Math.min((heat.time[j+1]??Infinity)-.1,t+step,track.rows.at(-1)[0]);
    const from=x(t),width=Math.max(0,x(stop)-from);
    if(width&&from<right&&from+width>left)g.drawImage(img,j,0,1,heat.height,from,top,width+.15,bottom-top);
  }
  g.strokeStyle="#faaf78";g.setLineDash([4,3]);g.beginPath();
  for(const f of [lo,hi])if(f>=track.from_hz&&f<=track.to_hz){g.moveTo(left,y(f));g.lineTo(right,y(f));}
  g.stroke();g.setLineDash([]);
  trace(g,track.rows.map(([t,peak])=>[t,peak]),x,y,.15,"#fff",1.2);g.restore();
  g.font="10px Segoe UI, sans-serif";g.textAlign="right";g.fillStyle="#576e65";
  for(const f of [track.to_hz,(track.to_hz+track.from_hz)/2,track.from_hz])g.fillText(n(f/1000,3),left-4,Math.min(bottom,y(f)+9));
  g.fillText("kHz",left-4,bottom+10);
}
function drawRawRange(s,ch,start,end){
  const a=surface("rawRange"+s);if(!a)return;
  const {g,w,h}=a,left=w<230?42:61,right=w-10,top=9,bottom=h-20;
  const x=t=>left+(t-start)*(right-left)/(end-start);
  const rows=trendRows(ch,start,end).filter(([t,v])=>t>start&&Number.isFinite(v[2])&&Number.isFinite(v[3]));
  const note=bandTools[suffixes.indexOf(s)].rawNote, lastRow=rows.at(-1)?.[1];
  note.textContent=lastRow?`原始包络 · 窗内 ${n(lastRow[2],5)} 至 ${n(lastRow[3],5)} V`:"原始包络 · V";
  const lo=rows.length?Math.min(...rows.map(([,v])=>v[2])):0;
  const hi=rows.length?Math.max(...rows.map(([,v])=>v[3])):1;
  const pad=Math.max(1e-6,(hi-lo)*.08), y=v=>bottom-(v-lo+pad)*(bottom-top)/(hi-lo+2*pad);
  const bins=new Map();
  for(const [t,v] of rows){
    // Retain both extremes when more than one time bin is compressed into a pixel.
    const first=Math.floor(Math.max(left,x(t-.1))), last=Math.min(Math.ceil(right)-1,Math.ceil(x(t))-1);
    for(let p=first;p<=last;p++){
      const [a,b]=bins.get(p)||[Infinity,-Infinity];bins.set(p,[Math.min(a,v[2]),Math.max(b,v[3])]);
    }
  }
  g.font="10px Segoe UI, sans-serif";g.fillStyle="#576e65";g.textAlign="right";g.strokeStyle="#dfebe4";
  for(const tick of [lo,(lo+hi)/2,hi])if(rows.length){
    const yy=y(tick);g.fillText(n(tick,w<230?3:5),left-4,yy+3);g.beginPath();g.moveTo(left,yy);g.lineTo(right,yy);g.stroke();
    if(hi===lo)break;
  }
  for(let j=0,k=w<230?2:5;j<=k;j++){
    const t=start+(end-start)*j/k,xx=x(t);g.beginPath();g.moveTo(xx,top);g.lineTo(xx,bottom);g.stroke();
    g.textAlign=j===k?"right":"center";g.fillText(n(t,end-start<=2?2:1)+(j===k?" s":""),xx,h-4);
  }
  g.strokeStyle="#386782";g.beginPath();for(const [p,[a,b]] of bins){g.moveTo(p+.5,y(b));g.lineTo(p+.5,Math.max(y(a),y(b)+1));}g.stroke();
}
function voltageAxes(a,parts,lo,hi,timeLabels){
  const {w,h,g}=a, left=w<230?42:61,right=w-10,top=5,bottom=h-18;
  const y=v=>bottom-(v-lo)*(bottom-top)/(hi-lo);
  g.font="10px Segoe UI, sans-serif";g.fillStyle="#576e65";
  for(let j=0;j<=parts;j++){
    const x=left+(right-left)*j/parts;
    g.strokeStyle="#dfebe4";g.beginPath();g.moveTo(x,top);g.lineTo(x,bottom);g.stroke();
    g.textAlign=j===0?"left":j===parts?"right":"center";g.fillText(timeLabels(j/parts,j===parts),x,h-4);
  }
  for(const val of [lo,0,hi]){
    const at=y(val);g.strokeStyle=val===0?"#9cafaa":"#dfebe4";
    g.beginPath();g.moveTo(left,at);g.lineTo(right,at);g.stroke();
    g.textAlign="right";g.fillText(n(val,Math.max(0,Math.abs(val)<1?2:Math.abs(val)<10?1:0)),left-4,at+3);
  }
  return {left,right,y};
}
const signed=(v,k=1)=>Number.isFinite(v)?`${v>0?"+":""}${n(v,k)}`:"—";
function drawCriterion(i,start,end){
  const tools=bandTools[i],a=surface("criterion"+suffixes[i]);if(!a)return;
  const {g,w,h}=a, ch=slots[i], left=w<230?42:61, right=w-10, top=5,bottom=h-12;
  const cfg=model.header?.config,gate=cfg?.gain_db??4,target=cfg?.target||referenceBand;
  tools.criterionTitle.textContent=`窄带判据 · ${bandText(...target)}`;
  tools.criterionTitle.title="固定判据频带，与上图所选频带及快慢模式无关";
  const source=frames.findLast(f=>f.end_s<=end+.001);
  const hit=f=>{
    for(const k of narrowKinds)if(f?.spectral_active?.[k]?.includes(ch+1))return true;
    return false;
  };
  const assessed=source?.spectral_status?.[ch]==="assessed", row=source?.bands?.[ch], active=hit(source);
  const kind=row?.window_kind;
  tools.criterionState.textContent=active?(!assessed?"状态保持 · 当前未评估":narrowKinds.has(kind)?"已触发":"状态保持"):
    !assessed?"未评估":narrowKinds.has(kind)?"待确认":kind?statusLabel(kind):"未触发";
  tools.criterionState.classList.toggle("active",active);
  tools.criterionTarget.textContent=`目标带 ${signed(row?.gain_db)} dB`;
  tools.criterionNeighbor.textContent=`邻带 ${signed(row?.neighbor_db)} dB`;
  tools.criterionGate.textContent=`幅度门槛 ±${gate} dB`;
  tools.criterionValues.title=`目标高于邻带：${signed(row?.line_excess_db)} dB；相对背景峰漂移：${signed(row?.peak_shift_hz)} Hz。底部色条为实际触发状态。`;
  const visible=frames.filter(f=>f.end_s>=start-.001&&f.end_s<=end+.001);
  const maximum=visible.reduce((max,f)=>Math.max(max,...[f.bands?.[ch]?.gain_db,f.bands?.[ch]?.neighbor_db]
    .filter(Number.isFinite).map(Math.abs)),gate*1.5);
  const y=v=>bottom-(v+maximum)*(bottom-top)/(2*maximum);
  const x=t=>left+(right-left)*(t-start)/(end-start);
  g.font="9px Segoe UI, sans-serif";g.fillStyle="#60746c";g.textAlign="right";
  for(const gateValue of [-gate,0,gate]){
    const at=y(gateValue);
    g.fillText(`${signed(gateValue,0)}`,left-3,at+3);
    g.strokeStyle=gateValue?"#ad805d":"#c5d5ce";
    if(gateValue)g.setLineDash([4,3]);
    g.beginPath();g.moveTo(left,at);g.lineTo(right,at);g.stroke();g.setLineDash([]);
  }
  for(const [name,color] of [["gain_db","#087b6a"],["neighbor_db","#6675a1"]]){
    g.strokeStyle=color;g.beginPath();let lastTime=null;
    for(const f of visible){
      const value=f.bands?.[ch]?.[name],t=f.end_s;
      if(!Number.isFinite(value)){lastTime=null;continue;}
      if(lastTime===null||t-lastTime>.16)g.moveTo(x(t),y(value));else g.lineTo(x(t),y(value));
      lastTime=t;
    }
    g.stroke();
  }
  for(const f of visible){
    g.fillStyle=hit(f)?"#ab562e":f.spectral_status?.[ch]==="assessed"?"#b7d5cb":"#e1e6e3";
    const first=Math.max(left,x(f.end_s-.1));g.fillRect(first,h-7,Math.max(0,x(f.end_s)-first)+.3,5);
  }
}
function drawVoltage(i,start,end){
  const tool=bandTools[i],a=surface("voltage"+suffixes[i]);if(!a)return;
  const ch=slots[i], [lo,hi]=selectedBand(i),view=model.band_view;
  const index=view?.keys.findIndex(([c,l,h])=>c===ch&&l===lo&&h===hi)??-1;
  const rows=(view?.voltage?.[index]||[]).filter(([t,v])=>t>=start-.001&&t<=end+.001&&Number.isFinite(v));
  tool.empty.hidden=rows.length>0;tool.empty.textContent=historyFor(ch,lo,hi)?.state==="loading"?"正在补算带通电压…":"所选频带尚无带通电压";
  tool.inspect.disabled=!rows.length;
  const peak=Math.max(.001,...rows.map(([,low,high])=>Math.max(Math.abs(low),Math.abs(high))));
  const {left,right,y}=voltageAxes(a,4,-1.12*peak,1.12*peak,(r,final)=>n(start+r*(end-start),1)+(final?" s":""));
  if(!rows.length)return;
  const pixels=new Map();
  for(const [t,low,high] of rows){
    const x=Math.round(left+(right-left)*(t-start)/(end-start));
    const [a,b]=pixels.get(x)||[Infinity,-Infinity];pixels.set(x,[Math.min(a,low),Math.max(b,high)]);
  }
  a.g.strokeStyle="#386782";a.g.beginPath();
  for(const [x,[low,high]] of pixels){a.g.moveTo(x+.5,y(low));a.g.lineTo(x+.5,y(high));}
  a.g.stroke();
  const [t,low,high]=rows.at(-1);
  tool.inspect.title=`带通电压（µV）；${n(t,1)} s：${n(low,2)} 至 ${n(high,2)} µV。点击看 2 ms 细节。`;
}
function closeDetail(){detailEpoch++;voltageDetail=null;$("voltageDetail").hidden=true;}
async function openVoltageDetail(i,time){
  const id=++detailEpoch,ch=slots[i],end=Math.min(time,last()?.end_s||0);
  if(ch===null||!session||end<=0)return;
  const [lo,hi]=selectedBand(i);
  $("voltageDetail").hidden=false;voltageDetail=null;
  show("voltageDetailTitle",`${chText(ch)} · ${bandText(lo,hi)} · 带通电压 (µV)`);
  show("voltageDetailNote","读取 2 ms 波形…");drawDetail();
  try{
    const data=await api(`/api/band_detail?session=${session}&channel=${ch}&low_hz=${lo}&high_hz=${hi}&end=${end}`);
    if(id!==detailEpoch)return;
    voltageDetail=data.detail;
    show("voltageDetailNote",voltageDetail?`采集窗结束 ${n(voltageDetail.end_s,1)} s · 原采样率 · 因果带通`:
      "该时刻没有所选带的电压历史，可保留当前频带重新回放。");
    drawDetail();
  }catch(e){if(id===detailEpoch)show("voltageDetailNote",e.message);}
}
function drawDetail(){
  const a=surface("detailChart");if(!a||!voltageDetail)return;
  const values=voltageDetail.values_uv, length=values.length*voltageDetail.step_ms;
  const peak=1.1*Math.max(.001,...values.map(Math.abs));
  const {left,right,y}=voltageAxes(a,4,-peak,peak,(r,final)=>n((r-1)*length,2)+(final?" ms":""));
  a.g.strokeStyle="#386782";a.g.beginPath();
  values.forEach((v,j)=>{const x=left+(right-left)*j/values.length;if(j===0)a.g.moveTo(x,y(v));else a.g.lineTo(x,y(v));});
  a.g.stroke();
}
const refMode=()=>{
  $("external").hidden=$("mode").value!=="file"; $("prefixRow").hidden=$("mode").value!=="prefix";
  $("referenceDuration").hidden=$("referenceFull").checked;
  $("refSeconds").disabled=$("referenceFull").checked||$("mode").value!=="file";
  $("stopRow").hidden=!$("pump").checked;
};
const inputMode=()=>{
  const live=$("sourceMode").value==="live";
  $("input").required=!live;
  $("input").placeholder=live?"自动选择正在写入的 TDMS":"D:\\Lab\\…\\record.tdms";
  show("inputLabel",live?"采集记录（可选）":"采集记录");
  show("startLabel",live?"开始实时监测":"开始回放");
};
$("sourceMode").onchange=inputMode;
$("mode").onchange=refMode; $("pump").onchange=refMode;
$("referenceFull").onchange=refMode;
$("configure").onclick=()=>{$("setup").showModal();fail(null,"setupError");};
$("closeSetup").onclick=()=>$("setup").close();
$("closePicker").onclick=()=>$("picker").close();
$("setupForm").onsubmit=async ev=>{
  ev.preventDefault();
  if(starting)return;
  const input=$("input").value.trim(), d={input,mode:$("mode").value,background:$("background").value,
    referenceSeconds:Number($("refSeconds").value),referenceFull:$("referenceFull").checked,prefix:Number($("prefix").value),pump:$("pump").checked,
    stopSeconds:Number($("stopSeconds").value),ch6:$("ch6").checked,speed:Number($("speed").value),
    follow:$("sourceMode").value==="live",bands:desiredBands()};
  starting=true;epoch++;
  try{const r=await api("/api/start",d);clearSession(r.session);model={status:d.follow&&!d.input?"searching":"loading",follow:d.follow};fail(null);$("setup").close();render();}
  catch(e){fail(e.message,"setupError");}
  finally{starting=false;}
};
const act=(op,data={})=>api("/api/control",{op,...data}).catch(e=>fail(e.message));
$("play").onclick=()=>act(model.status==="paused"?"resume":"pause");
$("step").onclick=()=>act("step");
$("stop").onclick=()=>act("stop");
$("speed").onchange=()=>{if(["running","paused","calibrating","loading"].includes(model.status))act("speed",{speed:Number($("speed").value)});};
$("paneCount").onchange=e=>{setPaneCount(Number(e.target.value));closeDetail();requestBands();render();};
function setExpanded(expanded){
  $("monitorView").classList.toggle("expanded",expanded);
  document.body.classList.toggle("monitorExpanded",expanded);
  const button=$("expandMonitor"),label=expanded?"退出全屏":"全屏";
  icon(button,expanded?"minimize":"maximize");
  button.title=label;button.setAttribute("aria-label",label);
  render();
}
$("expandMonitor").onclick=async()=>{
  const view=$("monitorView");
  if(view.classList.contains("expanded")){
    if(document.fullscreenElement===view){await document.exitFullscreen();return;}
    setExpanded(false);
  }else{
    setExpanded(true);
    try{await view.requestFullscreen?.();}catch{/* Use the full-viewport layout if native fullscreen is unavailable. */}
  }
};
document.addEventListener("fullscreenchange",()=>setExpanded(document.fullscreenElement===$("monitorView")));
document.addEventListener("keydown",e=>{
  if(e.shiftKey&&!e.altKey&&!e.ctrlKey&&!e.metaKey&&e.code==="KeyB"&&
     !e.repeat&&!e.target.closest?.("input,select,textarea,[contenteditable],dialog")&&usesBands()){
    e.preventDefault();selectLargestBands();
  }
  if(e.key==="Escape"&&!document.fullscreenElement&&$("monitorView").classList.contains("expanded"))setExpanded(false);
});
$("plotAddons").onclick=()=>{
  const button=$("plotAddons"),open=$("monitorView").classList.toggle("withAddons");
  button.setAttribute("aria-pressed",String(open));
  button.title=open?"隐藏附图":"显示附图";button.setAttribute("aria-label",button.title);
  if(!open)closeDetail();
  draw();
};
$("span").onchange=draw;$("filter").onchange=renderEvents;
const detailSpans=[.5,1,2,5].map(t=>new Option(`${t} 秒`,t));
for(const o of detailSpans){o.hidden=true;o.disabled=true;}
$("span").prepend(...detailSpans);
$("fastWindow").onchange=draw;
$("showBackground").onclick=()=>{$("backgroundDetails").showModal();renderBackgroundDetails(viewport().end);};
$("closeBackground").onclick=()=>$("backgroundDetails").close();
$("bandRate").onchange=e=>{bandRate=e.target.value;requestBands();render();};
$("viewPosition").oninput=e=>{viewEnd=Number(e.target.value);closeDetail();draw();};
$("followView").onclick=()=>{viewEnd=null;closeDetail();draw();};
$("restartView").onclick=async()=>{
  if(starting||!last()||model.follow)return;
  const selected=Math.min(viewport().end,last().end_s);
  starting=true;epoch++;draw();
  try{
    const r=await api("/api/restart_at",{session,at:selected,bands:desiredBands()});
    clearSession(r.session);model={status:"warming",restart_at:selected,rebuilt_s:0};fail(null);
  }catch(e){fail(e.message);}
  finally{starting=false;render();}
};
$("closeVoltageDetail").onclick=closeDetail;
document.querySelectorAll("[data-metric]").forEach(button=>button.onclick=()=>{
  metric=button.dataset.metric;
  const fine=metric==="fast"||metric==="levels";
  if(!fine&&Number($("span").value)<10)$("span").value="20";
  for(const o of detailSpans){o.hidden=!fine;o.disabled=!fine;}
  if(metric!=="band")closeDetail();
  document.querySelectorAll("[data-metric]").forEach(b=>{b.classList.toggle("selected",b===button);b.setAttribute("aria-pressed",String(b===button));});
  requestBands();render();
});
$("export").onclick=()=>{
  const line=cols=>cols.map(c=>'"'+String(c??"").replaceAll('"','""')+'"').join(",");
  const csv=["确认时间_s,事件,通道,状态,指标",...events.map(e=>line([e.confirmed_s,statusLabel(e.kind),(e.channels||[e.channel]).filter(Boolean).join(";"),statusLabel(e.status),evidence(e)]))].join("\r\n");
  const a=el("a");a.href=URL.createObjectURL(new Blob(["\uFEFF",csv],{type:"text/csv;charset=utf-8"}));
  a.download="response-events.csv";a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
const folderMemoryKey="syncdaq.lastTdmsDir.v1";
let folderRequest=0;
function fileDirectory(value){
  const p=value.trim().replace(/^"|"$/g,"");
  const cut=Math.max(p.lastIndexOf("/"),p.lastIndexOf("\\"));
  if(cut<0||!p.toLowerCase().endsWith(".tdms"))return "";
  return p.slice(0,cut===0||p[cut-1]===":"?cut+1:cut);
}
function previousFolder(){try{return localStorage.getItem(folderMemoryKey)||"";}catch{return "";}}
function rememberFolder(folder){if(folder)try{localStorage.setItem(folderMemoryKey,folder);}catch{}}
const otherField=()=>pickTarget==="input"?"background":"input";
function pickerShortcuts(){
  const lastDir=previousFolder(), other=fileDirectory($(otherField()).value);
  for(const [id,dir,text] of [["lastFolder",lastDir,"上次目录"],
      ["pairedFolder",other,otherField()==="input"?"目标文件目录":"背景文件目录"]]){
    const b=$(id);b.hidden=!dir;b.title=dir;b.textContent=text;b.onclick=()=>listFolder(dir);
  }
}
async function listFolder(folder="",fallback=false){
  const id=++folderRequest;
  const target=$("fileList"); target.replaceChildren(el("p","读取目录…"));
  try{
    const d=await api("/api/files?folder="+encodeURIComponent(folder));
    if(id!==folderRequest)return;
    $("folder").value=d.folder;
    $("up").onclick=()=>listFolder(d.parent===d.folder?"":d.parent);
    const entries=d.entries.map(x=>{
      const b=el("button"); b.append(el("span"));
      icon(b.firstChild,x.dir?"folder":"file");b.append(el("span",x.name));
      b.onclick=()=>{if(x.dir)listFolder(x.path);else{$(pickTarget).value=x.path;rememberFolder(d.folder);$("picker").close();}};
      return b;
    });
    target.replaceChildren(...(entries.length?entries:[el("p","没有子目录或 TDMS 文件")]));
  }catch(e){
    if(id!==folderRequest)return;
    if(fallback&&folder){await listFolder();return;}
    target.replaceChildren(el("p",e.message));
  }
}
document.querySelectorAll("[data-pick]").forEach(b=>b.onclick=()=>{
  pickTarget=b.dataset.pick;pickerShortcuts();$("picker").showModal();
  listFolder(fileDirectory($(pickTarget).value)||fileDirectory($(otherField()).value)||previousFolder(),true);
});
["input","background","offlinePath"].forEach(id=>$(id).addEventListener("change",()=>rememberFolder(fileDirectory($(id).value))));
$("roots").onclick=()=>listFolder();$("go").onclick=()=>listFolder($("folder").value);
$("folder").onkeydown=e=>{if(e.key==="Enter")listFolder($("folder").value);};
api("/api/demos").then(ds=>{
  for(const d of ds){
    const b=el("button",d.label);b.type="button";
    b.onclick=()=>{$("input").value=d.input;$("mode").value=d.mode;$("sourceMode").value="replay";$("background").value=d.background||"";
      $("refSeconds").value=d.referenceSeconds||10;$("referenceFull").checked=!!d.referenceFull;$("prefix").value=d.prefix||10;
      $("pump").checked=Boolean(d.pump);$("stopSeconds").value=d.stopSeconds||10;$("ch6").checked=false;inputMode();refMode();};
    $("demos").append(b);
  }
}).catch(()=>{});
setupPanes();setupBandTools();
new ResizeObserver(draw).observe($("chart"));
inputMode();refMode();render();poll();
