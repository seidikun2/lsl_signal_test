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
const trials=D.cases.concat(D.retests||[]), passed=D.cases.filter(c=>c.status==='pass').length;
let round=trials.findIndex(c=>c.status==='fail');
if(round<0)round=stress?Math.max(0,trials.length-1):0;
let streamIndex=0,zoom=1,pan=0;
$('#stamp').textContent=new Date(D.created).toISOString().slice(0,19).replace('T',' ')+' UTC';
$('#title').textContent=D.label||(stress?'Load capacity':'Signal quality & synchronization');
const decisionLabels={pass:'Direct',recovered:'Recovered',fail:'Outside',unknown:'Review',cancelled:'Canceled'};
const decision=v=>`<span class="pill ${v}">${decisionLabels[v]}</span>`;
const nominal=trials.filter(c=>c.phase!=='reconstruction');
const points=D.operating_points||[];
function rangeView(){
  if(!points.length)return;
  const counts=Object.keys(decisionLabels).slice(0,4).map(k=>
    `<span class="pill ${k}">${points.filter(p=>p.level===k).length} ${decisionLabels[k]}</span>`);
  const measure=(s,k)=>s?.[k]==null?'—':fmt(s[k],k==='cpu_percent'?1:3);
  const pair=(p,k)=>measure(p.before,k)+(p.after?' → '+measure(p.after,k):'');
  const columns=[['native','Native'],['latency','Transit'],['age','Read age'],['timestamp','Stamp error'],['drift','Drift'],['sync','Skew'],['result','Result age'],['unfinished','Unfinished'],['missing','Missing'],['skipped','Skipped'],['cpu_percent','CPU %']];
  const shown=columns.filter(([key])=>points.some(p=>['unfinished','missing','skipped'].includes(key)?
    p.before[key]>0||p.after?.[key]>0:p.before[key]!=null||p.after?.[key]!=null));
  const rows=points.map((p,i)=>`<tr><td><button class="point" data-point="${i}" ${p.rounds.length?'':'disabled'}>${esc(p.label)}</button></td>
    <td>${decision(p.level)}</td><td>${esc(p.cause)}</td>${shown.map(([k])=>`<td>${pair(p,k)}</td>`).join('')}</tr>`);
  $('#range').hidden=false;
  $('#range').innerHTML=`<div class="row"><h2>Operating range</h2><div class="tags">${counts.join('')}</div></div>
    <p class="fine">Direct passed initially. Recovered passed every retry. Outside missed a requirement in the last tested configuration. Review needs more evidence.</p>
    <div class="scroll"><table><thead><tr><th>Setting</th><th>Decision</th><th>Baseline</th>${shown.map(([,label])=>'<th>'+label+'</th>').join('')}</tr></thead><tbody>${rows.join('')}</tbody></table></div>
    <p class="fine">Baseline → reconstruction · worst repeat · time in ms · counts summed · delays use ${D.strict_timing?'maximum':'p95'} · drift and skew use peaks. Select a setting to inspect individual trials. No values between settings were inferred.</p>`;
  document.querySelectorAll('[data-point]').forEach(button=>button.onclick=()=>{
    const point=points[+button.dataset.point];
    const n=point.rounds.find(n=>nominal[n-1]?.status==='fail')??point.rounds[0];
    showTrial(n-1);
    $('#heading').scrollIntoView({block:'start'});
  });
}
function compareTrial(c){
  const area=$('#comparison');
  const p=points.find(p=>p.rounds.includes(c.number));
  area.hidden=!p;
  if(!p)return;
  const first=nominal[c.number-1],retry=D.retests.find(r=>r.number===c.number);
  const selected=c===retry;
  const verdict=decision(p.level);
  const cost=x=>x?.cpu_percent==null?'—':fmt(x.cpu_percent,1)+'%';
  const base=first.processing,changed=retry?.processing;
  let extra='';
  if(retry){
    const changedBlock=changed.block_samples!==base.block_samples;
    const methods=retry.methods.map(m=>`<li>${esc(m)}</li>`).join('');
    extra=`<div class="comparegrid"><div><b>What changed</b><ul>${methods}</ul></div>
      <div><b>Cost of the retry</b>
      <p>CPU ${cost(first)} → ${cost(retry)} of one core. ${D.recovery.cpu_percent?'Budget '+fmt(D.recovery.cpu_percent)+'%.':'No CPU ceiling set.'}
      Drain ${ms(first.drain_ms)} → ${ms(retry.drain_ms)}. Peak sampled LSL backlog ${fmt(peak(retry.streams,'buffer_peak'))} rows.</p>
      ${changedBlock?'<p>Each job handles more rows for the same fixed delay. This also changes the application workload.</p>':''}</div></div>
      <p class="fine">${sim?'Same input schedule and injected fault.':'New live window. Source data may differ.'} The first measurements are preserved. A retest cannot replace its missing samples. ${p.remaining?'Retry finding · '+esc(p.remaining)+'.':''}</p>`;
  }else{
    extra=`<p class="fine">${p.level==='pass'?'All baseline repeats passed. No reconstruction was needed.':'No complete retry for this trial. Check the baseline and acquisition status.'} CPU ${cost(first)} of one core.</p>`;
  }
  area.innerHTML=`<div class="row"><h3>${verdict} &nbsp; ${esc(p.cause)}</h3>
    ${retry?`<div class="pairbuttons"><button id="before" ${!selected?'disabled':''}>Baseline · ${status[first.status]}</button>
    <button id="after" ${selected?'disabled':''}>Reconstruction · ${status[retry.status]}</button></div>`:''}</div>
    <p class="direction">${esc(p.advice)}</p>${extra}`;
  if(retry){
    $('#before').onclick=()=>showTrial(trials.indexOf(first));
    $('#after').onclick=()=>showTrial(trials.indexOf(retry));
  }
}
function experiment(){
  const f=D.simulation||{}, parts=[];
  if(sim){
    if(f.link_ms)parts.push(`Modeled link · each local read is held for ${ms(f.link_ms)}. Transit and read age include the hold. Native transit ends before the hold.`);
    if(f.jitter_periods)parts.push(`Stamp jitter · ±${fmt(f.jitter_periods)} periods. Absolute timestamp error budget ${ms(L.timestamp_ms)}. The known schedule independently measures oscillator drift and age.`);
    if(f.skew_ms)parts.push(`Signal lag · stream 2 carries a ${ms(f.skew_ms)} waveform delay. Skew includes this known physical lag and sampling phase. Staggered starts are intentional.`);
    if(f.gap_ms)parts.push(`Missing data · the simulation removes ${ms(f.gap_ms)} of samples after LSL halfway through acquisition. Test the continuity of the delivered signal.`);
    const ppm=Array.from(new Set(nominal.flatMap(c=>c.streams.map(s=>s.ppm)).filter(Boolean)));
    if(ppm.length)parts.push('Injected rate error · '+ppm.map(v=>fmt(v)+' ppm').join(', ')+'. The original oscillator stays active during retries.');
  }
  if(D.recovery?.cpu_percent)parts.push('Acquisition CPU budget · '+fmt(D.recovery.cpu_percent)+'% of one core for each pass.');
  $('#setup').insertAdjacentHTML('beforeend',parts.map(s=>`<p class="fine">${s}</p>`).join(''));
}
rangeView();
const briefView=$('#sheet .visual');
if(briefView){
  $('#atGlance').hidden=false;
  $('#atGlance').append(briefView.cloneNode(true));
}else $('#technical').open=true;
$('#technical').ontoggle=()=>{if($('#technical').open)plots()};

