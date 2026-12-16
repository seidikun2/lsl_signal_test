'use strict';
const $=s=>document.querySelector(s);
const esc=value=>String(value??'').replace(/[<>"'&]/g,k=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[k]));
const number=n=>n.toLocaleString('en-US',{maximumFractionDigits:4});
const paths={
  grid:'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  file:'M14 2H5v20h14V7l-5-5v5h5 M9 17v-3m3 3v-7m3 7v-5',
  wave:'M2 12h3l3-9 4 18 4-15 3 6h3',
  help:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M9 9a3 3 0 1 1 4.5 2.6Q12 12 12 14 M12 17v.1',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0 M12 11v5m0-9v.3',
  power:'M12 2v10 M6.2 5.2a9 9 0 1 0 11.6 0',
  folder:'M2 19V5q0-1 1-1h6l3 3h9q1 0 1 1v11q0 1-1 1H3q-1 0-1-1Z',
  play:'M6 4.7q0-1.6 1.5-.8L20 11.2q1.2.8 0 1.6L7.5 20.1Q6 21 6 19Z',
  down:'M6 9l6 6 6-6',up:'M6 15l6-6 6 6',
  download:'M4 16v4h16v-4M12 3v12m-5-5 5 5 5-5',
  upload:'M4 16v4h16v-4M12 15V3m-5 5 5-5 5 5',
  sliders:'M3 5h4m4 0h10M3 12h11m4 0h3M3 19h3m4 0h11 M11 5a2 2 0 1 1-4 0 2 2 0 1 1 4 0 M18 12a2 2 0 1 1-4 0 2 2 0 1 1 4 0M10 19a2 2 0 1 1-4 0 2 2 0 1 1 4 0',
  radio:'M9.8 12a2.2 2.2 0 1 1 4.4 0 2.2 2.2 0 1 1-4.4 0 M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10M4 4a11 11 0 0 0 0 16M20 4a11 11 0 0 1 0 16',
  layers:'M2 7l10-5 10 5-10 5Z M2 12l10 5 10-5 M2 17l10 5 10-5',
  activity:'M3 19h18M5 15v-3m5 3V7m5 8v-5m5 5V3',target:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M18 12a6 6 0 1 1-12 0 6 6 0 1 1 12 0 M13 12a1 1 0 1 1-2 0 1 1 0 1 1 2 0',
  plus:'M5 12h14M12 5v14',close:'M6 6l12 12M6 18 18 6',
  pen:'M4 16 16.5 3.5q1.5-1.5 3 0l1 1q1.5 1.5 0 3L8 20l-5 1z M14 6l4 4',
  trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15 M10 10v7m4-7v7',
  cube:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10',
  lines:'M3 10v4m4-9v14m5-17v20m5-15v10m4-7v4',
  monitor:'M7 21h10M12 17v4M3 3h18v14H3z M6 10h3l2-4 2 8 2-4h3',
  search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0 M16 16l5 5',
  stop:'M5 5h14v14H5Z',time:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 6v6l4 2'
};
const icon=k=>`<svg viewBox="0 0 24 24" fill="${k==='play'||k==='stop'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
document.querySelectorAll('i[data-icon]').forEach(i=>i.outerHTML=icon(i.dataset.icon));
const palette={EEG:['#7250ef','#eeeaff','wave'],IMU:['#039e95','#dcf7f3','cube'],EMG:['#ee8635','#fff1e2','lines'],Sensor:['#337ae7','#e8f1ff','radio']};
const color=s=>Object.hasOwn(palette,s.kind)?palette[s.kind]:palette.Sensor;
const tile=s=>`<span class="kind" style="color:${color(s)[0]};background:${color(s)[1]}">${icon(color(s)[2])}</span>`;
let cfg, busy=false, expanded=false, span=2, notifyTimeout, pollTimer;
const mode=()=>cfg.mode==='simulated', stress=()=>cfg.test==='stress';
const senders=()=>mode()?cfg.senders:cfg.real;
const modal=$('#modal');
function notify(msg){
  clearTimeout(notifyTimeout);
  $('#toast').textContent=msg; $('#toast').hidden=false;
  notifyTimeout=setTimeout(()=>$('#toast').hidden=true,5000);
}
async function api(url,body){
  const res=await fetch('/api/'+url,body===undefined?{}:{method:'POST',headers:{'X-Bench':'1','Content-Type':'application/json'},body:JSON.stringify(body)});
  if(!res.headers.get('Content-Type')?.includes('json'))throw Error('The local service did not respond.');
  const result=await res.json();
  if(!res.ok)throw Error(result.error||'The local service failed.');
  return result;
}
function dialog(title,html){
  modal.innerHTML=`<div class="cardhead"><h2>${esc(title)}</h2><button class="iconbtn" aria-label="Close" id="close">${icon('close')}</button></div>${html}<p role="alert" id="error"></p>`;
  $('#close').onclick=()=>modal.close();
  if(!modal.open)modal.showModal();
}
function confirmAction(title,text,label,action){
  dialog(title,`<p>${esc(text)}</p><div class="modalfoot"><button id="back">Back</button><button class="danger" id="ok">${label}</button></div>`);
  $('#back').onclick=()=>modal.close();
  $('#ok').onclick=()=>{modal.close();action()};
}
function editor(index=-1,found=null){
  const s=found||senders()[index]||{kind:'Sensor',name:'',rate:100,channels:1,offset_s:0,ppm:0};
  const fixed=!!found;
  const field=(text,key,props='type="number" step="any"',lock=false)=>`<label>${text}<input name="${key}" ${props} value="${esc(s[key])}" ${lock?'readonly':''}></label>`;
  dialog(index<0?'Add sender':'Edit sender',`<form id="edit">
    ${field(mode()?'Name':'Exact stream name','name','required maxlength="256"',fixed)}
    ${mode()?`<label>Signal type<select name="kind">${[...new Set([...Object.keys(palette),s.kind])].map(k=>`<option ${s.kind===k?'selected':''}>${esc(k)}</option>`).join('')}</select></label>`:field('Source ID (optional)','source_id','maxlength="512"',fixed)}
    <div class="pair">${field('Channels','channels','type=number required min=1 max=2048',fixed)}${field('Rate (Hz)','rate','type=number required min=0.1 step=any max=100000',fixed)}</div>
    ${mode()?`<div class="pair">${field('Start (s)','offset_s','type=number min=0 max=600 step=any required')}${field('Drift (ppm)','ppm','type=number min=-50000 max=50000 step=any required')}</div><p>Rate error in parts per million. Use 0 for normal timing. At +1,000 ppm the clock gains about 1 ms every second.</p>`:
    `${field('Pulse channel (optional)','trigger','type=number min=1')}<p>Enter the channel number that captures the shared pulses, starting at 1. The channel count and sampling rate must match the LSL source.</p>`}
    <div class="modalfoot"><button type="button" id="back">Cancel</button><button class="primary">${index<0?'Add':'Save changes'}</button></div></form>`);
  $('#back').onclick=()=>modal.close();
  $('#edit').onsubmit=e=>{
    e.preventDefault();
    let v=Object.fromEntries(new FormData(e.target));
    v.name=v.name.trim();
    if(!v.name||senders().some((a,i)=>i!==index&&v.name===a.name))return $('#error').textContent='Enter a unique sender name.';
    for(let k of ['rate','channels','offset_s','ppm','trigger'])v[k]=k==='trigger'&&!v[k]?null:Number(v[k]||0);
    if(v.trigger>v.channels)return $('#error').textContent='The pulse channel exceeds the channel count.';
    v.kind=v.kind||s.kind||'Sensor';
    if(index<0)senders().push(v);else senders()[index]=v;
    modal.close(); render();
  };
}
async function discover(){
  dialog('Scan network','<p>Scanning for fixed-rate numeric streams…</p>');
  const prev=$('#error');
  try{
    const list=await api('discover');
    if(!modal.open||prev!==$('#error'))return;
    dialog('Network senders',list.length?list.map((s,i)=>`<div class="item"><div><strong>${esc(s.name)}</strong><small>${number(s.channels)} ${s.channels===1?"channel":"channels"} · ${number(s.rate)} Hz · ${s.timed?'Timed probe · ':''}${esc(s.source_id||'No ID')}</small></div><button class="accent compact" data-found="${i}">Select</button></div>`).join(''):'<p>No fixed-rate numeric streams found. Start the senders and check your network and firewall.</p>');
    modal.querySelectorAll('[data-found]').forEach(b=>b.onclick=()=>editor(-1,list[b.dataset.found]));
  }catch(e){prev.textContent=e.message}
}
function rows(){
  const data=senders();
  const emg=data.filter(s=>s.kind==='EMG');
  const group=mode()&&emg.length>1&&emg.every(s=>s.channels===emg[0].channels&&s.rate===emg[0].rate&&s.ppm===emg[0].ppm);
  const iconButton=(key,title,i)=>`<button data-${key}="${i}" class="iconbtn ${key==='trash'?'danger':''}" title="${esc(title)}" aria-label="${esc(title)}">${icon(key)}</button>`;
  const tr=(s,i,sub=false)=>`<tr class="${sub?'sub':''}"><td><div class="inline">${tile(s)}${esc(s.name)}</div></td><td>${s.channels}</td><td>${number(s.rate)}</td>${mode()?`<td>${number(s.offset_s)}</td>`:`<td>${s.trigger??'—'}</td>`}<td>${iconButton('pen','Edit '+s.name,i)}${iconButton('trash','Remove '+s.name,i)}</td></tr>`;
  return data.map((s,i)=>{
    if(!group||s.kind!=='EMG')return tr(s,i);
    if(s!==emg[0])return '';
    const times=emg.map(s=>s.offset_s);
    return `<tr><td><div class="inline">${tile(s)}<button class="plain" id="expand" aria-expanded="${expanded}">EMG × ${emg.length} ${icon(expanded?'up':'down')}</button></div></td><td>${s.channels} each</td><td>${number(s.rate)}</td><td>${number(Math.min(...times))} – ${number(Math.max(...times))}</td><td><button class="iconbtn" id="group" title="Show or hide senders" aria-label="Show or hide senders">${icon('layers')}</button></td></tr>`+
      (expanded?emg.map(v=>tr(v,data.indexOf(v),true)).join(''):'');
  }).join('');
}
function renderSenders(){
  const n=senders().length;
  $('#senders').innerHTML=`<div class="cardhead"><h2>Senders <span class="count">${n}</span></h2><div class="inline">${!mode()?`<button class="compact" id="discover" ${n>=32?'disabled':''}>${icon('search')} Scan network</button>`:''}<button id="add" class="accent compact" ${n>=32?'disabled':''}>${icon('plus')} Add</button></div></div>`+
    (n?`<div class="tablewrap"><table class="senders"><thead><tr><th>Name</th><th>Channels</th><th>Rate (Hz)</th>${mode()?'<th>Start (s)</th>':'<th>Pulse channel</th>'}<th aria-label="Actions"></th></tr></thead><tbody>${rows()}</tbody></table></div>`:'<div class="empty"><p>Start your LSL senders, then scan the network or enter their names.</p></div>');
  // Keep the units alongside each value when rows stack on small screens.
  const table=$('table.senders');
  if(table){
    const labels=Array.from(table.tHead.rows[0].cells,cell=>cell.textContent);
    table.querySelectorAll('tbody tr').forEach(row=>{
      Array.from(row.cells).forEach((cell,j)=>cell.dataset.label=labels[j]);
    });
  }
  $('#add').onclick=()=>editor();
  if(!mode())$('#discover').onclick=discover;
  $('#senders').querySelectorAll('[data-pen]').forEach(b=>b.onclick=()=>editor(+b.dataset.pen));
  $('#senders').querySelectorAll('[data-trash]').forEach(b=>b.onclick=()=>confirmAction('Remove sender','Remove '+senders()[b.dataset.trash].name+' from this test?','Remove',()=>{senders().splice(+b.dataset.trash,1);render()}));
  if($('#expand'))$('#expand').onclick=$('#group').onclick=()=>{expanded=!expanded;renderSenders()};
}
function preview(){
  const canvas=$('#scope');
  if(!canvas||!canvas.clientWidth)return;
  const w=canvas.clientWidth,h=canvas.clientHeight, dpr=devicePixelRatio;
  canvas.width=w*dpr; canvas.height=h*dpr;
  const ctx=canvas.getContext('2d');ctx.scale(dpr,dpr);
  const groups=[...new Map(senders().slice().reverse().map(s=>[s.kind,s])).values()].reverse();
  groups.sort((a,b)=>a.offset_s-b.offset_s);
  const left=w<470?72:96,right=w-15,height=h-24,row=height/groups.length;
  const line=(x,y,x2,y2,c)=>{ctx.strokeStyle=c;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x2,y2);ctx.stroke()};
  const ticks=w<500?4:8;
  ctx.lineWidth=1;
  for(let i=0;i<=ticks*4;i++){
    const x=left+(right-left)*i/(ticks*4);
    line(x,3,x,height,i%4?'#f4f5fa':'#e9ebf3');
    if(i%4===0){
      ctx.font='11px Inter, sans-serif';ctx.fillStyle='#748098';ctx.textAlign='center';
      ctx.fillText(number(i*span/(ticks*4))+' s',x,h-3);
    }
  }
  groups.forEach((s,j)=>{
    const y=row*(j+.5),c=color(s)[0];
    ctx.fillStyle=c;ctx.font='620 13px Inter,sans-serif';ctx.textAlign='left';
    ctx.fillText(s.kind,1,y-2,left-10);ctx.font='11px Inter,sans-serif';ctx.fillStyle='#7b849c';
    ctx.fillText(number(s.rate)+' Hz',1,y+14,left-7);
    ctx.lineWidth=1;
    line(left,y,right,y,'#e7eaf3');
    if(j)line(left,y-row/2,right,y-row/2,'#f1f3f8');
    const rate=s.rate*(1+(s.ppm||0)/1e6), start=left+(right-left)*s.offset_s/span;
    if(start>right)return;
    const steps=Math.min(3000,Math.ceil(Math.min(cfg.duration,span-s.offset_s)*rate));
    ctx.beginPath();
    for(let i=0;i<=steps;i++){
      const t=steps===3000?i*Math.min(cfg.duration,span-s.offset_s)/steps:i/rate;
      const wave=f=>Math.sin(2*Math.PI*Math.min(f,.42*rate)*t);
      const value=s.kind==='EEG'?(18*wave(8)+6*wave(22)+4*wave(2.3))/28:
        s.kind==='IMU'?(wave(.7)+.12*wave(3.2))/1.12:
        s.kind==='EMG'?(.15+.85*wave(.7)**2)*(65*wave(78)+25*wave(123))/90:
        (wave(1.3)+.26*wave(4.5))/1.26;
      const x=start+(right-left)*t/span;
      if(x>right+.01)break;
      ctx.lineTo(x,y-value*row*.378);
    }
    ctx.lineJoin='round';ctx.lineWidth=s.kind==='EMG'?1.45:1.9;ctx.strokeStyle=c;ctx.stroke();
    ctx.fillStyle=c;ctx.beginPath();ctx.arc(start,y,3.2,0,Math.PI*2);ctx.fill();
  });
}
const observer=new ResizeObserver(preview);
function renderPreview(){
  observer.disconnect();
  const panel=$('#preview');
if(!senders().length)panel.innerHTML='<div class="empty"><p>No signals to display.</p></div>';
  else{
    panel.innerHTML=`<div class="cardhead"><h2>${icon('wave')}Signal preview</h2><select id="window" aria-label="Preview window">${[1,2,5,10,30,60,600].map(s=>`<option value="${s}" ${s===span?'selected':''}>${s} s window</option>`).join('')}</select></div><div class="scope"><canvas id="scope" role="img" aria-label="Planned waveform for the first channel of each sender type"></canvas></div>`;
    $('#scope').style.height=Math.max(parseInt(getComputedStyle($('#scope')).height),new Set(senders().map(s=>s.kind)).size*49+24)+'px';
    $('#window').onchange=e=>{span=+e.target.value;preview()};
    observer.observe($('#scope'));document.fonts.ready.then(preview);
  }
}
let lessons, defaults, inputError;
function parseRange(text, kind) {
  const values=[];
  for(const entry of text.trim().split(/[\s,;]+/)){
    const parts=entry.split(':');
    if(parts.some(x=>!x))throw Error('Enter a value for '+kind+'.');
    const [start,end,step]=parts.map(Number);
    if(parts.length===1)values.push(start);
    else if(parts.length===3&&step>0&&end>=start&&(end-start)/step<64){
      for(let i=0;i<=Math.floor((end-start)/step+1e-10);i++)values.push(+((start+i*step).toFixed(8)));
    }else throw Error('Use start:end:step for '+kind+'.');
  }
  if(values.length>64||values.some(v=>!Number.isFinite(v)||v<0||(!v&&kind!=='processing time')||
      kind==='channels'&&!Number.isInteger(v)))throw Error('Check the values for '+kind+'.');
  return [...new Set(values)].sort((a,b)=>a-b);
}
function showTargets(){
  const l=cfg.limits, fresh=l.freshness;
  const target=n=>Number.isFinite(n)?number(n)+' ms':'—';
  const result=$('#workMode').value==='read'?'':' · result '+target(l.result_ms);
  const rule=fresh?'newest peak':cfg.strict_timing?'peak':'p95';
  $('#editTargets').textContent=`Edit targets · ${rule} · read ${target(l.age_ms)}${result}`;
  $('#timingRule').value=fresh?'fresh':'all';
  $('#ruleHint').textContent=fresh?
    'Check the last sample of every read and every completed result. Both early and late times count.':
    'Check all samples at read and all completed results. The default compares the 95th percentile (p95) with each target.';
  $('#strict').parentElement.lastChild.textContent=fresh?'Use peaks for other delays too':'Fail if even one delay exceeds its limit';
}
$('#editTargets').onclick=()=>{
  $('#advanced').open=$('#criteria').open=true;
  $('#timingRule').focus();
  $('#criteria').scrollIntoView({block:'center'});
};
$('#timingRule').onchange=e=>{cfg.limits.freshness=e.target.value==='fresh';showTargets()};
function preset(freshness,age_ms,result_ms){
  Object.assign(cfg.limits,{freshness,age_ms,result_ms});
  for(const field of $('#limits').querySelectorAll('input'))field.value=cfg.limits[field.dataset.limit];
  showTargets();
}
$('#freshPreset').onclick=()=>preset(true,250,500);
$('#benchPreset').onclick=()=>preset(false,15,25);
function updatePlan(){
  showTargets();
  const p=cfg.processing, method=$('#workMode').value, windowed=method==='window', read=method==='read';
  const byTime=windowed&&!p.window_samples;
  $('#workFields').hidden=read;
  $('#historyField').hidden=!windowed;
  $('#batchField').hidden=method!=='chunk'||!cfg.recovery.enabled;
  $('#delayField').hidden=$('#rangeHint').hidden=read;
  $('#costName').textContent=windowed?'Time per update (ms)':'Time per chunk (ms)';
  $('#workSize').textContent=byTime?'Window (seconds)':'Window (samples)';
  $('#workStep').textContent=byTime?'Update every (ms)':windowed?'New samples per update':'Samples per chunk';
  inputError='';
  try{
    if(stress()){
      cfg.sweep.channels=parseRange($('#channels').value,'channels');
      cfg.sweep.rates=parseRange($('#rates').value,'sampling rates');
    }
    const times=read?[0]:parseRange($('#delay').value,'processing time');
    if(times.at(-1)>1000)throw Error('Processing time cannot exceed 1,000 ms.');
    if(method==='chunk'&&!times[0])throw Error('Choose a positive time per chunk or Receive only.');
    p.delay_ms=times[0];
    if(times.length>1)cfg.sweep.processing_ms=times;
    else delete cfg.sweep.processing_ms;
    if(windowed&&!(p.window_ms||p.window_samples))throw Error('Enter the length of the window.');
    if(byTime&&(!(p.step_ms>0)||p.step_ms>p.window_ms))throw Error('Choose an update interval within the window.');
    if(windowed&&byTime&&p.window_ms>1000*cfg.duration)throw Error('Increase the test duration to fit one full window.');
    const n=(stress()?cfg.sweep.channels.length*cfg.sweep.rates.length:1)*times.length;
    const runs=n*cfg.repeats;
    if(runs>256||(!stress()&&senders().length*runs>320))throw Error('Choose fewer settings or repeats.');
    const extra=stress()?0:Math.max(0,...senders().map(s=>s.offset_s));
    $('#combinations').textContent=n+(n===1?' setting':' settings');
    $('#summary').textContent=runs+(runs===1?' run':' runs')+' · '+number((cfg.duration+extra)*runs)+' s of recording';
    $('#estimate').textContent=cfg.recovery.enabled?'Failed settings run again.':'Each run uses the original settings.';
    const scope=stress()?'one sender':'each sender';
    $('#loadHint').textContent=read?'Measure delivery only. No calculation runs.':windowed?
      (byTime?`Every ${p.step_ms} ms, process the last ${number(p.window_ms/1000)} s from ${scope}.`:
        `Process the latest ${p.window_samples} samples after every ${p.block_samples} new samples.`):
      `Process each group of ${p.block_samples} samples in order.`;
    $('#rangeHint').textContent=read?'':times.length>1?`Each of the ${times.length} times runs separately.`:
      'Simulated work per sender. Try one time or a list like 1 5 10.';
  }catch(e){inputError=e.message; $('#summary').textContent='Check your settings';$('#estimate').textContent='';$('#combinations').textContent=''}
  const injected=mode()&&(Object.values(cfg.simulation).some(Boolean)||(stress()?cfg.sweep.ppm:cfg.senders.some(s=>s.ppm)));
  const message=inputError||(injected?'A simulated fault is active. Restore defaults for a normal run.':'');
  $('#warning').textContent=message;
  $('#warning').hidden=!message;
}
function processingControls(){
  const p=cfg.processing, kind=$('#workMode');
  kind.value=(p.window_ms||p.window_samples)?'window':p.delay_ms?'chunk':'read';
  $('#windowSize').value=p.window_samples||(p.window_ms||1000)/1000;
  $('#block').value=p.window_ms?p.step_ms:p.block_samples;
  $('#delay').value=(cfg.sweep.processing_ms||[p.delay_ms]).join(' ');
  kind.onchange=()=>{
    delete cfg.sweep.processing_ms;
    delete p.step_ms;delete p.window_ms;
    Object.assign(p,{window_samples:0,block_samples:1,delay_ms:0});
    if(kind.value==='window')Object.assign(p,{window_ms:1000,step_ms:50,delay_ms:1});
    if(kind.value==='chunk')Object.assign(p,{block_samples:10,delay_ms:3});
    processingControls();updatePlan();
  };
  const time=!!p.window_ms;
  $('#windowSize').oninput=e=>{
    p[time?'window_ms':'window_samples']=e.target.valueAsNumber*(time?1000:1);updatePlan();
  };
  $('#block').oninput=e=>{p[time?'step_ms':'block_samples']=e.target.valueAsNumber;updatePlan()};
}
function render(){
  document.querySelectorAll('[data-mode],[data-test]').forEach(b=>{
    const active=b.dataset.mode===cfg.mode||b.dataset.test===cfg.test;
    b.classList.toggle('active',active);b.setAttribute('aria-pressed',active);
  });
  $('[data-test=stress]').disabled=!mode();
  $('#ranges').hidden=!stress();
  $('#senders').hidden=stress();
  $('#previewPanel').hidden=stress()||!mode();
  $('#skewField').hidden=stress();
  $('#sweepField').hidden=!stress();
  $('#faults').hidden=$('#pushField').hidden=!mode();
  $('#channels').value=cfg.sweep.channels.join(' ');
  $('#rates').value=cfg.sweep.rates.join(' ');
  $('#channels').oninput=$('#rates').oninput=$('#delay').oninput=updatePlan;
  $('#label').value=cfg.label||'';
  $('#label').oninput=e=>cfg.label=e.target.value;
  for(const [id,obj,key] of [
    ['duration',cfg,'duration'],['repeats',cfg,'repeats'],['push',cfg,'push_samples'],
    ['timeout',cfg.processing,'pull_timeout_ms'],['pullSize',cfg.processing,'pull_max_samples'],
    ['link',cfg.simulation,'link_ms'],['jitter',cfg.simulation,'jitter_periods'],
    ['skew',cfg.simulation,'skew_ms'],['drop',cfg.simulation,'gap_ms'],['sweepPpm',cfg.sweep,'ppm'],
    ['batch',cfg.recovery,'batch_samples'],['cpu',cfg.recovery,'cpu_percent']]){
    const field=$('#'+id);field.value=obj[key];
    field.oninput=()=>{obj[key]=field.valueAsNumber;updatePlan()};
  }
  $('#retry').checked=cfg.recovery.enabled;
  $('#retry').onchange=e=>{cfg.recovery.enabled=e.target.checked;updatePlan()};
  $('#strict').checked=cfg.strict_timing;
  $('#strict').onchange=e=>{cfg.strict_timing=e.target.checked;showTargets()};
  const labels={latency_ms:'Send to read (ms)',age_ms:'Record to read (ms)',result_ms:'Record to result (ms)',drift_ms:'Accumulated drift (ms)',drift_ppm:'Sampling rate error (ppm)',sync_ms:'Gap between signals (ms)',timestamp_ms:'Time stamp error (ms)'};
  $('#limits').innerHTML=Object.entries(labels).filter(([k])=>!(k==='sync_ms'&&stress()||k==='timestamp_ms'&&!mode())).map(([k,label])=>`<label>${label}<input type="number" step="any" min="0" data-limit="${k}" value="${cfg.limits[k]}"></label>`).join('');
  $('#limits').querySelectorAll('input').forEach(el=>el.oninput=()=>{cfg.limits[el.dataset.limit]=el.valueAsNumber;showTargets()});
  processingControls();
  observer.disconnect();
  if(!stress()){
    renderSenders();
    if(mode())renderPreview();
  }
  updatePlan();
}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{
  cfg.mode=b.dataset.mode;
  if(!mode())cfg.test='sync';
  render();
});
document.querySelectorAll('[data-test]').forEach(b=>b.onclick=()=>{
  if(cfg.test!==b.dataset.test&&Object.values(lessons).some(v=>v.title===cfg.label))cfg.label='';
  cfg.test=b.dataset.test;
  if(stress())cfg.simulation.skew_ms=0;
  render();
});
function loadProfile(profile){
  cfg={...structuredClone(profile),real:cfg.real};
  $('#advanced').open=false;
  expanded=false;
  render();
}
$('#defaults').onclick=()=>loadProfile({...defaults,test:cfg.test,mode:cfg.mode});
$('#lesson').onchange=()=>$('#question').textContent=lessons[$('#lesson').value].description;
$('#applyLesson').onclick=()=>loadProfile(lessons[$('#lesson').value].config);
$('#explain').onclick=$('#guide').onclick=()=>dialog('How timing works',$('#timing').innerHTML);
const states={recovered:'Passed after changes',pass:'Passed',fail:'Failed',unknown:'Inconclusive',cancelled:'Canceled'};
function links(id,download=false){
  const base='/runs/'+id+'/';
  return `<div class="inline"><a class="btn compact accent" href="${base}report.html" target="_blank" rel="noopener">${icon('file')}View report</a>${download?['report.html','metrics.csv','metrics.json','config.json'].map((f,i)=>`<a class="btn compact" href="${base+f}?download">${['HTML','CSV','JSON','Config'][i]}</a>`).join(''):''}</div>`;
}
async function reports(){
  const list=await api('reports');
  $('#list').innerHTML=list.length?`<div class="reportline reporttools">
    <label class="inline"><input id="all" type="checkbox" checked>Select all</label>
    <div class="inline"><a id="openbrief" class="btn primary" target="_blank" rel="noopener">${icon('file')}One-page summary</a>
    <a id="getbrief" class="btn">${icon('download')}Summary HTML</a></div>
    </div>`+list.map(r=>`<div class="reportline">
    <input type="checkbox" class="choose" value="${esc(r.id)}" aria-label="Select ${esc(r.id)}" checked>
    <div><strong>${r.label?esc(r.label)+' · ':''}${r.test==='stress'?'Stress test':'Synchronization'} · ${r.mode==='real'?'Live LSL':'Simulated'}</strong>
    <small>${new Date(r.created).toLocaleString('en-US')} · ${esc(r.completed)}/${esc(r.planned)} baseline trials${r.retests?' · '+esc(r.retests)+' retests':''}</small></div>
    <span class="pill ${esc(r.status)}">${states[r.status]}</span>${links(r.id,true)}</div>`).join('') :
    `<div class="empty">${icon('file')}<h2>No reports yet</h2><p>Start a test on the bench to generate your first report.</p></div>`;
  if(!list.length)return;
  const boxes=[...document.querySelectorAll('.choose')];
  function selection(){
    const ids=boxes.filter(b=>b.checked).map(b=>b.value).reverse();
    $('#all').checked=ids.length===list.length;
    $('#all').indeterminate=ids.length>0&&ids.length!==list.length;
    const url='/summary.html?'+ids.map(id=>'id='+encodeURIComponent(id)).join('&');
    for(const a of [$('#openbrief'),$('#getbrief')]){
      a.classList.toggle('locked',!ids.length);
      if(ids.length)a.href=url+(a.id==='getbrief'?'&download=1':'');
      else a.removeAttribute('href');
    }
  }
  $('#all').onchange=e=>{boxes.forEach(b=>b.checked=e.target.checked);selection()};
  boxes.forEach(b=>b.onchange=selection);
  selection();
}
function page(report){
  $('#workspace').hidden=report;$('#reports').hidden=!report;
  $('#history').classList.toggle('selected',report); $('#home').classList.toggle('selected',!report);
  if(report)reports().catch(e=>notify(e.message));
}
$('#history').onclick=()=>page(true);$('#home').onclick=$('#new').onclick=()=>page(false);
function stage(s){
  clearTimeout(pollTimer);
  busy=['running','stopping'].includes(s.phase);
  $('#layout').inert=busy;$('#manage').disabled=busy;
  $('#start').disabled=s.phase==='stopping';
  $('#start').innerHTML=busy?icon('stop')+'Stop test':icon('play')+'Start test';
  const p=$('#progress');p.hidden=s.phase==='idle';
  if(busy){
    p.innerHTML=`<div class="state">${icon('time')} ${esc(s.message)}<div class="inline">${Math.floor(s.progress*100)}%</div></div><div class="meter"><div style="width:${s.progress*100}%"></div></div>`;
    pollTimer=setTimeout(poll,400);
  }else if(s.phase!=='idle'){
    p.innerHTML=`<div class="state">${s.phase==='error'?esc(s.message):`<span class="pill ${s.status}">${states[s.status]}</span>Last test · Receivers closed ${links(s.id)}`}<button class="iconbtn" aria-label="Dismiss" id="dismiss">${icon('close')}</button></div>`;
    $('#dismiss').onclick=()=>p.hidden=true;
    if(!$('#reports').hidden)reports().catch(e=>notify(e.message));
  }
}
async function poll(){
  try{stage(await api('state'))}
  catch{notify('Local connection lost. Retrying…');pollTimer=setTimeout(poll,2000)}
}
function check(){
  updatePlan();
  if(inputError)throw Error(inputError);
}
$('#start').onclick=async()=>{
  try{
    if(!busy)check();$('#start').disabled=true;
    stage(await api(busy?'stop':'run',busy?{}:cfg));
  }catch(e){$('#start').disabled=false;notify(e.message)}
};
$('#manage').onclick=()=>$('#menu').hidden=!$('#menu').hidden;
document.addEventListener('click',e=>{if(!e.target.closest('#manage'))$('#menu').hidden=true});
$('#save').onclick=async()=>{
  try{
    check();
    const clean=await api('validate',cfg);
    const url=URL.createObjectURL(new Blob([JSON.stringify(clean,null,2)],{type:'application/json'}));
    const a=document.createElement('a');a.href=url;a.download='config.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
  }catch(e){notify(e.message)}
};
$('#load').onclick=()=>$('#upload').click();
$('#upload').onchange=async e=>{
  const file=e.target.files[0];if(!file)return;
  try{
    if(file.size>131072)throw Error('JSON files must be 128 KiB or smaller.');
    cfg=await api('validate',JSON.parse(await file.text()));render();notify('Configuration loaded.');
  }catch(e){notify('Invalid configuration. '+e.message)}
  e.target.value='';
};
$('#exit').onclick=()=>confirmAction('Quit LSL Bench','Any active test will stop. External senders will keep streaming.','Quit',async()=>{
  clearTimeout(pollTimer);
  try{await api('exit',{});document.body.innerHTML='<div class="empty"><h2>Application closed</h2><p>You can close this tab now.</p></div>'}
  catch(e){notify(e.message)}
});
(async()=>{
  try{
    [cfg,lessons,defaults]=await Promise.all([api('config'),api('lessons'),api('defaults')]);
    $('#lesson').innerHTML=Object.entries(lessons).map(([k,v])=>`<option value="${esc(k)}">${esc(v.title)}</option>`).join('');
    const match=Object.keys(lessons).find(k=>lessons[k].title===cfg.label);
    if(match)$('#lesson').value=match;
    $('#lesson').onchange();render();await poll();
  }
  catch(e){notify(e.message)}
})();
