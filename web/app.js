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
    ${mode()?`<div class="pair">${field('Start (s)','offset_s','type=number min=0 max=600 step=any required')}${field('Drift (ppm)','ppm','type=number min=-50000 max=50000 step=any required')}</div><p>Use 0 ppm for the baseline. Positive values increase the sampling rate.</p>`:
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
  const tr=(s,i,sub=false)=>`<tr class="${sub?'sub':''}"><td><div class="inline">${tile(s)}${esc(s.name)}</div></td><td>${s.channels}</td><td>${number(s.rate)}</td>${mode()?`<td>${number(s.offset_s)}</td><td>${number(s.ppm)}</td>`:`<td>${s.trigger??'—'}</td>`}<td>${iconButton('pen','Edit '+s.name,i)}${iconButton('trash','Remove '+s.name,i)}</td></tr>`;
  return data.map((s,i)=>{
    if(!group||s.kind!=='EMG')return tr(s,i);
    if(s!==emg[0])return '';
    const times=emg.map(s=>s.offset_s);
    return `<tr><td><div class="inline">${tile(s)}<button class="plain" id="expand" aria-expanded="${expanded}">EMG × ${emg.length} ${icon(expanded?'up':'down')}</button></div></td><td>${s.channels} each</td><td>${number(s.rate)}</td><td>${number(Math.min(...times))} – ${number(Math.max(...times))}</td><td>${number(s.ppm)}</td><td><button class="iconbtn" id="group" title="Show or hide senders" aria-label="Show or hide senders">${icon('layers')}</button></td></tr>`+
      (expanded?emg.map(v=>tr(v,data.indexOf(v),true)).join(''):'');
  }).join('');
}
function renderSenders(){
  const n=senders().length;
  $('#senders').innerHTML=`<div class="cardhead"><h2>Senders <span class="count">${n}</span></h2><div class="inline">${!mode()?`<button class="compact" id="discover" ${n>=32?'disabled':''}>${icon('search')} Scan network</button>`:''}<button id="add" class="accent compact" ${n>=32?'disabled':''}>${icon('plus')} Add</button></div></div>`+
    (n?`<div class="tablewrap"><table class="senders"><thead><tr><th>Name</th><th>Channels</th><th>Rate (Hz)</th>${mode()?'<th>Start (s)</th><th>Drift (ppm)</th>':'<th>Pulse channel</th>'}<th aria-label="Actions"></th></tr></thead><tbody>${rows()}</tbody></table></div>`:'<div class="empty"><p>Add a sender to start the test.</p></div>');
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
  if(!mode()){
    panel.innerHTML=`<div class="empty">${icon('radio')}<h2>Local network acquisition</h2><p>Start your LSL senders and scan the network. To verify physical synchronization, select the channel that records shared pulses on each source.</p></div>`;
  }else if(!senders().length)panel.innerHTML='<div class="empty"><p>No signals to display.</p></div>';
  else{
    panel.innerHTML=`<div class="cardhead"><h2>${icon('wave')}Signal preview</h2><select id="window" aria-label="Preview window">${[1,2,5,10,30,60,600].map(s=>`<option value="${s}" ${s===span?'selected':''}>${s} s window</option>`).join('')}</select></div><div class="scope"><canvas id="scope" role="img" aria-label="Planned waveform for the first channel of each sender type"></canvas></div>`;
    $('#scope').style.height=Math.max(parseInt(getComputedStyle($('#scope')).height),new Set(senders().map(s=>s.kind)).size*49+24)+'px';
    $('#window').onchange=e=>{span=+e.target.value;preview()};
    observer.observe($('#scope'));document.fonts.ready.then(preview);
  }
  $('#note').textContent=mode()?'The preview scales each signal separately and shows one channel per type. Simulated senders run locally and stop after each trial.':'The application closes its local receivers after each trial. External senders keep running.';
}
function renderGrid(){
  observer.disconnect();
  $('#preview').innerHTML=`<div class="cardhead"><h2>${icon('activity')}Load ranges</h2></div>
    <div class="gridform"><p>Enter space-separated values or a range in <b>start:end:step</b> format. Use a decimal point for fractional rates.</p>
    <div class="pair"><label>Channels<input id="channels" value="${cfg.sweep.channels.join(' ')}"></label><label>Rates (Hz)<input id="rates" value="${cfg.sweep.rates.join(' ')}"></label></div>
    <p>Each trial uses one EEG sender. All repetitions of a combination run before the next load starts.</p></div>`;
  $('#channels').oninput=$('#rates').oninput=updateGrid;
  $('#note').textContent='Only tested combinations that pass every repetition count toward capacity. Payload excludes the two control fields per sample.';
  updateGrid();
}
function parseGrid(text,integral){
  const values=[];
  for(const item of text.trim().split(/[\s,;]+/)){
    const parts=item.split(':').map(Number);
    const [start,end,step]=parts;
    if(parts.length===1)values.push(start);
    else if(parts.length===3&&step>0&&end>=start&&(end-start)/step<64){
      for(let i=0;i<=Math.floor((end-start)/step+1e-10);i++)values.push(+((start+i*step).toFixed(8)));
    }else throw Error('Check the range and step size.');
  }
  if(values.length>64||values.some(v=>!Number.isFinite(v)||v<=0||integral&&!Number.isInteger(v)))throw Error('Use up to 64 positive values. Channel counts must be integers.');
  return [...new Set(values)].sort((a,b)=>a-b);
}
let gridError='';
function updateGrid(){
  try{
    const c=parseGrid($('#channels').value,true),r=parseGrid($('#rates').value,false);
    if(c.length*r.length*cfg.repeats>256)throw Error('Reduce the sweep to 256 trials or fewer.');
    gridError='';cfg.sweep={...cfg.sweep,channels:c,rates:r};
    $('#senders').innerHTML=`<div class="cardhead"><h2>Load matrix <span class="count">${c.length*r.length}</span></h2><p class="hint">Values per second</p></div>
    <div class="tablewrap"><table><thead><tr><th>Channels</th>${r.map(v=>`<th style="text-align:center">${number(v)} Hz</th>`).join('')}</tr></thead>
    <tbody>${c.map(v=>`<tr><td>${v}</td>${r.map(f=>`<td class="gridtd">${number(v*f)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }catch(e){gridError=e.message; $('#senders').innerHTML=`<p class="empty">${esc(gridError)}</p>`}
  summary();
}
function workMode(){
  const p=cfg.processing;
  return p.window_ms||p.window_samples?'window':p.delay_ms?'chunk':'read';
}
// Illustrate the analysis history separately from measured and preview signals.
$('#windowWave').setAttribute('d', Array.from({length:641},(_,i)=>{
  const y=24+9*Math.sin(i*.18)+5*Math.sin(i*.39)+3*Math.sin(i*.026)+2*Math.cos(i*.77);
  return (i?'L':'M')+i+' '+y.toFixed(1);
}).join(' '));
function loopInfo(){
  const p=cfg.processing,kind=$('#workMode').value;
  const rate=stress()?Math.max(...cfg.sweep.rates):senders()[0]?.rate;
  const step=p.window_ms?p.step_ms:p.block_samples*1000/rate;
  const history=p.window_ms||p.window_samples*1000/rate;
  if(kind==='window' && step>0 && history>0){
    $('#windowDiagram').style.setProperty('--chunk',Math.min(100,100*step/history)+'%');
  }
  const status=$('#loopStatus');
  const over=kind!=='read'&&p.delay_ms>=step;
  status.textContent=kind==='read'?'Receiver only':over?'Work may fall behind':kind==='window'?'Sliding window':'In order';
  status.classList.toggle('warn',over);
  $('#loadHint').textContent=kind==='read'?'Measure delivery with processing off.':
    kind==='chunk'?'Each job processes a complete chunk in arrival order.':
    (Number.isFinite(rate)&&rate?`At ${number(rate)} Hz, use the latest ${Math.max(1,Math.round(history*rate/1000))} samples. Update after ${Math.max(1,Math.round(step*rate/1000))} new samples.`:
      'Add a sender to see how many samples fit in the window.');
}
function workControls(){
  const p=cfg.processing;
  const modeField=$('#workMode');
  modeField.value=workMode();
  const configure=()=>{
    const kind=modeField.value, online=kind==='window',samples=online&&!p.window_ms;
    $('#workFields').hidden=kind==='read';
    $('#historyField').hidden=$('#windowDiagram').hidden=!online;
    $('#workCost').textContent=online?'Time per update (ms)':'Time per chunk (ms)';
    $('#workSize').textContent=samples?'History (samples)':'Window (seconds)';
    $('#workStep').textContent=online?(samples?'New samples per update':'New chunk every (ms)'):'Samples per chunk';
    $('#windowSize').value=samples?p.window_samples:(p.window_ms||1000)/1000;
    $('#block').value=p.window_ms?p.step_ms:p.block_samples;
    $('#delay').value=p.delay_ms;
    $('#windowSize').oninput=e=>{
      if(samples)p.window_samples=e.target.valueAsNumber;
      else p.window_ms=e.target.valueAsNumber*1000;
      loopInfo();
    };
    $('#block').oninput=e=>{p[online&&!samples?'step_ms':'block_samples']=e.target.valueAsNumber;loopInfo()};
    $('#delay').oninput=e=>{p.delay_ms=e.target.valueAsNumber;loopInfo()};
    recoveryInfo();loopInfo();
  };
  modeField.onchange=()=>{
    const kind=modeField.value;
    delete p.step_ms;delete p.window_ms;
    p.window_samples=0;p.block_samples=1;
    if(kind==='window'){p.window_ms=1000;p.step_ms=50;p.delay_ms=1}
    if(kind==='chunk'){p.block_samples=10;p.delay_ms=3}
    if(kind==='read')p.delay_ms=0;
    configure();
  };
  configure();
}
let lessons={};
function showQuestion(){
  const item=lessons[$('#lesson').value];
  $('#question').textContent=item?.description||'';
}
$('#lesson').onchange=showQuestion;
$('#applyLesson').onclick=()=>{
  const item=lessons[$('#lesson').value];
  cfg={...structuredClone(item.config),real:cfg.real};
  $('#advanced').open=false;
  $('#faults').open=Object.values(cfg.simulation).some(Boolean);
  render();notify('Example loaded. Select Start test to measure it.');
};
function configureRecovery(){
  $('#learn').hidden=$('#faults').hidden=!mode();
  $('#skewField').hidden=stress();
  const r=cfg.recovery;
  $('#retry').checked=r.enabled;
  $('#retry').onchange=e=>{r.enabled=e.target.checked;recoveryInfo();summary()};
  for(const [id,obj,key] of [['link',cfg.simulation,'link_ms'],['jitter',cfg.simulation,'jitter_periods'],
    ['skew',cfg.simulation,'skew_ms'],['drop',cfg.simulation,'gap_ms'],['batch',r,'batch_samples'],['cpu',r,'cpu_percent']]){
    const field=$('#'+id);field.value=obj[key];
    field.oninput=()=>{obj[key]=field.valueAsNumber};
  }
  recoveryInfo();
}
function recoveryInfo(){
  const enabled=cfg.recovery.enabled;
  $('#batchHint').hidden=$('#batchField').hidden=!enabled||$('#workMode').value!=='chunk';
  $('#retryHint').hidden=mode()||!enabled;
  $('#retryHint').textContent='Keep the senders running for the repeat.';
}
function configureLoop(){
  workControls();
  $('#pushField').hidden=!mode();
  $('#sweepField').hidden=!stress();
  for(const [id,obj,key] of [['push',cfg,'push_samples'],['timeout',cfg.processing,'pull_timeout_ms'],['pullSize',cfg.processing,'pull_max_samples'] ]){
    const field=$('#'+id);field.value=obj[key];
    field.oninput=()=>{obj[key]=field.valueAsNumber;loopInfo();recoveryInfo()};
  }
  $('#sweepPpm').value=cfg.sweep.ppm;
  $('#sweepPpm').oninput=e=>{cfg.sweep.ppm=e.target.valueAsNumber;loopInfo()};
  $('#strict').checked=cfg.strict_timing;
  $('#strict').onchange=e=>{cfg.strict_timing=e.target.checked;render()};
  loopInfo();
}
function summary(){
  loopInfo();
  const data=senders(), n=cfg.sweep.channels.length*cfg.sweep.rates.length;
  const total=data.reduce((sum,s)=>sum+s.channels*s.rate,0);
  const items=stress()?{'Combinations':n,'Trials':n*cfg.repeats,'Peak load':number(Math.max(...cfg.sweep.rates)*Math.max(...cfg.sweep.channels))+' val/s'}:
    {'Senders':data.length,'Channels':data.reduce((sum,s)=>sum+s.channels,0),'Payload':number(total)+' val/s'};
  items[cfg.recovery.enabled?'Baseline duration':'Capture time']=number((cfg.duration+(stress()?0:Math.max(0,...data.map(s=>s.offset_s))))*cfg.repeats*(stress()?n:1))+' s';
  delete items['Payload'];delete items['Peak load'];
  $('#summary').innerHTML=Object.entries(items).map(([k,v])=>`<p>${k}<strong>${v}</strong></p>`).join('');
}
function render(){
  document.querySelectorAll('[data-mode],[data-test]').forEach(b=>{
    const active=b.dataset.mode===cfg.mode||b.dataset.test===cfg.test;
    b.classList.toggle('active',active);b.setAttribute('aria-pressed',active);
  });
  $('[data-test=stress]').disabled=!mode();
  for(let k of ['duration','repeats']){
    const el=$('#'+k);el.value=cfg[k];
    el.oninput=()=>{cfg[k]=el.valueAsNumber||0;if(stress())updateGrid();else{summary();preview()}};
  }
  $('#label').value=cfg.label||'';
  $('#label').oninput=e=>cfg.label=e.target.value;
  configureRecovery();
  configureLoop();
  const grade=cfg.strict_timing?'max':'p95';
  const labels={drift_ppm:'Absolute drift (ppm)',drift_ms:'Peak drift (ms)',latency_ms:'Transport '+grade+' (ms)',age_ms:'Read age '+grade+' (ms)',result_ms:'Result age '+grade+' (ms)',sync_ms:'Sync error (ms)',timestamp_ms:'Stamp error '+grade+' (ms)'};
  $('#limits').innerHTML=Object.entries(labels).filter(([k])=>!(k==='sync_ms'&&stress()||k==='timestamp_ms'&&!mode())).map(([k,label])=>`<label>${label}<input type="number" step="any" min="0" max="1000000" data-limit="${k}" value="${cfg.limits[k]}"></label>`).join('')+'<p class="hint">Limits are inclusive. Transport requires send times. Result age applies when processing is on.</p>';
  $('#limits').querySelectorAll('input').forEach(el=>el.oninput=()=>cfg.limits[el.dataset.limit]=Number.isNaN(el.valueAsNumber)?null:el.valueAsNumber);
  $('#senders').hidden=stress();
  if(stress())renderGrid();else{renderPreview();renderSenders();summary()}
}
document.querySelectorAll('[data-mode]').forEach(b=>b.onclick=()=>{cfg.mode=b.dataset.mode;if(!mode())cfg.test='sync';render()});
document.querySelectorAll('[data-test]').forEach(b=>b.onclick=()=>{cfg.test=b.dataset.test;if(stress())cfg.simulation.skew_ms=0; render()});
const states={recovered:'Recovered',pass:'Passed',fail:'Failed',unknown:'Inconclusive',cancelled:'Canceled'};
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
  if(stress()&&gridError)throw Error(gridError);
  if($('#workMode').value==='window'&&!(cfg.processing.window_samples||cfg.processing.window_ms))throw Error('Choose a window duration.');
  if($('#workMode').value==='chunk'&&!(cfg.processing.delay_ms>0))throw Error('Enter processing time above 0 or choose Receive only.');
}
$('#start').onclick=async()=>{
  try{
    check();$('#start').disabled=true;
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
$('#guide').onclick=()=>dialog('Bench guide',`
  <h3>Simulated test</h3><p>The default setup runs 13 senders on this computer. The preview illustrates the planned signals. Compare sent and received values in the report. Use the pencil icon to inject drift in ppm. Expand EMG to edit individual sources.</p>
  <h3>Guided simulation</h3><p>Choose a question and load its settings. Each example isolates one timing problem. Start with the consumer example to see a direct pass, a recoverable load and overload.</p>
  <h3>Reconstruction</h3><p>Each failed setting gets a new acquisition with all repeats. Look for Direct, Recovered or Outside in the report. Review means there is too little evidence. An exact signal can still miss a deadline. Skipped updates never count as a successful repair.</p>
  <h3>Stress test</h3><p>Set the ranges and pass criteria. Start with short trials, then repeat longer tests at the loads you need. Capture time excludes setup and analysis.</p>
  <h3>Processing</h3><p>Choose the window length, the interval between chunks and the time your algorithm needs per update. At 500 Hz, a 1 s window gets 25 new samples every 50 ms. The diagram highlights those new samples. The processing time simulates elapsed work on a shared worker.</p>
  <p>Choose <b>Process every chunk in order</b> to track backlog, or <b>Receive only</b> to isolate delivery. Advanced settings control LSL reads and writes independently.</p>
  <h3>Live LSL streams</h3><p>Use fixed-rate LSL sources. Sample age covers the time from acquisition to reading, including buffering and network delay. Measuring transport alone requires send times. To verify physical synchronization, record the same pulses on all sources.</p>
  <h3>Stopping and quitting</h3><p>Stopping a test discards the current trial and keeps completed trials. Closing the tab leaves the local service running. Use the power button to release resources and quit.</p>`);
$('#exit').onclick=()=>confirmAction('Quit LSL Bench','Any active test will stop. External senders will keep streaming.','Quit',async()=>{
  clearTimeout(pollTimer);
  try{await api('exit',{});document.body.innerHTML='<div class="empty"><h2>Application closed</h2><p>You can close this tab now.</p></div>'}
  catch(e){notify(e.message)}
});
(async()=>{
  try{
    [cfg,lessons]=await Promise.all([api('config'),api('lessons')]);
    $('#lesson').innerHTML=Object.entries(lessons).map(([k,v])=>`<option value="${esc(k)}">${esc(v.title)}</option>`).join('');
    const match=Object.keys(lessons).find(k=>lessons[k].title===cfg.label);
    if(match)$('#lesson').value=match;
    showQuestion();render();await poll();
  }
  catch(e){notify(e.message)}
})();
