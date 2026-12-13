'use strict';
const $=s=>document.querySelector(s);
const D=JSON.parse($('#data').textContent),L=D.limits,sim=D.mode==='simulated',stress=D.test==='stress';
const esc=value=>String(value??'').replace(/[<>"'&]/g,k=>({'<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','&':'&amp;'}[k]));
const fmt=(n,d=3)=>Number.isFinite(n)?n.toLocaleString('en-US',{maximumFractionDigits:d}):'—';
const ms=n=>Number.isFinite(n)?fmt(n)+' ms':'—';
const status={pass:'Pass',fail:'Fail',unknown:'Inconclusive',cancelled:'Canceled',na:'N/A'};
const badge=s=>`<span class="pill ${s}">${status[s]}</span>`;
const peak=(rows,key)=>{
  const values=rows.map(s=>s[key]).filter(Number.isFinite);
  return values.length?Math.max(...values):null;
};
const total=(rows,key)=>rows.every(s=>Number.isFinite(s[key]))?rows.reduce((n,s)=>n+s[key],0):null;
const metric=(label,value,unit,note)=>`<div class="metric"><b>${label}</b><strong>${value} <em>${value==='—'?'':unit}</em></strong><small>${note}</small></div>`;
const loadLabel=x=>x==null?'None observed':fmt(x)+' values/s';
const trials=D.cases, passed=trials.filter(c=>c.status==='pass').length;
let round=trials.findIndex(c=>c.status==='fail');
if(round<0)round=stress?Math.max(0,trials.length-1):0;
let streamIndex=0,zoom=1,pan=0;
$('#stamp').textContent=new Date(D.created).toISOString().slice(0,19).replace('T',' ')+' UTC';
$('#title').textContent=D.label||(stress?'Load capacity':'Signal quality & synchronization');
$('#overview').innerHTML=`<div class="tags">${badge(D.status)}<b>${sim?'Local simulation':'Live LSL'}</b>· ${fmt(D.duration)} s per stream · ${passed} of ${D.planned} trials passed · ${trials.length} completed</div>
<p class="fine">${sim?'Same-host measurement with a shared clock. This test does not qualify a physical network or sensor clock.':'Only observable criteria are graded. Source timestamps determine timing quality. Transport delay, exact sample loss and reconstruction require independent references.'}</p>`;
if(stress){
  const grid=D.grid,unique=k=>Array.from(new Set(grid.map(p=>p[k]))).sort((a,b)=>a-b);
  const c=unique('channels'),r=unique('rate');
  const cell=p=>{
    const pick=p.rounds.find(i=>trials[i-1].status==='fail')??p.rounds[0];
    return `<td><button class="${p.status} pill" data-trial="${pick}" ${pick?'':'disabled'} title="${fmt(p.load)} values/s · ${p.rounds.length} trials">${p.rounds.length?status[p.status]:'Untested'}</button></td>`;
  };
  $('#matrix').hidden=false;
  $('#matrix').innerHTML=`<div class="statline">
  <div><p>Highest passing load</p><b>${loadLabel(D.max_pass)}</b></div>
  <div><p>Lowest failing load</p><b>${loadLabel(D.min_fail)}</b></div></div>
  <div class="scroll"><table><thead><tr><th>Channels</th>${r.map(f=>`<th>${fmt(f)} Hz</th>`).join('')}</tr></thead>
  <tbody>${c.map(n=>`<tr><th>${n}</th>${r.map(f=>cell(grid.find(p=>p.rate===f&&p.channels===n))).join('')}</tr>`).join('')}</tbody></table></div>
  <p class="fine">Every repeat must pass. Only the tested combinations qualify. ${D.min_fail==null?'No failure boundary was established.':D.max_pass>=D.min_fail?'Results overlap by load. Channel count and rate matter separately.':'The boundary between tested combinations remains unknown.'} <span class="noprint">Select a cell to inspect a trial.</span></p>`;
  document.querySelectorAll('[data-trial]').forEach(b=>b.onclick=()=>showTrial(+b.dataset.trial-1));
}
$('#round').hidden=trials.length<2;
$('#round').innerHTML=trials.map((c,i)=>`<option value="${i}">Trial ${i+1} · ${stress?c.channels+' ch × '+fmt(c.rate)+' Hz · ':''}${status[c.status]}</option>`).join('');
$('#round').onchange=e=>showTrial(+e.target.value);
$('#methodtext').innerHTML=`<p><b>Baseline.</b> No samples were shifted, discarded to correct drift or resampled. We fit source timestamps against ${sim?'sample indices':'received order when timestamps appear continuous'} and invert the slope to estimate the rate. Positive ppm means faster sampling. Accumulated drift is nominal elapsed time minus observed elapsed time. Jitter is the 95th percentile of absolute interval error around the fitted period.</p>
<p><b>Limits.</b> Absolute rate error ≤ ${fmt(L.drift_ppm)} ppm and peak absolute drift ≤ ${ms(L.drift_ms)}. Sample age p95 ≤ ${ms(L.age_ms)}. ${sim?'Transport p95 ≤ '+ms(L.latency_ms)+'. All sent samples must arrive in order, exactly matching the reference on every channel.':'Gaps above 1.5 periods make rate and drift uncertain.'} Silence above the largest of 250 ms, four periods and the age limit fails a stream. Empty streams, invalid values and non-increasing raw timestamps fail the test.</p>
<p><b>Timing.</b> The read timestamp applies to all samples in that read. ${sim?'Transport covers submission through receiver read. Age starts at scheduled acquisition and includes sender scheduling and batching. Simulated sampling follows the configured ppm, so overload can increase age while source drift stays zero.':'Age starts at the source timestamp mapped into receiver time with LSL clock correction. This cannot compensate for sensor delay before timestamping. A shared physical pulse is required for synchronization. We use the sampling interval around each edge to bound the skew. Crossing the limit inside that uncertainty interval is inconclusive.'}</p>
<p><b>Plots.</b> Signal detail shows up to 2,000 consecutive samples of channel one near the first timed violation or the start. Timing plots preserve local extremes over the trial. A missing measurement is shown as a dash. The first excursion is shown when its criterion fails. A p95 test uses the full trial.</p>`;
$('#tips').innerHTML=`<p><b>Rate error.</b> Check the sensor clock and how each timestamp is assigned. Preserve raw timestamps. For a common analysis grid, estimate clock offsets over time and resample a separate copy with an appropriate anti-alias filter. Pausing reads or flushing queues can hide loss.</p>
<p><b>High age or delivery gaps.</b> Check CPU load and queue growth. Compare smaller chunks with larger batches, then compare wired Ethernet with Wi-Fi under the same load. A persistent failure warrants retesting at lower load and verifying the device output independently.</p>
<p><b>Synchronization.</b> Use LSL clock correction once. Evaluate de-jittering on a separate copy only for regular sampling. Record repeated shared pulses. When timing uncertainty exceeds the application budget, consider a shared hardware clock or wired trigger and measure again.</p>`;
function highestDelay(rows,key){
  const max=peak(rows,key+'_max_ms');
  if(max===null)return '';
  const row=rows.find(s=>s[key+'_max_ms']===max);
  const t=row.series.time[row.series[key].indexOf(max)];
  const label=key==='age'?'Peak age':'Peak transport';
  return label+' '+ms(max)+' ('+esc(row.name)+(t!=null?', t = '+fmt(t)+' s':'')+'). ';
}
function showTrial(i){
  if(!trials.length){
    $('#heading').textContent='No complete trials';
    $('#body').innerHTML='<p>The test stopped before a trial finished. No partial data were graded.</p>';
    return;
  }
  round=i;$('#round').value=i;
  const c=trials[i],rows=c.streams,sync=c.sync;
  $('#heading').innerHTML=`Trial ${i+1} &nbsp; ${badge(c.status)} <small> · ${fmt(c.load)} values/s${stress?' · '+c.channels+' ch × '+fmt(c.rate)+' Hz':''}</small>`;
  if(!rows.length){
    $('#body').innerHTML=`<div class="problem">${esc(c.error)}<br>Requested sources · ${esc(c.names.join(', '))}. Check availability and the advertised channel count and sampling rate. Repeat the trial.</div>`;
    return;
  }
  const recovered=rows.filter(s=>s.reconstructed).length;
  const first=sync.first_violation_s!=null?' First excess at '+fmt(sync.first_violation_s)+' s.':'';
  const ranges=!sim&&sync.upper_ms!=null?' Sampling bounds '+fmt(sync.lower_ms)+'–'+ms(sync.upper_ms)+'.':'';
  const issues=rows.filter(s=>s.issues.length).map(s=>`<div><b>${esc(s.name)}</b> · ${esc(s.issues.join(' '))} ${s.first_violation_s==null?'':'First timed event at '+fmt(s.first_violation_s,5)+' s.'}</div>`);
  if(c.error)issues.unshift(esc(c.error));
  if(sync.status==='fail')issues.push('Shared timing exceeds the '+ms(L.sync_ms)+' limit.'+first);
  const fourth=rows.length===1?
    metric('Peak sample age',fmt(peak(rows,'age_max_ms')),'ms','Maximum across reads'):
    metric('Peak skew',fmt(sync.max_ms),'ms',status[sync.status]+' · limit '+ms(L.sync_ms));
  $('#body').innerHTML=`<div class="grid">
  ${sim?metric('Reconstructed',recovered+' / '+rows.length,'streams',fmt(total(rows,'missing'))+' missing samples'):metric('Received',fmt(total(rows,'count')),'samples',rows.length+' configured streams')}
  ${metric('Peak absolute drift',fmt(peak(rows,'peak_drift_ms')),'ms','Limit '+ms(L.drift_ms)+' · ±'+fmt(L.drift_ppm)+' ppm')}
  ${sim?metric('Worst transport p95',fmt(peak(rows,'latency_ms')),'ms','Limit '+ms(L.latency_ms)):metric('Worst age p95',fmt(peak(rows,'age_ms')),'ms','Limit '+ms(L.age_ms))}
  ${fourth}</div>
  ${rows.length>1?`<p class="fine">${esc(sync.method)}${ranges}${!sim&&sync.count?' '+sync.count+' matched pulses.':''}</p>`:''}
  ${issues.length?`<div class="problem">${issues.join('')}</div>`:''}
  <section><div class="row"><h3>Stream measurements</h3><small>${sim?'All channels checked':'Timing in source clock'} · delays in ms</small></div>
  <div class="scroll"><table><thead><tr><th>Source</th><th>Ch</th><th>Nominal Hz</th><th>Fitted Hz</th><th>Received</th><th>Drift ppm</th><th>End drift</th><th>Jitter p95</th><th>Age p95</th>${sim?'<th>Transit p95</th>':''}<th>Result</th></tr></thead>
  <tbody>${rows.map((s,k)=>`<tr data-row="${k}"><td>${esc(s.name)}</td><td>${s.channels}</td><td>${fmt(s.rate)}</td><td>${fmt(s.rate_hz,5)}</td><td>${fmt(s.count)}</td><td>${fmt(s.drift_ppm,2)}</td><td>${fmt(s.drift_ms)}</td><td>${fmt(s.jitter_ms)}</td><td>${fmt(s.age_ms)}</td>${sim?`<td>${fmt(s.latency_ms)}</td>`:''}<td>${badge(s.status)}</td></tr>`).join('')}</tbody></table></div>
  <p class="fine">Age p95 limit ${ms(L.age_ms)}. ${highestDelay(rows,'age')}${sim?highestDelay(rows,'latency'):''}Peaks are shown separately from p95. ${c.cleanup==='clean'?'Local connections closed.':'Check acquisition shutdown.'} ${!sim?'External senders stay active.':''}</p></section>
  <section id="signal"><div class="row"><h3 id="signalname"></h3><div class="tools">
  <select id="stream" aria-label="Select stream">${rows.map((s,i)=>`<option value="${i}">${esc(s.name)}</option>`).join('')}</select>
  <button id="minus" aria-label="Zoom out">−</button><button id="plus" aria-label="Zoom in">+</button>
  <input type="range" min="0" max="100" step="1" value="0" id="pan" aria-label="Move through window"><button id="reset">Reset</button></div></div>
  <p id="detail" class="detail"></p><div id="plots"></div></section>`;
  document.querySelectorAll('[data-row]').forEach(tr=>tr.onclick=()=>selectStream(+tr.dataset.row));
  $('#stream').onchange=e=>selectStream(+e.target.value);
  $('#plus').onclick=()=>{zoom*=2;plots()};
  $('#minus').onclick=()=>{zoom/=2;plots()};
  $('#reset').onclick=()=>{zoom=1;pan=0;plots()};
  $('#pan').oninput=e=>{pan=e.target.value/100;plots()};
  selectStream(Math.max(0,rows.findIndex(s=>s.status==='fail')));
}
function selectStream(i){
  streamIndex=i;zoom=1;pan=0;
  const s=trials[round].streams[i];
  $('#stream').value=i;
  document.querySelectorAll('[data-row]').forEach(row=>row.classList.toggle('active',+row.dataset.row===i));
  $('#signalname').textContent=s.name+' · Channel 1';
  const source=sim?`${s.reconstructed?'Exact match':'Incomplete reconstruction'} · ${fmt(s.sent)} sent · ${fmt(s.missing)} missing · ${fmt(s.mismatches)} changed · max error ${fmt(s.max_error,6)} · start ${fmt(s.offset_s)} s · injected ${fmt(s.ppm)} ppm`:
    `No reference waveform · ${s.gaps} long intervals · ${s.repeats} repeated and ${s.regressions} reversed timestamps${s.trigger?' · pulse channel '+s.trigger:''}`;
  $('#detail').textContent=source+' · longest silence '+ms(s.max_silence_ms)+' · peak age '+ms(s.age_max_ms)+(sim?' · peak transport '+ms(s.latency_max_ms):'');
  plots();
}
function chart(label,x,curves){
  const n=x.length;
  if(!n)return '';
  const count=Math.min(n,Math.max(4,Math.ceil(n/zoom)));
  const begin=Math.round((n-count)*pan),end=begin+count;
  const times=x.slice(begin,end);
  const a=times[0],b=times[times.length-1];
  const values=curves.flatMap(c=>c.values.slice(begin,end)).filter(Number.isFinite);
  if(!values.length||!Number.isFinite(a)||!Number.isFinite(b))return '';
  const paper=printing||matchMedia('print').matches;
  const width=paper?690:Math.max(260,$('#plots').clientWidth),height=paper?76:130;
  const left=54,right=width-24,bottom=height-22;
  let lo=Math.min(...values),hi=Math.max(...values);
  if(lo===hi){lo-=.1;hi+=.1}
  const X=t=>left+(right-left)*(t-a)/(b-a||1);
  const Y=v=>bottom-(bottom-10)*(v-lo)/(hi-lo);
  const ticks=width<500?2:5;
  const marks=[];
  for(let j=0;j<=2;j++){
    const v=lo+(hi-lo)*j/2,y=Y(v);
    marks.push(`<path d="M${left} ${y}H${right}" stroke="#e6e9f2"/><text x="${left-6}" y="${y+3}" text-anchor="end">${Math.abs(v)>9999?v.toExponential(1):fmt(v,Math.abs(v)<.01?4:2)}</text>`);
  }
  for(let j=0;j<=ticks;j++){
    const t=a+(b-a)*j/ticks,px=X(t);
    marks.push(`<path d="M${px} 10V${bottom}" stroke="#edf0f7"/><text x="${px}" y="${height-4}" text-anchor="middle">${fmt(t,b-a<.01?6:b-a<1?4:2)} s</text>`);
  }
  const lines=curves.map(c=>{
    let d='',prior=false;
    for(let i=begin;i<end;i++){
      const v=c.values[i];
      if(!Number.isFinite(v)||!Number.isFinite(x[i])){prior=false;continue}
      d+=(prior?'L':'M')+X(x[i]).toFixed(2)+' '+Y(v).toFixed(2);
      prior=true;
    }
    return `<path stroke="${c.color}" stroke-width="${c.dash?1.9:1.55}" fill="none" stroke-linejoin="round" stroke-dasharray="${c.dash?'5 4':'none'}" d="${d}"/>`;
  }).join('');
  return `<div class="plot"><div class="row"><h3>${label}</h3><div class="key">${curves.map(c=>`<span><i style="background:${c.color}"></i>${c.name}</span>`).join('')}</div></div>
  <svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${label}" font-size="${paper?11:10}" fill="#657087">${marks.join('')}${lines}</svg></div>`;
}
function plots(){
  if(!$('#plots'))return;
  const s=trials[round].streams[streamIndex],g=s.series;
  $('#minus').disabled=zoom===1;
  $('#plus').disabled=zoom>=128||Math.max(g.t.length,g.time.length)/zoom<=8;
  $('#pan').disabled=zoom===1;$('#pan').value=pan*100;
  const curves=[{name:'Received',values:g.rx,color:'#6846eb',dash:sim}];
  if(sim)curves.unshift({name:'Sent reference',values:g.tx,color:'#0bb99f'});
  const timing=[{name:'Sample age',values:g.age,color:'#ef903f'}];
  if(sim)timing.push({name:'Transport',values:g.latency,color:'#346dda'});
  $('#plots').innerHTML=chart('Signal window · native units',g.t,curves)+
    chart('Delivery delay · ms',g.time,timing)+
    chart('Accumulated drift · ms',g.time,[{name:'Nominal elapsed − observed elapsed',values:g.drift,color:'#704de6'}])+
    `<p class="fine">${s.repeats||s.regressions?'Invalid timestamp order. Horizontal positions follow sample order. ':''}Times relative to this stream. ${sim?'Matching traces overlap. ':''}The waveform is a sample window. Timing plots summarize the trial.${zoom>1?' Zoom ×'+zoom+'.':''}</p>`;
}
window.addEventListener('resize',plots);
let printing=false;
window.addEventListener('beforeprint',()=>{printing=true;plots()});
window.addEventListener('afterprint',()=>{printing=false;plots()});
showTrial(round);
