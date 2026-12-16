'use strict';
const $=s=>document.querySelector(s);
const D=JSON.parse($('#data').textContent), L=D.limits, sim=D.mode==='simulated';
const fmt=(n,d=3)=>Number.isFinite(n)?n.toLocaleString('en-US',{maximumFractionDigits:d}):'—';
const ms=n=>Number.isFinite(n)?fmt(n)+' ms':'—';
const trials=D.cases.concat(D.retests||[]);
const label={pass:'Passed',fail:'Failed',unknown:'Not verified',na:'Not applicable'};
const text=(tag,copy)=>{const el=document.createElement(tag);el.textContent=copy;return el};
const select=(id,items)=>$(id).replaceChildren(...items.map((name,i)=>new Option(name,String(i))));
let round=0,streamIndex=0,zoom=1,pan=0;

function describeRun(c){
  const p=c.processing, f=D.simulation;
  const setup=[$('#round').selectedOptions[0].text+' · '+D.created.slice(0,10)];
  if(p.window_ms)setup.push(`Last ${p.window_ms/1000} s, updated every ${ms(p.step_ms)} for each signal.`);
  else if(p.window_samples)setup.push(`Last ${p.window_samples} samples, updated every ${p.block_samples} new samples.`);
  else if(p.delay_ms)setup.push(`Process every group of ${p.block_samples} samples in order.`);
  else setup.push('Receive only.');
  if(sim){
    if(f.link_ms)setup.push(`The test added ${ms(f.link_ms)} after each local read.`);
    if(f.gap_ms)setup.push(`The test removed ${ms(f.gap_ms)} of data halfway through recording.`);
    if(f.skew_ms)setup.push(`The second signal was shifted by ${ms(f.skew_ms)}.`);
    if(f.jitter_periods)setup.push(`Time stamps alternated by ±${f.jitter_periods} sample intervals.`);
    if(c.streams.some(r=>r.ppm))setup.push('The test changed the sampling speed of one or more sources.');
  }else setup.push('Live measurements depend on device time stamps. Exact signal matching requires a sent reference.');
  return setup.join(' ');
}
function issues(signal){
  return signal.issues.join(' ').replaceAll('Sample age at the end of a read','Recording to app for the last sample')
    .replaceAll('Sample age','Recording to app').replaceAll('Result age','Recording to feedback')
    .replaceAll('Transport latency','Send to app');
}
function showRun(){
  const c=D.cases[+$('#round').value];
  if(!c){$('#inspection').textContent='No complete run was recorded.';return}
  const retry=D.retests.find(r=>r.number===c.number);
  const a=c.streams, b=retry?.streams||[];
  const names=c.names||a.map(s=>s.name);
  select('#stream',names);
  const idx=a.findIndex(s=>s.status!=='pass');
  $('#stream').selectedIndex=idx<0?0:idx;
  $('#setup').textContent=describeRun(c);
  $('#stream').onchange=()=>{
    const i=+$('#stream').value;
    const s=a[i], r=b.find(v=>v.name===names[i]);
    const finding=$('#comparison');
    $('#technical').open=!s;
    finding.replaceChildren(text('h3','Original settings · '+label[c.status]));
    if(c.error)finding.append(text('p',c.error));
    if(c.sync.status!=='na')finding.append(text('p','Synchronization · '+label[c.sync.status]+'. '+c.sync.method));
    if(s){
      if(sim)finding.append(text('p',s.reconstructed?'All expected samples and channel values arrived intact.':'The received signal did not match the original. Check missing or changed samples.'));
      if(s.issues.length)finding.append(text('p',issues(s)));
    }
    if(retry){
      finding.append(text('h3','After changes · '+label[retry.status]));
      const changes=[];
      if(r?.smooth)changes.push('Used LSL to smooth uneven time stamps on a separate recording.');
      if(r?.reconnect)changes.push('Enabled automatic LSL reconnection for this source.');
      if(c.processing.block_samples!==retry.processing.block_samples)
        changes.push(`Increased each calculation from ${c.processing.block_samples} to ${retry.processing.block_samples} samples. This changes the application workload.`);
      if(c.processing.pull_timeout_ms)changes.push(`Set the maximum wait per read from ${ms(c.processing.pull_timeout_ms)} to zero.`);
      if(c.processing.pull_max_samples)changes.push('Switched from a fixed maximum read size to an automatic size.');
      changes.push('Checked for waiting data before sleeping and reduced the idle wait from 0.5 to 0.2 ms.');
      if(retry.error)changes.push(retry.error);
      if(r?.issues.length)changes.push(issues(r));
      if(retry.sync.status==='fail')changes.push('The signals still did not line up.');
      changes.push('The second recording uses the same tolerances. It cannot recover lost samples.');
      finding.append(text('p',changes.join(' ')));
    }else finding.append(text('p',c.status==='pass'?'No change was needed for this run.':'No second recording was made.'));
    showMeasures(s,r,c,retry);
    const available=[c,retry].filter(k=>k?.streams.some(v=>v.name===names[i]&&v.series));
    $('#signal').hidden=!available.length;
    select('#phase',available.map(k=>k===c?'Original settings':'After changes'));
    $('#phase').onchange=()=>{
      round=trials.indexOf(available[+$('#phase').value]);
      streamIndex=trials[round].streams.findIndex(v=>v.name===names[i]);zoom=1;pan=0;
      const v=trials[round].streams[streamIndex];
      $('#detail').textContent=v.name+' · Channel 1 · '+fmt(v.count)+' samples received'+
        (sim?` · ${fmt(v.sent)} sent · ${v.reconstructed?'Exact match':'Signal differs'}`:'');
      breakdown(v);plots();
    };
    if(available.length)$('#phase').onchange();
  };
  $('#stream').onchange();
}
function breakdown(v){
  const el=$('#breakdown');
  el.replaceChildren();
  if(!v.slowest)return;
  const labels={before_send:'Before sending',delivery:'Delivery to app',to_app:'Recording to app',queue:'Waiting to start',work:'Processing'};
  const values=Object.entries(v.slowest);
  const total=values.reduce((sum,[,n])=>sum+n,0);
  const sample=v.window_samples?'Most recent measurement in the window':'Per sample';
  const scope=values.length===2?'App only · check device times':sample;
  el.append(text('h3',`Slowest feedback · ${ms(total)} · ${scope}`));
  const bar=text('div',''), legend=text('div','');
  bar.className='parts';legend.className='partlabels';
  values.forEach(([k,n],i)=>{
    const part=text('span',''), label=text('span',labels[k]+' '+ms(n));
    const color=['#5940d9','#2c80c7','#c57f10','#0b947e'][i];
    part.style.background=color;part.style.flexGrow=n;
    label.style.borderLeftColor=color;
    bar.append(part);legend.append(label);
  });
  el.append(bar,legend);
}
function showMeasures(s,r,c,retry){
  const q=D.strict_timing?'_max_ms':'_ms';
  const lines=[];
  const timed=L.persistence_ms!=null;
  const checks={pause:'Delivery gaps',age:'Recording to app',latency:'Send to app',result:'Feedback',skipped:'Missed calculations'};
  for(const [key,name] of Object.entries(checks)){
    const a=s?.timing?.[key], b=r?.timing?.[key];
    if(!a?.late&&!b?.late)continue;
    const describe=x=>x?`${fmt(x.late)}/${fmt(x.total)} · ${x.state}`:'—';
    row(name+' · affected','Per signal',a,b,describe);
    row(name+' · episodes','For reference',a?.episodes,b?.episodes,n=>fmt(n));
    row(name+' · longest episode',L.persistence_ms?'Below '+ms(L.persistence_ms):'None',a?.longest_ms,b?.longest_ms);
  }
  row('Update every','Plan',s?.loop_ms,r?.loop_ms);
  const met=v=>v?.loop_due?100*v.loop_met/v.loop_due:null;
  row('Results within one update','100% ideal',met(s),met(r),n=>n==null?'—':fmt(n,2)+'%');
  function row(name,goal,v,w,format=ms,limit=null){
    if(v==null&&w==null)return;
    const tr=document.createElement('tr');
    let change='—';
    if(Number.isFinite(v)&&Number.isFinite(w)){
      const delta=w-v;
      change=delta===0?'No change':(delta>0?'+':'−')+(Math.abs(delta)<.001?'<0.001':format(Math.abs(delta)));
    }
    tr.append(...[name,goal,format(v),format(w),change].map(t=>text('td',t)));
    if(limit!=null){
      if(v>limit)tr.cells[2].className='over';
      if(w>limit)tr.cells[3].className='over';
    }
    lines.push(tr);
  }
  const count=v=>fmt(v),max=v=>'≤ '+ms(v);
  const limit=s?.silence_limit_ms??r?.silence_limit_ms??L.max_gap_ms;
  row('Typical time between reads with data','Median',s?.typical_gap_ms,r?.typical_gap_ms);
  row('Longest time between reads with data','For reference',s?.longest_gap_ms,r?.longest_gap_ms);
  row('Longest wait including start and end',limit?max(limit):'For reference',s?.max_silence_ms,r?.max_silence_ms,ms,limit);
  if(!timed)row('Pauses over the limit','0',s?.pauses_over,r?.pauses_over,count,0);
  for(const [key,name] of [['latency','Send to app'],['age','Recording to app'],['result','Recording to feedback'],['timestamp','Time stamp error']]){
    const fresh=L.check_delays!==false&&L.freshness&&(key==='age'||key==='result');
    const score=v=>v?.[key+'_checked_ms']??v?.[key+q];
    const label=fresh&&key==='age'?'Last sample to app':name;
    const peak=D.strict_timing||timed&&key!=='timestamp'&&L.check_delays!==false;
    const rule=fresh?'absolute peak':peak?'peak':'p95';
    const enforce=key==='timestamp'||L.check_delays!==false;
    row(label+' · '+rule,enforce?max(L[key+'_ms']):'For reference',score(s),score(r),ms,enforce?L[key+'_ms']:null);
    if(fresh||peak)
      row(name+' · p95','For reference',s?.[key+'_ms'],r?.[key+'_ms']);
    if(!peak&&!fresh)
      row(name+' · peak','For reference',s?.[key+'_max_ms'],r?.[key+'_max_ms']);
    if(key==='age'){
      row('Last sample to app · p95','For reference',s?.newest_age_ms,r?.newest_age_ms);
      if(!fresh)row('Last sample to app · peak','For reference',s?.newest_max_ms,r?.newest_max_ms);
    }
  }
  row('App to feedback · p95','For reference',s?.read_to_result_ms,r?.read_to_result_ms);
  row('Late before processing','Completed results',s?.late_at_read,r?.late_at_read,count);
  row('First sample to app','Median',s?.oldest_at_read_ms,r?.oldest_at_read_ms);
  row('Last sample to app','Median',s?.latest_at_read_ms,r?.latest_at_read_ms);
  row('Samples sent together',sim?'Plan':'Reported',s?.push_samples,r?.push_samples,count);
  row('Samples received together','Median',s?.read_size,r?.read_size,count);
  row('Most samples taken at once','Setting',s?.pull_max_samples,r?.pull_max_samples,count);
  row('Wait for more data','Setting',s&&c.processing.pull_timeout_ms,r&&retry?.processing.pull_timeout_ms);
  row('Samples per update step','Plan',s?.step_samples,r?.step_samples,count);
  row('Extra update steps in one read','For reference',s?.steps_in_same_read,r?.steps_in_same_read,count);
  row('Processing per update','Simulated '+ms(c.processing.delay_ms),s?.processing_ms,r?.processing_ms);
  row('Recording to start of processing · peak','For reference',s?.max_before_work_ms,r?.max_before_work_ms);
  row('Waiting for work','For reference',s?.queue_ms,r?.queue_ms);
  row('Update interval (median)',c.processing.step_ms?ms(c.processing.step_ms):'For reference',s?.update_period_ms,r?.update_period_ms);
  row('Sampling rate (Hz)',fmt(c.requested?.[+$('#stream').value]?.rate||s?.rate),s?.rate_hz,r?.rate_hz,count);
  row('Rate error (ppm)','±'+fmt(L.drift_ppm),s?.drift_ppm,r?.drift_ppm,count);
  row('Accumulated drift',max(L.drift_ms),s?.peak_drift_ms,r?.peak_drift_ms);
  row('Largest gap between signals',max(L.sync_ms),c.sync.max_ms,retry?.sync.max_ms);
  if(!sim)row('Upper bound from sample spacing',max(L.sync_ms),c.sync.upper_ms,retry?.sync.upper_ms);
  for(const [key,name] of [['missing','Missing samples'],['mismatches','Changed samples'],['repeats','Repeated time stamps'],['regressions','Backward time stamps'],['gaps','Long sample intervals'],['skipped','Missed calculations'],['unfinished','Unfinished samples'],['rejected','Rejected samples']])
    if(key==='skipped'&&timed)row(name,'Delay rule',s?.[key],r?.[key],count);
    else row(name,'0',s?.[key],r?.[key],count,0);
  row('Processor use (% of one core)',D.recovery.cpu_percent?'≤ '+fmt(D.recovery.cpu_percent):'For reference',c.cpu_percent,retry?.cpu_percent,count);
  const box=$('#measurements');
  box.innerHTML='<div class="scroll"><table><thead><tr><th>Measurement</th><th>Limit or reference</th><th>Original settings</th><th>After changes</th><th>Change</th></tr></thead><tbody></tbody></table></div>';
  box.querySelector('tbody').append(...lines);
  box.prepend(text('p','A sample contains all channels at one instant. A delivery is everything the app receives at once. First and last refer to recording order within that delivery.'));
  if(!sim&&(s&&!s.timed||r&&!r.timed))box.prepend(text('p','Send to app is unavailable without a send time stamp. Recording to app includes device buffering. Network time alone is unknown.'));
  if(timed)box.append(text('p','Affected counts are per check. A good observation ends an episode. A red peak marks a limit crossing. The episode duration and frequency determine the verdict.'));
  if(retry)box.append(text('p','Change compares the second recording with the first. A negative time means a shorter delay.'));
  if(s?.skipped||r?.skipped)box.append(text('p','A single read can cross two update steps. The app then calculates only the most recent result. The signal samples may still have arrived.'));
  if(L.check_delays!==false&&L.freshness)box.append(text('p','Both early and late times count. Read checks use the most recent measurement in each read. All completed results are checked separately.'));
  box.append(text('p','Sort the times from shortest to longest. The p95 is the value at the 95% mark. Peak is the largest observation. App to feedback measures waiting and work on the receiver clock, even when device time stamps are unreliable.'));
  const notes=$('#notes');
  notes.replaceChildren(text('p','The receiver takes up to the limit per read. A wait of 0 ms takes available samples immediately. Extra samples stay in LSL for later reads.'));
  if(retry)notes.append(text('p','Methods tested · '+retry.methods.join(' · ')));
  if(!sim&&r)notes.append(text('p','LSL clock correction applied once per sample. '+
    (r.reconnect?'Reconnection enabled. ':'Reconnection disabled. ')+
    (r.smooth?'Time smoothing enabled.':'Time smoothing disabled.')));
  for(const [title,v,k] of [['Original settings',s,c],['After changes',r,retry]]){
    if(!v)continue;
    notes.append(text('p',title+' · '+[
      ['Recording to send · p95',ms(v.sender_wait_ms)],['Local delivery before added delay',ms(v.native_ms)],
      ['First threshold crossing',v.first_violation_s!=null?fmt(v.first_violation_s)+' s':'—'],
      ['Jitter',ms(v.jitter_ms)],['Slowest calculation result',ms(v.result_max_ms)],
      ['Queue drain after recording',ms(k.drain_ms)],['Largest sampled LSL queue',v.buffer_peak!=null?v.buffer_peak+' samples':'—'],
      ['Connection cleanup',k.cleanup],['Simulated rate error',sim?v.ppm+' ppm':'—']
    ].filter(x=>x[1]!=='—').map(x=>x.join(' ')).join(' · ')));
  }
  notes.append(text('p','One worker handles all signals. It computes a mean and waits for the selected time. Processor use covers the recording process, including simulated senders. A timed wait does not reproduce the CPU use of your algorithm.'));
  notes.append(text('p','Drift uses sample count and acquisition time. The estimated rate uses a fitted line. For injected time stamp noise, the known schedule remains the reference. Changing the receiver cannot retune a device clock.'));
}
select('#round',D.cases.map(c=>`Run ${c.number} · ${D.test==='stress'?c.channels+' ch × '+fmt(c.rate)+' Hz · ':''}${fmt(c.processing.delay_ms)} ms processing · ${label[c.status]}`));
$('#round').selectedIndex=Math.max(0,D.cases.findIndex(c=>c.status!=='pass'));
$('#round').onchange=showRun;
$('#plus').onclick=()=>{zoom*=2;plots()};
$('#minus').onclick=()=>{zoom/=2;plots()};
$('#reset').onclick=()=>{zoom=1;pan=0;plots()};
$('#pan').oninput=e=>{pan=e.target.value/100;plots()};
function chart(label,x,curves,limit=null){
  const n=x.length;
  if(!n)return '';
  const count=Math.min(n,Math.max(4,Math.ceil(n/zoom)));
  const begin=Math.round((n-count)*pan),end=begin+count;
  const times=x.slice(begin,end);
  const a=times[0],b=times[times.length-1];
  const values=curves.flatMap(c=>c.values.slice(begin,end)).filter(Number.isFinite);
  if(!values.length||!Number.isFinite(a)||!Number.isFinite(b))return '';

  const column=getComputedStyle($('#plots')).gridTemplateColumns;
  const width=Math.max(216,parseFloat(column)||216),height=144;
  const left=54,right=width-32,bottom=height-23;
  let lo=Math.min(...values),hi=Math.max(...values);
  if(limit!=null){lo=Math.min(0,lo);hi=Math.max(hi,limit*1.1)}
  if(lo===hi){lo-=.1;hi+=.1}
  const X=t=>left+(right-left)*(t-a)/(b-a||1);
  const Y=v=>bottom-(bottom-10)*(v-lo)/(hi-lo);
  const ticks=b===a?0:Math.min(5,Math.max(1,Math.floor((right-left)/75)));
  const marks=[];
  for(let j=0;j<=2;j++){
    const v=lo+(hi-lo)*j/2,y=Y(v);
    marks.push(`<path d="M${left} ${y}H${right}" stroke="#e6e9f2"/><text x="${left-6}" y="${y+3}" text-anchor="end">${Math.abs(v)>9999?v.toExponential(1):fmt(v,Math.abs(v)<.01?4:2)}</text>`);
  }
  for(let j=0;j<=ticks;j++){
    const t=a+(b-a)*j/(ticks||1),px=X(t);
    marks.push(`<path d="M${px} 10V${bottom}" stroke="#edf0f7"/><text x="${px}" y="${height-4}" text-anchor="middle">${fmt(t,b-a<.01?6:b-a<1?4:2)} s</text>`);
  }
  if(limit!=null)marks.push(`<path d="M${left} ${Y(limit)}H${right}" stroke="#c23856" stroke-width="1.5" stroke-dasharray="5 3"/>`);
  const lines=curves.map(c=>{
    let d='',prior=false;
    for(let i=begin;i<end;i++){
      const v=c.values[i];
      if(!Number.isFinite(v)||!Number.isFinite(x[i])){prior=false;continue}
      d+=(prior?'L':'M')+X(x[i]).toFixed(2)+' '+Y(v).toFixed(2);
      prior=true;
    }
    if(n===1)return `<circle cx="${X(a)}" cy="${Y(c.values[0])}" r="3" fill="${c.color}"/>`;
    return `<path stroke="${c.color}" stroke-width="${c.dash?1.9:1.55}" fill="none" stroke-linejoin="round" stroke-dasharray="${c.dash?'5 4':'none'}" d="${d}"/>`;
  }).join('');
  return `<div class="plot"><div class="row"><h3>${label}</h3><div class="key">${curves.map(c=>`<span><i style="background:${c.color}"></i>${c.name}</span>`).join('')}</div></div>
  <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${label}" font-size="11" fill="#657087">${marks.join('')}${lines}</svg></div>`;
}
function plots(){
  if(!trials.length||!$('#signal')||$('#signal').hidden)return;
  const s=trials[round].streams[streamIndex],g=s.series;
  $('#minus').disabled=zoom===1;
  $('#plus').disabled=zoom>=128||Math.max(g.t.length,g.time.length)/zoom<=8;
  $('#pan').disabled=zoom===1;$('#pan').value=pan*100;
  const curves=[{name:'Received',values:g.rx,color:'#6846eb',dash:sim}];
  if(sim)curves.unshift({name:'Sent reference',values:g.tx,color:'#0bb99f'});
  const timing=[{name:'Recording to app',values:g.age,color:'#cd681d'}];
  if(sim||s.timed)timing.push({name:'Send to app',values:g.latency,color:'#346dda'});
  if(g.native)timing.push({name:'Native LSL',values:g.native,color:'#078877'});
  const limit=s.silence_limit_ms;
  const gaps=g.gap_time?.length?chart('Gap between deliveries · ms',g.gap_time,[
    {name:'Wait',values:g.gap_ms,color:'#493bca'}],limit):'';
  const delivery=chart('Delivery delay · ms',g.time,timing);
  $('#plots').innerHTML=chart('Signal · channel 1',g.t,curves)+(gaps||delivery)+
    (gaps?`<p class="fine">Typical gap <b>${ms(s.typical_gap_ms)}</b> · Longest gap <b>${ms(s.longest_gap_ms)}</b> · Dashed limit <b>${ms(limit)}</b>. The check also covers the start and end of recording.</p>`:'');
  $('#otherPlots').innerHTML=(gaps?delivery:'')+
    (g.timestamp_error?chart('Timestamp error · ms',g.time,[{name:'LSL timestamp − true schedule',values:g.timestamp_error,color:'#be4c76'}]):'')+
    (g.result_age?chart('Feedback delay · ms',g.work_time||g.time,[
      {name:'Recording to feedback',values:g.result_age,color:'#c23856'},
      {name:'Waiting',values:g.queue,color:'#e69729'},
      {name:'Processing',values:g.service,color:'#178578'}],L.check_delays!==false?L.result_ms:undefined):'')+
    chart('Accumulated drift · ms',g.time,[{name:'Nominal elapsed − observed elapsed',values:g.drift,color:'#704de6'}])+
    `<p class="fine">${s.repeats||s.regressions?'Invalid timestamp order. Horizontal positions follow sample order. ':''}Times relative to this stream. ${sim?'Matching traces overlap. ':''}The signal shows a short window. Timing covers the run.${zoom>1?' Zoom ×'+zoom+'.':''}</p>`;
}
window.addEventListener('resize',plots);
showRun();
