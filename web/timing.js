'use strict';
let measuring=false, preview=null;
const msText=n=>number(+n.toFixed(3))+' ms';
const sizeText=n=>number(n)+(n===1?' sample':' samples');
const previewInput=sender=>({sender,pull_max_samples:cfg.processing.pull_max_samples,
  pull_timeout_ms:cfg.processing.pull_timeout_ms});

async function measureLive(){
  const request=previewInput(cfg.real[$('#exampleSignal').selectedIndex]);
  if(!request.sender||measuring||busy)return;
  measuring=true;preview=null;
  $('#layout').inert=true;
  $('#preview').textContent='Connecting and measuring…';
  try{
    const data=await api('preview',request);
    preview={key:JSON.stringify(request),data};
  }catch(e){notify(e.message)}
  finally{
    measuring=false;
    if($('#layout')){
      $('#layout').inert=busy;
      updatePlan();
    }
  }
}

// Each row starts when that reading was taken. Keep delays on a common scale.
function timingBars(early,late,work,baseLabel,measured=false){
  const total=Math.max(.001,early+work.at(-1));
  const width=n=>(100*n/total).toFixed(3)+'%';
  const row=(name,delay)=>{
    const value=work.length>1?number(+(delay+work[0]).toFixed(3))+'–'+msText(delay+work.at(-1)):msText(delay+work[0]);
    return `<div class="timeRow"><span>${name}</span><div class="track"><i style="width:${width(delay)}"></i><b style="width:${width(work.at(-1))}"></b></div><strong>${measured||work.length>1?'':'≥ '}${value}</strong></div>`;
  };
  return (early===late?row('Each sample',early):row('Oldest sample',early)+row('Latest sample',late))+
    `<div class="timeKey"><span>${baseLabel}</span>${work.at(-1)?'<span>Processing</span>':''}</div>`;
}

function measuredTiming(v,hz){
  const head=`<strong>Typical read · ${sizeText(v.read_size)} every ${msText(v.typical_gap_ms)}</strong>`;
  const source=v.push_samples?`Sender reported ${sizeText(v.push_samples)} per send.`:
    'One read can split or combine sends.';
  if(v.oldest_at_read_ms==null){
    return head+`<p>Unreliable timestamps. At ${number(hz)} Hz these samples span about ${msText((v.read_size-1)*1000/hz)}. Delivery time is unknown.</p><small>${source}</small>`;
  }
  return head+timingBars(v.oldest_at_read_ms,v.latest_at_read_ms,[0],'Recording to app · estimated from timestamps',true)+
    `<small>${source} Medians from ${v.read_count} reads, before processing.</small>`;
}