$('#overview').innerHTML=`<div class="tags">${points.length?decision(D.decision):badge(D.status)}<b>${sim?'Local simulation':'Live LSL'}</b>· ${fmt(D.duration)} s per stream · ${passed} of ${D.planned} baseline trials passed · ${nominal.length} completed · ${D.retests?.length||0} retests</div>
<p class="fine">${sim?'Same-host measurement with a shared clock. This test does not qualify a physical network or sensor clock.':'Only observable criteria are graded. Source timestamps determine timing quality. Transit is available only for timed probes and includes clock uncertainty. Exact loss and reconstruction require a reference.'}</p>`;
if(briefView){
  $('#overview').innerHTML=`<p class="fine">${sim?'Local simulation':'Live LSL'} · ${D.strict_timing?'Peak deadlines':'95th percentile deadlines'} · ${D.decision==='cancelled'?'Canceled':points.some(p=>p.level==='fail')?'Some settings still need work.':points.some(p=>p.level==='unknown')?'A complete test is needed.':'All tested settings met the limits, including any required changes.'}</p>`;
}
if(stress && D.grid.length>1 && (!points.length||D.grid.length>3)){
  const grid=D.grid,unique=k=>Array.from(new Set(grid.map(p=>p[k]))).sort((a,b)=>a-b);
  const c=unique('channels'),r=unique('rate');
  const cell=p=>{
    const pick=p.rounds.find(i=>trials[i-1].status==='fail')??p.rounds[0];
    const level=points[D.grid.indexOf(p)]?.level;
    return `<td><button class="${level||p.status} pill" data-trial="${pick}" ${pick?'':'disabled'} title="${fmt(p.load)} values/s · ${p.rounds.length} trials">${p.rounds.length?(level?decisionLabels[level]:status[p.status]):'Untested'}</button></td>`;
  };
  $('#matrix').hidden=false;
  $('#matrix').innerHTML=`<div class="statline">
  <div><p>Highest direct pass</p><b>${loadLabel(D.max_pass)}</b></div>
  <div><p>Lowest baseline failure</p><b>${loadLabel(D.min_fail)}</b></div></div>
  <div class="scroll"><table><thead><tr><th>Channels</th>${r.map(f=>`<th>${fmt(f)} Hz</th>`).join('')}</tr></thead>
  <tbody>${c.map(n=>`<tr><th>${n}</th>${r.map(f=>cell(grid.find(p=>p.rate===f&&p.channels===n))).join('')}</tr>`).join('')}</tbody></table></div>
  <p class="fine">Every repeat must pass. Only the tested combinations qualify. ${D.min_fail==null?'No failure boundary was established.':D.max_pass>=D.min_fail?'Results overlap by load. Channel count and rate matter separately.':'The boundary between tested combinations remains unknown.'} <span class="noprint">Select a cell to inspect a trial.</span></p>`;
  if(points.length){
    $('#matrix .statline').innerHTML='<h3>Operating map by channels and rate</h3>';
    $('#matrix .fine').textContent='Only discrete settings were tested. Select a cell to inspect the baseline and any retry.';
    $('#range').insertAdjacentElement('afterend',$('#matrix'));
  }
  document.querySelectorAll('[data-trial]').forEach(b=>b.onclick=()=>showTrial(+b.dataset.trial-1));
}
$('#round').hidden=trials.length<2;
$('#round').innerHTML=trials.map((c,i)=>`<option value="${i}">${c.phase==='reconstruction'?'Reconstruction':'Baseline'} ${c.number} · ${stress?c.channels+' ch × '+fmt(c.rate)+' Hz · ':''}${status[c.status]}</option>`).join('');
$('#round').onchange=e=>showTrial(+e.target.value);
const P=D.processing||{},online=!!(P.window_ms||P.window_samples),active=online||!!P.delay_ms;
const timeout=P.pull_timeout_ms||0,deadline=D.strict_timing?'maximum':'p95';
const timed=sim||trials.some(c=>c.streams.some(r=>r.timed));
const job=P.window_ms?`${fmt(P.window_ms/1000)} s history · ${ms(P.step_ms)} step`:online?`latest ${fmt(P.window_samples)} samples · minimum step ${fmt(P.block_samples)} samples`:
  `FIFO · ${fmt(P.block_samples)} ${P.block_samples===1?'sample':'samples'} per block`;
