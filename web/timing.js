'use strict';
let measuring=false, preview=null;
const msText=n=>number(+n.toFixed(3))+' ms';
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

function livePreview(sources){
  const picker=$('#exampleSignal'), previous=picker.value;
  const names=sources.map(s=>s.name+' · '+number(s.rate)+' Hz');
  if(JSON.stringify(names)!==picker.dataset.names){
    picker.replaceChildren(...names.map(name=>new Option(name,name)));
    picker.dataset.names=JSON.stringify(names);
    if(names.includes(previous))picker.value=previous;
  }
  if(preview?.key!==JSON.stringify(previewInput(sources[picker.selectedIndex])))preview=null;
  const v=preview?.data;
  $('#preview').textContent=v?'Measure again · 3 s':'Measure for 3 s';
  $('#sampleRate').textContent=v?
    'Typical delivery gap '+msText(v.typical_gap_ms)+' · Recording to app '+
      (v.latest_at_read_ms==null?'unknown (check device timestamps)':msText(v.latest_at_read_ms)+' (estimated median)'):
    'Check delivery before running the test. No data saved.';
}

// A stress test runs one source at a time. Synchronization shares one processing loop.
function estimateTiming(times,method){
  const sources=stress()?cfg.sweep.rates.map(rate=>({rate,ppm:cfg.sweep.ppm})):senders();
  const p=cfg.processing, cap=p.pull_max_samples, timeout=p.pull_timeout_ms;
  $('#readMode').textContent=timeout?msText(timeout)+' receiver wait':cap?'Custom receiver limit':'';
  $('#readExample').textContent=timeout?
    'LSL waits up to '+msText(timeout)+' for more samples. This can delay other signals.':
    'If 25 samples are ready, the app takes '+(cap?Math.min(25,cap):'up to 25')+' immediately.';
  $('#budget').hidden=!sources.length;
  if(!sources.length){preview=null;return}
  $('#liveTools').hidden=simulated();
  if(!simulated())livePreview(sources);
  const notices=new Set(), calc=method!=='read';
  const jobs=sources.map(s=>{
    const hz=s.rate*(simulated()?1+(s.ppm||0)/1e6:1);
    const step=p.window_ms?Math.max(1,Math.round(p.step_ms*s.rate/1000)):p.block_samples;
    const gap=cfg.limits.max_gap_ms??Math.max(250,4000/s.rate);
    if(simulated()){
      // Match transmission.push_size (ties to even when rounding to 4 ms).
      const auto=.004*hz, group=cfg.push_samples||Math.max(1,auto%2===.5?Math.floor(auto):Math.round(auto));
      if(group*1000/hz>gap+1e-8)notices.add('The simulator already sends less often than the gap limit allows.');
      if(group>step&&method==='window')notices.add('One delivery can cover several updates. Try sending smaller groups.');
    }else if(preview?.data.typical_gap_ms>gap)notices.add('The measured gap exceeds the limit.');
    return hz/step;
  });
  const slowest=times.at(-1), link=simulated()?cfg.simulation.link_ms:0;
  const load=slowest*(stress()?Math.max(...jobs):jobs.reduce((a,b)=>a+b,0))/1000;
  const percent=number(+(100*load).toFixed(1))+'%';
  if(calc&&load>=1-1e-9)notices.add('Processing alone fills the available time. Try less work or update less often.');
  if(calc&&cfg.limits.check_delays&&slowest+link>cfg.limits.result_ms)notices.add('The feedback limit is already too short before delivery.');
  const atMax=times.length>1||stress()&&sources.length>1;
  const minimum=msText(slowest+link);
  const signals=stress()||sources.length===1?'one signal':sources.length+' signals';
  $('#delivery').innerHTML=calc?`<div class="inline"><strong>Share of time spent processing</strong><b>${percent}</b></div>
    <div class="track"><i class="${load>=1?'full':''}" style="width:${Math.min(100,load*100)}%"></i></div>
    <small>${atMax?'Heaviest setting':'Estimate'} · ${msText(slowest)} per calculation for ${signals}. Feedback needs at least ${minimum} plus delivery and waiting.</small>`:
    '<small>Receive only · no calculations or feedback.</small>';
  $('#cadence').hidden=!notices.size;
  $('#cadence').textContent=[...notices].join(' ');
}