function estimateTiming(times,method){
  const sources=stress()?cfg.sweep.rates.map(rate=>({name:'',rate,ppm:cfg.sweep.ppm})):senders();
  const p=cfg.processing, cap=p.pull_max_samples, timeout=p.pull_timeout_ms;
  $('#readMode').textContent=(cap?sizeText(cap)+' max':'Auto')+' · '+(timeout?msText(timeout)+' wait':'Immediate');
  $('#readExample').textContent=timeout?
    `Each read can wait up to ${msText(timeout)} for ${cap?sizeText(cap):'the automatic limit'}. Other signals may wait too.`:
    `If 25 samples are ready, the app takes ${cap?Math.min(25,cap):'up to 25'} immediately. A read may return fewer samples than its limit.`;
  $('#budget').hidden=!sources.length;
  if(!sources.length){preview=null;return}
  const picker=$('#exampleSignal'), previous=picker.value;
  const names=sources.map(s=>(s.name?s.name+' · ':'')+number(s.rate)+' Hz');
  if(JSON.stringify(names)!==picker.dataset.names){
    picker.replaceChildren(...names.map(name=>new Option(name,name)));
    picker.dataset.names=JSON.stringify(names);
    if(names.includes(previous))picker.value=previous;
  }
  const s=sources[picker.selectedIndex], live=!simulated(), calc=method!=='read';
  const hz=s.rate*(live?1:1+(s.ppm||0)/1e6);
  const channels=stress()?(cfg.sweep.channels.length===1?cfg.sweep.channels[0]:0):s.channels;
  const channel=channels===1?'one channel':channels?`all ${channels} channels`:'all channels';
  $('#sampleRate').textContent=`One sample every ${msText(1000/hz)} covers ${channel}.`;
  $('#liveTools').hidden=!live;
  if(!live||preview?.key!==JSON.stringify(previewInput(s)))preview=null;
  $('#preview').textContent=preview?'Measure again · 3 s':'Measure for 3 s';

  // Mirror round(0.004 * rate) in transmission.push_size, including ties to even.
  const auto=hz*.004, rounded=auto%2===.5?Math.floor(auto):Math.round(auto);
  const group=preview?preview.data.push_samples:cfg.push_samples||(live?0:Math.max(1,rounded));
  const link=live?0:cfg.simulation.link_ms;
  const wait=group?1000*(group-1)/hz:0, cadence=1000*group/hz;
  const firstWindow=method==='window'?(p.window_samples||Math.max(1,Math.round(p.window_ms*s.rate/1000))):calc?p.block_samples:1;
  const tick=v=>method==='window'&&p.window_ms?Math.max(1,Math.round(p.step_ms*v.rate/1000)):p.block_samples;
  const step=tick(s)*1000/hz, pause=Number($('#pause').value);
  const startup=((group?Math.ceil(firstWindow/group)*group:firstWindow)-1)*1000/hz+link+times[0];
  const info=[];
  if(calc&&!preview)info.push('Update every '+msText(step));
  if(calc&&!preview&&firstWindow>1)info.push('First result ≥ '+msText(startup)+' from start');
  const notices=[];
  let content='';
  if(preview){
    $('#budgetLabel').textContent='Measured at the receiver';
    content=measuredTiming(preview.data,hz);
    if(preview.data.typical_gap_ms>pause)notices.push('Even the typical gap exceeds the alert limit.');
  }else if(!group){
    $('#budgetLabel').textContent='Live timing';
    content='<strong>How much arrives together?</strong><p>One read is what LSL gives the app at once. Measure this signal to estimate delivery time.</p>';
  }else{
    $('#budgetLabel').textContent=calc?'Minimum feedback delay':'Minimum wait before arrival';
    const mode=live?'Assumed':cfg.push_samples?'Fixed':'Auto · aims for one send every 4 ms';
    const grouping=group>1?`${msText(wait)} waiting for ${sizeText(group-1)}`:'No grouping delay';
    const base=link?`${grouping} + ${msText(link)} added delay`:grouping;
    content=`<strong>${sizeText(group)} per send</strong> <small>${mode}</small>`+
      timingBars(wait+link,link,times,base)+
      (calc?'<small>Delivery and waiting for the next update can add time.</small>':'<small>Delivery and waiting at the app can add time.</small>');
    info.unshift('Send every '+msText(cadence));
    if(cadence>pause+1e-8)notices.push(`Sending every ${msText(cadence)} exceeds the ${msText(pause)} limit.`);
    else if(Math.abs(cadence-pause)<1e-8)notices.push('No margin for variation between sends.');
    if(group>tick(s)&&method==='window')notices.push('One send spans several updates. Try smaller groups.');
  }
  const load=(stress()?[s]:sources).reduce((sum,v)=>sum+times.at(-1)*v.rate/(1000*tick(v)),0);
  if(!preview&&calc&&load>=1-1e-9)notices.push(`Processing needs ${number(Math.round(100*load))}% of one worker at the highest load.`);
  if(!preview&&calc&&cfg.limits.check_delays&&times.at(-1)+link>cfg.limits.result_ms)notices.push('Processing and added delay alone exceed the feedback limit.');

  $('#delivery').innerHTML=content+(info.length?`<p class="schedule">${info.join(' · ')}</p>`:'');
  $('#cadence').hidden=!notices.length;
  $('#cadence').textContent=notices.join(' ');
}