$('#implementationtext').innerHTML=`${sim?'Each simulated source uses a double64 StreamOutlet and push_chunk with an acquisition timestamp per row. Two extra fields carry the sample index and the time just before the push. The sender waits for a connected inlet.':'The receiver matches fixed-rate numeric outlets and checks the advertised rate and channel count. A timed probe supplies an extra send-time field. Ordinary devices supply acquisition timestamps only.'}
  The baseline StreamInlet uses raw timestamps (<code>processing_flags=0</code>), no automatic recovery and a bounded buffer. The application marks each read immediately after <code>pull_chunk</code>. ${sim?'All calls use a shared LSL clock.':'The inlet estimates time_correction() at startup and refreshes it during acquisition. Only setup data are flushed.'} It closes every inlet at the end of the trial.`;
$('#setup').innerHTML=`<div class="steps">
  <div><b>Source</b>${sim?(D.push_samples?fmt(D.push_samples)+(D.push_samples===1?' row':' rows')+' per push':'Auto batches · ~4 ms'):'External LSL outlets'}<small>${stress?(D.grid.length===1?'Single load':D.grid.length+' loads'):'Concurrent acquisition'} · ${D.repeats||1} ${D.repeats>1?'repeats':'run'}</small></div>
  <div><b>Receiver</b>${ms(timeout)} pull timeout<small>${P.pull_max_samples?fmt(P.pull_max_samples)+' rows max':'Adaptive read size'} · ${timeout?'blocking read':'nonblocking poll'}</small></div>
  <div><b>Application</b>${active?ms(P.delay_ms)+' per job':'Read only'}<small>${active?job:'No processing loop'}</small></div>
  <div><b>Delay budgets · ${deadline}</b>Read age ${ms(L.age_ms)}<small>${timed?'Transit '+ms(L.latency_ms):'Transit unavailable'}${active?' · Result '+ms(L.result_ms):''}</small></div></div>`;
