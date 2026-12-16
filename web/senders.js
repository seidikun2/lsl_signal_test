'use strict';
function editor(index=-1,found=null){
  const s=found||senders()[index]||{kind:'Sensor',name:'',rate:100,channels:1,offset_s:0,ppm:0};
  const fixed=!!found;
  const field=(text,key,props='type="number" step="any"',lock=false)=>`<label>${text}<input name="${key}" ${props} value="${esc(s[key])}" ${lock?'readonly':''}></label>`;
  dialog(index<0?'Add sender':'Edit sender',`<form id="edit">
    ${field(simulated()?'Name':'Exact stream name','name','required maxlength="256"',fixed)}
    ${simulated()?`<label>Signal type<select name="kind">${[...new Set([...Object.keys(palette),s.kind])].map(k=>`<option ${s.kind===k?'selected':''}>${esc(k)}</option>`).join('')}</select></label>`:field('Source ID (optional)','source_id','maxlength="512"',fixed)}
    <div class="pair">${field('Channels','channels','type=number required min=1 max=2048',fixed)}${field('Rate (Hz)','rate','type=number required min=0.1 step=any max=100000',fixed)}</div>
    ${simulated()?`<div class="pair">${field('Starts at (s)','offset_s','type=number min=0 max=600 step=any required')}${field('Rate error (ppm)','ppm','type=number min=-50000 max=50000 step=any required')}</div><p>Rate error in parts per million. Use 0 for normal timing. At +1,000 ppm the clock gains about 1 ms every second.</p>`:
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
  const group=simulated()&&emg.length>1&&emg.every(s=>s.channels===emg[0].channels&&s.rate===emg[0].rate&&s.ppm===emg[0].ppm);
  const iconButton=(key,title,i)=>`<button data-${key}="${i}" class="iconbtn ${key==='trash'?'danger':''}" title="${esc(title)}" aria-label="${esc(title)}">${icon(key)}</button>`;
  const tr=(s,i,sub=false)=>`<tr class="${sub?'sub':''}"><td><div class="inline">${tile(s)}${esc(s.name)}</div></td><td>${s.channels}</td><td>${number(s.rate)}</td>${simulated()?`<td>${number(s.offset_s)}</td>`:`<td>${s.trigger??'—'}</td>`}<td>${iconButton('pen','Edit '+s.name,i)}${iconButton('trash','Remove '+s.name,i)}</td></tr>`;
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
  $('#senders').innerHTML=`<div class="cardhead"><h2>Senders <span class="count">${n}</span></h2><div class="inline">${!simulated()?`<button class="compact" id="discover" ${n>=32?'disabled':''}>${icon('search')} Scan network</button>`:''}<button id="add" class="accent compact" ${n>=32?'disabled':''}>${icon('plus')} Add</button></div></div>`+
    (n?`<div class="tablewrap"><table class="senders"><thead><tr><th>Name</th><th>Channels</th><th>Rate (Hz)</th>${simulated()?'<th>Starts at (s)</th>':'<th>Pulse channel</th>'}<th aria-label="Actions"></th></tr></thead><tbody>${rows()}</tbody></table></div>`:'<div class="empty"><p>Start your LSL senders, then scan the network or enter their names.</p></div>');
  if(!simulated()&&n){
    const note=document.createElement('p');
    note.className='device';
    note.textContent=n===1?'One device checks delivery. Add another device to compare timing.':
      'For synchronization, record the same repeated pulse on every device and set its channel.';
    $('#senders').append(note);
  }
  // Keep the units alongside each value when rows stack on small screens.
  const table=$('table.senders');
  if(table){
    const labels=Array.from(table.tHead.rows[0].cells,cell=>cell.textContent);
    table.querySelectorAll('tbody tr').forEach(row=>{
      Array.from(row.cells).forEach((cell,j)=>cell.dataset.label=labels[j]);
    });
  }
  $('#add').onclick=()=>editor();
  if(!simulated())$('#discover').onclick=discover;
  $('#senders').querySelectorAll('[data-pen]').forEach(b=>b.onclick=()=>editor(+b.dataset.pen));
  $('#senders').querySelectorAll('[data-trash]').forEach(b=>b.onclick=()=>confirmAction('Remove sender','Remove '+senders()[b.dataset.trash].name+' from this test?','Remove',()=>{senders().splice(+b.dataset.trash,1);render()}));
  if($('#expand'))$('#expand').onclick=$('#group').onclick=()=>{expanded=!expanded;renderSenders()};
}
