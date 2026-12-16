'use strict';
const $=s=>document.querySelector(s);
const esc=value=>String(value??'').replace(/[<>"'&]/g,k=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[k]));
const number=n=>n.toLocaleString('en-US',{maximumFractionDigits:4});
const paths={
  download:'M4 15v5h16v-5M12 3v12m-5-5 5 5 5-5',
  file:'M14 2H5v20h14V7l-5-5v5h5 M9 17v-3m3 3v-7m3 7v-5',
  wave:'M2 12h3l3-9 4 18 4-15 3 6h3',
  play:'M6 4.7q0-1.6 1.5-.8L20 11.2q1.2.8 0 1.6L7.5 20.1Q6 21 6 19Z',
  down:'M6 9l6 6 6-6',up:'M6 15l6-6 6 6',
  radio:'M9.8 12a2.2 2.2 0 1 1 4.4 0 2.2 2.2 0 1 1-4.4 0 M7 7a7 7 0 0 0 0 10M17 7a7 7 0 0 1 0 10M4 4a11 11 0 0 0 0 16M20 4a11 11 0 0 1 0 16',
  layers:'M2 7l10-5 10 5-10 5Z M2 12l10 5 10-5 M2 17l10 5 10-5',
  lines:'M3 10v4m4-9v14m5-17v20m5-15v10m4-7v4',
  plus:'M5 12h14M12 5v14',close:'M6 6l12 12M6 18 18 6',
  pen:'M4 16 16.5 3.5q1.5-1.5 3 0l1 1q1.5 1.5 0 3L8 20l-5 1z M14 6l4 4',
  trash:'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15 M10 10v7m4-7v7',
  cube:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5M12 12v10',
  search:'M18 10.5A7.5 7.5 0 1 1 3 10.5a7.5 7.5 0 1 1 15 0 M16 16l5 5',

};
const icon=k=>`<svg viewBox="0 0 24 24" fill="${k==='play'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="${paths[k]}"/></svg>`;
document.querySelectorAll('i[data-icon]').forEach(i=>i.outerHTML=icon(i.dataset.icon));
const palette={EEG:['#7250ef','#eeeaff','wave'],IMU:['#039e95','#dcf7f3','cube'],EMG:['#ee8635','#fff1e2','lines'],Sensor:['#337ae7','#e8f1ff','radio']};
const color=s=>Object.hasOwn(palette,s.kind)?palette[s.kind]:palette.Sensor;
const tile=s=>`<span class="kind" style="color:${color(s)[0]};background:${color(s)[1]}">${icon(color(s)[2])}</span>`;
let cfg, busy=false, expanded=false, notifyTimeout, pollTimer;
const simulated=()=>cfg.mode==='simulated', stress=()=>cfg.test==='stress';
const senders=()=>simulated()?cfg.senders:cfg.real;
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
  const result=$('#workMode').value==='read'?'':' · feedback '+target(l.result_ms);
  const enabled=l.check_delays;
  $('#extraLimits').checked=enabled;
  $('#targets').textContent=enabled?(fresh||cfg.strict_timing?'Peak · ':'')+'Recording to app '+target(l.age_ms)+result:'Signal quality and missed updates';
  $('#deadlines').hidden=$('#deadlineHelp').hidden=$('#strict').parentElement.hidden=!enabled;
  for(const key of ['age_ms','latency_ms','result_ms']){
    const field=$('[data-limit="'+key+'"]');
    if(field)field.parentElement.hidden=!enabled||(key==='result_ms'&&$('#workMode').value==='read');
  }
  $('#timingRule').value=fresh?'fresh':'all';
  $('#ruleHint').textContent=fresh?
    'Check the last sample of every read and every result. Early and late times both count.':
    (cfg.strict_timing?'Check the largest delay in each run.':'Use p95, the time at the 95% mark when delays are sorted. A few can be slower.');
  $('#strictText').textContent=fresh?'Use peaks for other delays too':'Fail on any delay above its limit';
}
$('#extraLimits').onchange=e=>{cfg.limits.check_delays=e.target.checked;updatePlan()};
$('#timingRule').onchange=e=>{cfg.limits.freshness=e.target.value==='fresh';showTargets()};
function preset(freshness,age_ms,result_ms){
  Object.assign(cfg.limits,{freshness,age_ms,result_ms});
  for(const field of $('#limits').querySelectorAll('input'))field.value=cfg.limits[field.dataset.limit];
  updatePlan();
}
$('#freshPreset').onclick=()=>preset(true,250,500);
$('#benchPreset').onclick=()=>preset(false,15,25);

// One source at a time. A sample group is a sender batch, not a network packet.
function estimateTiming(times,method){
  const sources=stress()?cfg.sweep.rates.map(rate=>({name:'',rate,ppm:cfg.sweep.ppm})):senders();
  $('#budget').hidden=!sources.length;
  if(!sources.length)return;
  const picker=$('#exampleSignal'), previous=picker.value;
  const names=sources.map(s=>(s.name?s.name+' · ':'')+number(s.rate)+' Hz');
  if(names.join('|')!==picker.dataset.names){
    picker.replaceChildren(...names.map(name=>new Option(name,name)));
    picker.dataset.names=names.join('|');
    if(names.includes(previous))picker.value=previous;
  }
  const s=sources[Math.max(0,picker.selectedIndex)], p=cfg.processing, calc=method!=='read';
  const hz=s.rate*(simulated()?1+(s.ppm||0)/1e6:1);
  // Match the nearest-even rounding used in transmission.push_size.
  const auto=hz*.004, rounded=auto%2===.5?Math.floor(auto):Math.round(auto);
  const group=cfg.push_samples||(simulated()?Math.max(1,rounded):0);
  const link=simulated()?cfg.simulation.link_ms:0;
  const wait=1000*(group-1)/hz, cadence=1000*group/hz;
  const samples=method==='window'?(p.window_samples||Math.max(1,Math.round(p.window_ms*s.rate/1000))):calc?p.block_samples:1;
  const tick=method==='window'&&p.window_ms?Math.max(1,Math.round(p.step_ms*s.rate/1000)):p.block_samples;
  const step=tick*1000/hz, pause=Number($('#pause').value);
  const ms=v=>number(+v.toFixed(3))+' ms';
  const span=base=>times.length===1?ms(base+times[0]):number(+(base+times[0]).toFixed(3))+'–'+ms(base+times.at(-1));
  const card=(title,value)=>`<div>${title}<b>${value}</b></div>`;
  $('#steps').innerHTML=card(group?`Fill ${group} sample${group===1?'':'s'}`:'Fill group',group?ms(wait):'Unknown')+
    ' + '+card('Delivery & queue',link?`≥ ${ms(link)}`:'Test to measure')+(calc?' + '+card('Processing',span(0)):'');
  $('#budgetLabel').textContent=calc?'Minimum feedback delay per group':'Minimum wait for a group';
  const first=(group?Math.ceil(samples/group)*group:samples)-1;
  const start=span(first*1000/hz+link);
  const least=span(link);
  const firstSample=group?`First sample ≥ ${span(wait+link)} · `:'';
  $('#floor').textContent=calc?firstSample+`Last sample ≥ ${least}`:
    `First data ≥ ${start} after start`;
  const over=calc&&times.at(-1)*sources.reduce((sum,v)=>sum+1/(method==='window'&&p.window_ms?
    Math.max(1,Math.round(p.step_ms*v.rate/1000))*1000/v.rate:p.block_samples*1000/v.rate),0);
  const peak=stress()?times.at(-1)/step:over;
  const notices=[];
  if(group&&cadence>pause+1e-8)notices.push(`Sends every ${ms(cadence)} exceed the ${ms(pause)} limit.`);
  else if(group&&Math.abs(cadence-pause)<1e-8)notices.push(`Sends every ${ms(cadence)} leave no margin for variation.`);
  if(calc&&peak>=1-1e-9)notices.push(`Processing needs ${number(Math.round(100*peak))}% of one worker at the highest load.`);
  if(calc&&group>tick&&method==='window')notices.push('A send spans more than one update. Try smaller groups.');
  if(calc&&cfg.limits.check_delays&&times.at(-1)+link>cfg.limits.result_ms)notices.push('Processing and added delay alone exceed the feedback limit.');
  const info=[];
  if(group)info.push(`Send every ${ms(cadence)}`);
  if(calc)info.push(`Update every ${ms(step)}`);
  if(method==='window')info.push(`First window result ≥ ${start} from start`);
  if(calc&&pause>step*1.01)info.push(`Wait limit covers ${number(+(pause/step).toFixed(1))} updates`);
  if(!simulated())info.push(group?'Assumed group size':'Device grouping unknown');
  $('#cadence').classList.toggle('caution',!!notices.length);
  $('#cadence').textContent=notices.length?notices.join(' '):info.join(' · ');
}
$('#exampleSignal').onchange=updatePlan;

function updatePlan(){
  showTargets();
  const p=cfg.processing, method=$('#workMode').value, windowed=method==='window', read=method==='read';
  const byTime=windowed&&!p.window_samples;
  $('#workFields').hidden=$('#windowFields').hidden=read;
  $('#historyField').hidden=!windowed;
  $('#batchField').hidden=method!=='chunk'||!cfg.recovery.enabled;
  $('#costName').textContent='Processing time (ms)';
  $('#stepHint').textContent=windowed?'How often the application needs a new calculation.':'Wait for this many samples before calculating.';
  $('#workSize').textContent=byTime?'Window (seconds)':'Window (samples)';
  $('#workStep').textContent=byTime?'Update every (ms)':windowed?'New samples per update':'Samples per chunk';
  inputError='';
  try{
    if(!$('#pause').validity.valid||!$('#pause').value)throw Error('Enter a positive maximum wait in milliseconds.');
    if(!$('#duration').value||!$('#duration').validity.valid)throw Error('Use 1 to 3,600 seconds per run.');
    if(!$('#repeats').value||!$('#repeats').validity.valid)throw Error('Choose 1 to 50 repeats.');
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
    if(windowed&&!(p.window_ms>0||p.window_samples>0))throw Error('Enter the length of the window.');
    if(!read&&!byTime&&(!Number.isInteger(p.block_samples)||p.block_samples<1))throw Error('Enter a whole number of samples.');
    if(windowed&&!byTime&&p.block_samples>p.window_samples)throw Error('Choose an update size within the window.');
    if(byTime&&(!(p.step_ms>0)||p.step_ms>p.window_ms))throw Error('Choose an update interval within the window.');
    if(windowed&&byTime&&p.window_ms>1000*cfg.duration)throw Error('Increase the test duration to fit one full window.');
    const n=(stress()?cfg.sweep.channels.length*cfg.sweep.rates.length:1)*times.length;
    const runs=n*cfg.repeats;
    if(runs>256||(!stress()&&senders().length*runs>320))throw Error('Choose fewer settings or repeats.');
    const extra=stress()?0:Math.max(0,...senders().map(s=>s.offset_s));
    $('#combinations').textContent=n+(n===1?' setting':' settings');
    $('#summary').textContent=runs+(runs===1?' run':' runs')+' · '+number((cfg.duration+extra)*runs)+' s of recording';
    $('#estimate').textContent=cfg.recovery.enabled?'Plus setup and any retries.':'Plus setup time.';
    estimateTiming(times,method);
    if(!stress()&&!senders().length){
      $('#summary').textContent='Waiting for a sender';
      $('#estimate').textContent='Add a source to start.';
    }
  }catch(e){$('#budget').hidden=true;inputError=e.message; $('#summary').textContent='Check your settings';$('#estimate').textContent='';$('#combinations').textContent=''}
  $('#start').disabled=busy||!!inputError||(!stress()&&!senders().length);
  const injected=simulated()&&(Object.values(cfg.simulation).some(Boolean)||(stress()?cfg.sweep.ppm:cfg.senders.some(s=>s.ppm)));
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
  const choice=simulated()?cfg.test:'live';
  document.querySelectorAll('[data-test]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.test===choice)));
  $('#ranges').hidden=!stress();
  $('#senders').hidden=stress();
  $('#skewField').hidden=stress();
  $('#sweepField').hidden=!stress();
  $('#faults').hidden=!simulated();
  $('#pushLabel').textContent=simulated()?'Samples per send':'Samples per send (estimate)';
  $('#pushHelp').textContent=simulated()?'0 groups about 4 ms of data.':'For the diagram only. 0 means unknown.';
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
  const oldRates=stress()?cfg.sweep.rates:senders().map(v=>v.rate);
  $('#pause').value=cfg.limits.max_gap_ms??Math.max(250,4000/Math.min(...oldRates));
  $('#pause').oninput=e=>{cfg.limits.max_gap_ms=e.target.valueAsNumber;updatePlan()};
  $('#retry').checked=cfg.recovery.enabled;
  $('#retry').onchange=e=>{cfg.recovery.enabled=e.target.checked;updatePlan()};
  $('#strict').checked=cfg.strict_timing;
  $('#strict').onchange=e=>{cfg.strict_timing=e.target.checked;showTargets()};
  const labels={latency_ms:'Send to app (ms)',age_ms:'Recording to app (ms)',result_ms:'Recording to feedback (ms)',drift_ms:'Accumulated drift (ms)',drift_ppm:'Sampling rate error (ppm)',sync_ms:'Gap between signals (ms)',timestamp_ms:'Time stamp error (ms)'};
  $('#limits').innerHTML=Object.entries(labels).filter(([k])=>!(k==='sync_ms'&&stress()||k==='timestamp_ms'&&!simulated())).map(([k,label])=>`<label>${label}<input type="number" step="any" min="0" data-limit="${k}" value="${cfg.limits[k]}"></label>`).join('');
  $('#limits').querySelectorAll('input').forEach(el=>el.oninput=()=>{cfg.limits[el.dataset.limit]=el.valueAsNumber;updatePlan()});
  processingControls();
  if(!stress())renderSenders();
  updatePlan();
}
document.querySelectorAll('[data-test]').forEach(button=>button.onclick=()=>{
  const choice=button.dataset.test;
  if(Object.values(lessons).some(v=>v.title===cfg.label))cfg.label='';
  if(simulated()===(choice==='live'))cfg.push_samples=0;
  cfg.mode=choice==='live'?'real':'simulated';
  cfg.test=choice==='stress'?'stress':'sync';
  if(stress())cfg.simulation.skew_ms=0;
  render();
});
function loadProfile(profile){
  cfg={...structuredClone(profile),real:cfg.real};
  $('#advanced').open=$('#faults').open=$('#criteria').open=false;
  expanded=false;
  render();
}
$('#defaults').onclick=()=>loadProfile({...defaults,test:cfg.test,mode:cfg.mode});
$('#lesson').onchange=()=>$('#question').textContent=lessons[$('#lesson').value].description;
$('#applyLesson').onclick=()=>loadProfile(lessons[$('#lesson').value].config);
$('#how').onclick=$('#guide').onclick=()=>dialog('How to choose your timing',$('#timing').innerHTML);
const states={recovered:'Passed after changes',pass:'Passed',fail:'Failed',unknown:'Inconclusive',cancelled:'Canceled'};
function links(id,download=false){
  const base='/runs/'+id+'/';
  const view=`<a class="btn compact accent" href="${base}report.html" target="_blank" rel="noopener">${icon('file')}View report</a>`;
  if(!download)return view;
  const files=['report.html','metrics.csv','metrics.json','config.json'].map(file=>
    `<a class="btn compact" href="${base+file}?download">${file}</a>`).join('');
  return `<div class="inline">${view}<details class="files"><summary class="btn compact">Files</summary><div>${files}</div></details></div>`;
}
async function reports(){
  const list=await api('reports');
  $('#list').innerHTML=list.length?`<div class="reportline reporttools">
    <label class="inline"><input id="all" type="checkbox" checked>Select all</label>
    <div class="inline"><a id="openbrief" class="btn primary" target="_blank" rel="noopener">${icon('file')}One-page summary</a>
    <a id="getbrief" class="btn">${icon('download')}Summary HTML</a></div>
    </div>`+list.map(r=>`<div class="reportline">
    <input type="checkbox" class="choose" value="${esc(r.id)}" aria-label="Select ${esc(r.id)}" checked>
    <div><strong>${r.label?esc(r.label)+' · ':''}${r.mode==='real'?'Device test':r.test==='stress'?'Stress test':'Synchronization'} · ${r.mode==='real'?'Live LSL':'Simulated'}</strong>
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
  $('#layout').inert=busy;
  updatePlan();
  const p=$('#progress');
  p.hidden=s.phase==='idle';
  if(busy){
    const percent=Math.round(s.progress*100);
    p.innerHTML=`<div class="state">${esc(s.message)} · ${percent}%<button id="stop" class="danger" ${s.phase==='stopping'?'disabled':''}>Stop test</button></div>
      <progress value="${percent}" max="100" aria-label="Test progress"></progress>`;
    $('#stop').onclick=async()=>{
      try{stage(await api('stop',{}))}catch(e){notify(e.message)}
    };
    pollTimer=setTimeout(poll,400);
  }else if(s.phase!=='idle'){
    p.innerHTML=`<div class="state">${s.phase==='error'?esc(s.message):`<span class="pill ${s.status}">${states[s.status]}</span>${s.closed?'Receivers closed':'Check receiver shutdown'} ${links(s.id)}`}<button class="iconbtn" aria-label="Dismiss" id="dismiss">${icon('close')}</button></div>`;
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
    check();
    $('#start').disabled=true;
    stage(await api('run',cfg));
    $('#progress').scrollIntoView({block:'nearest'});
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