experiment();
$('#methodtext').innerHTML=`<p><b>Source drift.</b> Raw acquisition times are regressed on ${sim?'the transmitted sample index':'received order for continuous signals'}. The inverse slope estimates the rate. Positive ppm means faster sampling. Signed accumulated drift = nominal elapsed time − measured source elapsed time. At +500 ppm the phase grows about 0.5 ms each second. Delay at the receiver is measured separately. Jitter is the p95 absolute interval error around the fitted period.</p>
<p><b>Acceptance.</b> Absolute rate error ≤ ${fmt(L.drift_ppm)} ppm and peak absolute drift ≤ ${ms(L.drift_ms)}. ${sim?'Reconstruction compares the index and every channel with the original signal.':'Source gaps over 1.5 periods make rate and drift uncertain. Missing clock correction prevents a timing verdict.'} A delivery pause beyond the largest of 250 ms, four periods and the read age budget fails. Invalid signals, empty streams and non-increasing raw timestamps fail. ${D.strict_timing?'A single late observation fails its delay check.':'Delay checks use p95. Rare spikes can pass. Set peak deadlines to fail on a single late observation.'}</p>
<p><b>Delivery.</b> The read timestamp applies to all returned rows. Transit starts just before submission to LSL and includes sender API overhead, transport, LSL queues, scheduling and any pull timeout. Read age starts at acquisition and adds batching and sender delay. Newest age takes only the last row of each nonempty read. Percentiles use separate distributions and cannot be added. ${sim?'The simulated oscillator follows the specified ppm even under load.':'The clock offset is added once to source times. Residual clock error and device delay before timestamping are unknown. Shared pulses bound cross-stream skew subject to sampling uncertainty.'}</p>
${active?`<p><b>Processing.</b> One worker reads the data, computes a channel mean and waits for the configured time. This models elapsed work without reproducing CPU, disk or classifier load. ${online?'Each job uses the most recent complete window. The next update is due one step after its endpoint. Whole steps skipped beyond that due point fail the test. Wait and result age use the newest sample only.':'The FIFO holds up to 4,096 entries, each covering one or more blocks from a read. Per-row wait includes block assembly. Dropped or unfinished work fails.'} Wait change compares the last and first 10% of completed waits by median. The worker has one extra second to drain. Only finished work has a measured result age.</p>`:''}
<p><b>Reconstruction.</b> Retest failed settings after the full baseline with the same duration, input rate, channel count, injection, repetitions and budgets. The measured CPU percentage is process CPU time divided by capture wall time across threads, including simulated senders. One core at full use is 100%. Setup, drain and offline analysis are excluded. The drain window is reported separately. A live reconnect needs a stable source ID. It cannot prove integrity across a break.</p>
<p><b>Plots.</b> The signal shows up to 2,000 consecutive rows of channel one near the first timed failure or the start. Timing plots preserve local extremes across the trial. A dash indicates missing evidence. The first excursion of a failed timing check is reported even when the final grade uses a percentile.</p>`;
$('#tips').innerHTML=`<p><b>Accumulated drift.</b> Verify the device counter and timestamp source. Use <code>inlet.time_correction()</code> once per clock mapping or <code>processing_flags=proc_clocksync</code>. Applying both shifts the data twice. Neither changes the hardware sampling rate. For persistent rate error, fit time against the counter over stable intervals and resample a separate copy onto a common grid with anti-alias filtering. Keep the original.</p>
<p><b>Jitter or reversed times.</b> Compare raw timestamps with <code>proc_clocksync | proc_dejitter | proc_monotonize</code> on a separate inlet for regular signals. Allow settling time. Smoothing may conceal gaps and cannot recover lost samples.</p>
<p><b>Late reads.</b> Retest with <code>pull_chunk(timeout=0)</code>, then vary <code>max_samples</code> and samples per push independently. Watch <code>samples_available()</code> as a backlog indicator. Compare local, wired Ethernet and Wi-Fi with identical settings and timed senders. Verify clock alignment before attributing one-way delay to the link.</p>
<p><b>Slow processing.</b> Increase the block size within the deadline, move storage off the reader or reduce work per step. A larger <code>max_buflen</code> can absorb bursts. Sustained overload needs more throughput. <code>flush()</code> drops queued samples. Never pause or flush to correct oscillator drift. Preserve a full recording and count skipped online updates separately.</p>
<p><b>Gaps or sync failures.</b> Check the publisher and reconnection logs. Recovery requires a stable source ID and can leave gaps. Record repeated shared pulses. If uncertainty still exceeds the timing budget, verify a shared device clock or wired trigger independently.</p>`;
function delayCell(s,key,limit){
  const high=s[key+'_max_ms'],q=s[key+'_ms'],count=s[key+'_over'];
  if(!Number.isFinite(q))return '<td>—</td>';
  const cls=(D.strict_timing?high:q)>limit?'fail':count?'caution':'';
  return `<td class="${cls}">${fmt(q)} / ${fmt(high)}<small>${fmt(count)} late</small></td>`;
}
function timeline(rows){
  const policy=trials[round].processing||P;
  const timeout=policy.pull_timeout_ms||0;
  const totalRate=rows.reduce((n,r)=>n+r.rate*(1+(r.ppm||0)/1e6),0);
  const utilization=online?rows.reduce((n,r)=>n+policy.delay_ms*r.rate/(10*(r.step_samples||policy.block_samples)),0):active?totalRate*policy.delay_ms/(10*policy.block_samples):0;
  const delivery=rows.map(s=>`<tr><td>${esc(s.name)}</td><td>${fmt(s.push_samples)}<small>${s.push_count!=null?fmt(s.push_count/D.duration,1)+' pushes/s':'—'}</small></td>
   <td>${fmt(s.read_count)}<small>Rows · ${fmt(s.read_size)} median / ${fmt(s.pull_max_samples)} limit</small></td><td>${fmt(s.sender_wait_ms)}</td>
   ${timed?delayCell(s,'latency',L.latency_ms):''}${delayCell(s,'age',L.age_ms)}
   <td>${fmt(s.newest_age_ms)} / ${fmt(s.newest_max_ms)}</td><td>${fmt(s.max_silence_ms)}</td></tr>`).join('');
  const work=active?`<h3>${online?'Online updates':'Consumer queue'} · ${fmt(utilization,1)}% nominal utilization</h3>
    <div class="scroll"><table><thead><tr><th>Source</th><th>${online?'Updates':'Completed'}</th><th>${online?'Skipped steps':'Pending at end'}</th><th>${online?'Median step ms':'Unfinished'}</th><th>Wait p95 / max</th><th>Wait change</th><th>Work p95</th><th>Result p95 / max</th></tr></thead>
    <tbody>${rows.map(s=>`<tr><td>${esc(s.name)}</td><td>${fmt(online?s.updates:s.processed)}</td><td>${fmt(online?s.skipped:s.pending_at_end)}</td><td>${fmt(online?s.update_period_ms:s.unfinished)}</td><td>${fmt(s.queue_ms)} / ${fmt(s.queue_peak_ms)}</td><td>${fmt(s.queue_growth_ms)}</td><td>${fmt(s.processing_ms)}</td>${delayCell(s,'result',L.result_ms)}</tr>`).join('')}</tbody></table></div>
    <p class="fine">${online?'Result age starts at the end of the latest window. Skipping full update steps can reduce feedback frequency even with young results.':'Wait includes block assembly. Pending counts received rows at the scheduled stop. Unfinished counts rows left after draining, including '+fmt(total(rows,'rejected'))+' rejected rows.'} Result age includes acquisition, delivery, wait and work. Utilization excludes overhead.</p>`:'';
  const hints=[];
  if(rows.some(s=>Math.abs(s.drift_ppm)>L.drift_ppm||s.peak_drift_ms>L.drift_ms))hints.push('The source timing is outside tolerance. Alignment can shift throughout a recording. Check timestamp generation and oscillator rate.');
  if(rows.some(s=>s.latency_over||s.age_over)){
    if(timeout)hints.push('A blocking read can hold older samples until the timeout. Compare all rows with the newest row, then repeat with a zero timeout.');
    else hints.push('Late samples can miss a feedback deadline even when p95 passes. Inspect push batching, scheduling, LSL buffering and the link.');
  }
  if(active&&rows.some(s=>s.unfinished||s.skipped||s.result_over))hints.push(online?'Late or skipped windows can make feedback stale. Measure compute cost against the requested step.':'Backlog can make output stale even when the received waveform is exact. Compare block cost with the time to acquire one block.');
  if(rows.some(s=>s.gaps||s.missing||s.repeats||s.regressions))hints.push('A discontinuity can corrupt analysis windows. Check source counters and restart or segment affected windows.');
  return `<section class="timeline"><h3>Delivery by stage · ms</h3>
  <div class="scroll"><table><thead><tr><th>Source</th><th>Rows / push</th><th>Reads</th><th>Sender p95</th>${timed?'<th>Transit p95 / max</th>':''}<th>Read age p95 / max</th><th>Newest p95 / max</th><th>Max silence</th></tr></thead><tbody>${delivery}</tbody></table></div>
  <p class="fine">Sender = acquisition to push. Transit = push to application read, including queues and any pull timeout. Read age = acquisition to read. Newest uses the final sample of each read. Late counts use the configured limits.</p>
  ${work}${hints.length?`<div class="interpret"><b>What this can affect</b> ${hints.join(' ')}</div>`:''}</section>`;
}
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
  $('#heading').innerHTML=`03 &nbsp; ${c.phase==='reconstruction'?'Reconstruction':'Baseline'} · Trial ${c.number} &nbsp; ${badge(c.status)} <small> · ${fmt(c.load)} values/s${stress?' · '+c.channels+' ch × '+fmt(c.rate)+' Hz':''}</small>`;
  compareTrial(c);
  if(!rows.length){
    $('#body').innerHTML=`<div class="problem">${esc(c.error)}<br>Requested sources · ${esc(c.names.join(', '))}. No timing verdict is possible. Check discovery, outlet availability, clock alignment and advertised channels and rate. Repeat the trial. ${c.cleanup==='clean'?'Local connections closed.':'Check acquisition shutdown.'}</div>`;
    return;
  }
  const recovered=rows.filter(s=>s.reconstructed).length;
  const first=sync.first_violation_s!=null?' First excess at '+fmt(sync.first_violation_s)+' s.':'';
  const ranges=!sim&&sync.upper_ms!=null?' Sampling bounds '+fmt(sync.lower_ms)+'–'+ms(sync.upper_ms)+'.':'';
  const issues=rows.filter(s=>s.issues.length).map(s=>`<div><b>${esc(s.name)}</b> · ${esc(s.issues.join(' '))} ${s.first_violation_s==null?'':'First timed event at '+fmt(s.first_violation_s,5)+' s.'}</div>`);
  if(c.error)issues.unshift(esc(c.error));
  if(sync.status==='fail')issues.push('Shared timing exceeds the '+ms(L.sync_ms)+' limit.'+first);
  const fourth=rows.length===1?
    (active?metric('Result age p95',fmt(peak(rows,'result_ms')),'ms','Limit '+ms(L.result_ms)):
    metric('Peak sample age',fmt(peak(rows,'age_max_ms')),'ms','Maximum across reads')):
    metric('Peak skew',fmt(sync.max_ms),'ms',status[sync.status]+' · limit '+ms(L.sync_ms));
  $('#body').innerHTML=`<div class="grid">
  ${sim?metric('Exact waveform',recovered+' / '+rows.length,'streams',fmt(total(rows,'missing'))+' missing samples'):metric('Received',fmt(total(rows,'count')),'samples',rows.length+' configured streams')}
  ${metric('Peak absolute drift',fmt(peak(rows,'peak_drift_ms')),'ms','Limit '+ms(L.drift_ms)+' · ±'+fmt(L.drift_ppm)+' ppm')}
  ${timed?metric('Worst transport p95',fmt(peak(rows,'latency_ms')),'ms','Limit '+ms(L.latency_ms)):metric('Worst age p95',fmt(peak(rows,'age_ms')),'ms','Limit '+ms(L.age_ms))}
  ${fourth}</div>
  ${rows.length>1?`<p class="fine">${esc(sync.method)}${ranges}${!sim&&sync.count?' '+sync.count+' matched pulses.':''}</p>`:''}
  ${issues.length?`<div class="problem">${issues.join('')}</div>`:''}
  <section><div class="row"><h3>Stream measurements</h3><small>${sim?'All channels checked':'Timing in source clock'} · delays in ms</small></div>
  <div class="scroll"><table><thead><tr><th>Source</th><th>Ch</th><th>Nominal Hz</th><th>Fitted Hz</th><th>Received</th><th>Drift ppm</th><th>End drift</th><th>Jitter p95</th><th>Age p95</th>${timed?'<th>Transit p95</th>':''}<th>Result</th></tr></thead>
  <tbody>${rows.map((s,k)=>`<tr data-row="${k}"><td>${esc(s.name)}</td><td>${s.channels}</td><td>${fmt(s.rate)}</td><td>${fmt(s.rate_hz,5)}</td><td>${fmt(s.count)}</td><td>${fmt(s.drift_ppm,2)}</td><td>${fmt(s.drift_ms)}</td><td>${fmt(s.jitter_ms)}</td><td>${fmt(s.age_ms)}</td>${timed?`<td>${fmt(s.latency_ms)}</td>`:''}<td>${badge(s.status)}</td></tr>`).join('')}</tbody></table></div>
  <p class="fine">Age p95 limit ${ms(L.age_ms)}. ${highestDelay(rows,'age')}${timed?highestDelay(rows,'latency'):''}Peaks are shown separately from p95. ${c.cleanup==='clean'?'Local connections closed.':'Check acquisition shutdown.'} ${!sim?'External senders stay active.':''}</p></section>
  ${timeline(rows)}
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
  const timingNote=(s.timestamp_ms!=null?' · stamp error p95 '+ms(s.timestamp_ms)+' · peak '+ms(s.timestamp_max_ms)+' · '+fmt(s.timestamp_over)+' over budget':'')+
    (s.link_ms?' · native transit p95 '+ms(s.native_ms):'')+(s.injected_loss?' · '+fmt(s.injected_loss)+' removed by the test':'')+
    (s.reconnect?' · automatic LSL reconnection enabled':'');
  $('#detail').textContent=source+timingNote+' · longest silence '+ms(s.max_silence_ms)+' · peak age '+ms(s.age_max_ms)+(sim||s.timed?' · peak transport '+ms(s.latency_max_ms):'');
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
  if(sim||s.timed)timing.push({name:'Transport',values:g.latency,color:'#346dda'});
  if(g.native)timing.push({name:'Native LSL',values:g.native,color:'#078877'});
  $('#plots').innerHTML=chart('Signal window · native units',g.t,curves)+
    chart('Delivery delay · ms',g.time,timing)+
    (g.timestamp_error?chart('Timestamp error · ms',g.time,[{name:'LSL timestamp − true schedule',values:g.timestamp_error,color:'#be4c76'}]):'')+
    (g.result_age?chart('Processing · ms',g.work_time||g.time,[
      {name:'Result age',values:g.result_age,color:'#c23856'},
      {name:'Waiting',values:g.queue,color:'#e69729'},
      {name:'Work',values:g.service,color:'#178578'}]):'')+
    chart('Accumulated drift · ms',g.time,[{name:'Nominal elapsed − observed elapsed',values:g.drift,color:'#704de6'}])+
    `<p class="fine">${s.repeats||s.regressions?'Invalid timestamp order. Horizontal positions follow sample order. ':''}Times relative to this stream. ${sim?'Matching traces overlap. ':''}The waveform is a sample window. Timing plots summarize the trial.${zoom>1?' Zoom ×'+zoom+'.':''}</p>`;
}
window.addEventListener('resize',plots);
let printing=false;
window.addEventListener('beforeprint',()=>{printing=true;plots()});
window.addEventListener('afterprint',()=>{printing=false;plots()});
showTrial(round);
