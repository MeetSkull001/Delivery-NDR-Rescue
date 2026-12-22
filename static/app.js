const $ = id => document.getElementById(id);
const paths = {
 plus:'M12 5V19 M5 12H19', info:'M12 2a10 10 0 1 0 .1 0 M12 11V17 M12 7V7.2',
 box:'M3 7 12 2 21 7 21 17 12 22 3 17Z M3 7 12 12 21 7 M12 12V22 M7 5 16 10',
 user:'M15 21V18Q15 14 9 14T3 18V21 M9 3a4 4 0 1 0 .1 0 M17 7Q22 9 17 12 M18 15Q22 16 21 21',
 search:'M17 17 22 22 M10 3a7 7 0 1 0 .1 0',
 filter:'M3 6H9 M13 6H21 M3 17H14 M18 17H21 M11 4a2 2 0 1 0 .1 0 M16 15a2 2 0 1 0 .1 0',
 send:'M3 3 22 12 3 21 6 12Z M6 12H21',
 chat:'M4 3H20Q22 3 22 5V16Q22 18 20 18H9L3 22V5Q3 3 4 3 M8 9H17 M8 13H13',
 check:'M12 2a10 10 0 1 0 .1 0 M7 12 11 16 17 9',
 rescue:'M3 17 10 10 14 14 21 6 M15 6H21V12',
 clock:'M12 2a10 10 0 1 0 .1 0 M12 6V12L16 14',
 rupee:'M6 4H18 M6 9H18 M9 4C17 4 17 13 7 13L15 21'
};
function icon(name){return '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[name]+'"/></svg>'}
document.querySelectorAll('[data-icon]').forEach(el=>el.innerHTML=icon(el.dataset.icon));
const reasons={CUSTOMER_NOT_REACHABLE:'Unreachable',CUSTOMER_REFUSED:'Delivery refused',ADDRESS_ISSUE:'Address issue',COD_NOT_READY:'Cash unavailable',FUTURE_DELIVERY_REQUESTED:'Later delivery'};
const langs={en:'English',hi:'Hindi',hinglish:'Hinglish',ta:'Tamil'};
const templates={slot:'Ask for a delivery slot',address:'Request full address',redirect:'Offer redelivery or return',hold:'Confirm no changes',no_promise:'Explain payment policy'};
const assisted={reattempt:'Collect slot and resume bot',address_update:'Collect address and resume bot',prepaid:'Propose prepaid and ask for consent',rto:'Propose return and ask for consent'};
const chips={en:['Tomorrow morning','Pay online','Return it','Human agent'],hi:['कल सुबह','ऑनलाइन','वापस','इंसान'],ta:['நாளை காலை','ஆன்லைன்','திருப்பி','மனித'],hinglish:['Kal subah','UPI link bhej do','Wapas','Human agent']};
function options(id,map){for(const [v,t] of Object.entries(map))$(id).add(new Option(t,v))}
options('reason',{'':'All reasons',...reasons});options('lang',{'':'Languages',...langs});options('template',templates);
options('newReason',reasons);
options('newLang',langs);
const esc = s => String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;')
  .replaceAll('>','&gt;').replaceAll('"','&quot;');
const clock = new Intl.DateTimeFormat('en-IN',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'});
const date = new Intl.DateTimeFormat('en-IN',{day:'numeric',month:'short',timeZone:'Asia/Kolkata'});
const stamp = t => clock.format(t*1000);
const fmt = n => n.toLocaleString('en-IN');
const statusName = s => ({Confirm:'Confirming',Human:'Human desk'})[s] || s;
const pill = s => '<span class="pill '+esc(s)+'">'+esc(statusName(s))+'</span>';
const filterKeys = ['status','reason','lang','q'];
const canReply = c => c && ['Waiting','Confirm','Human'].includes(c.status);

let current=null, offset=0, desk=false, version='', activeRead=null, busy=false;
let debounce, noticeTimer, draftRevision='', lastPage='';
function notice(message) {
  clearTimeout(noticeTimer);
  $('error').textContent=message;
  noticeTimer=setTimeout(()=>$('error').textContent='',6500);
}
async function request(path,body,signal){
  const init=body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{signal};
  const response=await fetch('/api/'+path,init);
  if(response.status===409)throw Error('This conversation changed. Review the latest messages before trying again.');
  if(!response.ok)throw Error('Request failed. Check the shipment and try again.');
  return response.status===204?null:response.json();
}
function summary(data,selected){
  offset=data.offset;
  const counts=data.outcomes;
  const stats={
    'Reports':fmt(data.total),
    'First chat within 30 min':data.measured?fmt(data.on_time)+' / '+fmt(data.measured):'No timed attempts',
    'Customers who replied':fmt(data.responded)+' / '+fmt(data.contacted),
    'Rescued':fmt(data.rescued),
    'Reattempts':fmt(counts.reattempt||0),
    'Addresses updated':fmt(counts.address_update||0),
    'Prepaid switches':fmt(counts.prepaid||0),
    'Returns confirmed':fmt(counts.rto||0),
    'Opted out':fmt(data.counts['Opted out']||0),
    'Unconfirmed writes':fmt((data.counts.Retry||0)+(data.counts.Writing||0)),
    'Outbound messages':fmt(data.outbound),
    'Estimated spend':'₹'+(data.unit_cost*data.outbound).toFixed(2)
  };
  $('stats').innerHTML=Object.entries(stats).map(([k,v])=>'<dt>'+k+'</dt><dd>'+esc(v)+'</dd>').join('');
  const cards=[
    ['chat','Contacted',fmt(data.contacted),'Initial chat posted'],
    ['check','Resolved',fmt(data.resolved),'Confirmed actions, including returns'],
    ['rescue','Rescued',data.contacted?(100*data.rescued/data.contacted).toFixed(1)+'%':'—',data.rescued+' confirmed non-return actions / contacted'],
    ['clock','Median resolution',data.median==null?'—':data.median<60?data.median+'s':Math.round(data.median/60)+' min','First contact to confirmed outcome'],
    ['rupee','Est. per rescue',data.cost==null?'—':'₹'+data.cost.toFixed(2),'Modeled messaging cost / rescued']
  ];
  $('metrics').innerHTML=cards.map(([i,k,v,t])=>`<div class="metric" title="${t}">
    <i>${icon(i)}</i><div><small>${k}</small><strong>${v}</strong></div></div>`).join('');
  $('humanCount').textContent='Human desk · '+fmt(data.counts.Human||0);
  $('handoff').classList.toggle('on',$('status').value==='Human');
  $('practice').hidden=!data.practice;
  $('match').textContent=fmt(data.matched);
  $('clear').hidden=!filterKeys.some(k=>$(k).value);
  $('prev').disabled=!offset;
  $('next').disabled=offset+data.rows.length>=data.matched;
  $('page').textContent=data.matched?fmt(offset+1)+'–'+fmt(offset+data.rows.length)+' of '+fmt(data.matched):'0 results';
  const signature=data.rows.map(r=>r.id+':'+r.updated).join('/')+'|'+selected;
  if(signature===lastPage)return;
  lastPage=signature;
  const focus=document.activeElement?.dataset.id;
  $('list').innerHTML=data.rows.map(r=>`
    <button class="shipment ${r.id===selected?'active':''}" data-id="${r.id}" aria-pressed="${r.id===selected}">
      <div class="row"><strong>${esc(r.brand)}</strong>${pill(r.status)}</div>
      <div class="reason">${esc(reasons[r.reason]||r.reason)} · ${esc(r.city)}</div>
      <div class="row"><code>${esc(r.awb)}</code><small>${stamp(r.updated)}</small></div>
    </button>`).join('')||'<p class="filters">No shipments match these filters.</p>';
  if(focus)$('list').querySelector('[data-id="'+focus+'"]')?.focus({preventScroll:true});
}
function compose(){
  const c=current;
  $('compose').hidden=!c;
  if(!c)return;
  const human=c.status==='Human',active=canReply(c);
  if(!human)desk=false;
  $('sender').textContent=active?(desk?'Reply as desk':'Reply as customer'):c.review?'Review the original TMS operation before any change':['Retry','Writing'].includes(c.status)?'Waiting for TMS confirmation':'Chat closed · '+c.status;
  $('switch').hidden=!human;
  $('switch').textContent=desk?'Switch to customer':'Switch to desk';
  $('entry').hidden=!active;
  $('text').hidden=desk;
  $('template').hidden=!desk;
  if(desk){
    $('template').replaceChildren();
    options('template',templates);
    for(const action of c.allowed)if(assisted[action])$('template').add(new Option(assisted[action],action));
  }
  const yes={en:'Yes',hi:'हाँ',ta:'ஆம்',hinglish:'Haan'};
  const no={en:'No',hi:'नहीं',ta:'இல்லை',hinglish:'Nahi'};
  let quick=chips[c.lang];
  if(c.status==='Confirm')quick=[yes[c.lang],no[c.lang]];
  else if(c.reason==='ADDRESS_ISSUE' && c.practice_pin)quick=['Flat 4, Lake Road, near City Mall, '+c.practice_pin];
  else if(c.reason==='ADDRESS_ISSUE'||human)quick=[];
  $('quick').innerHTML=active&&!desk?quick.map(t=>'<button type="button">'+esc(t)+'</button>').join(''):'';
}
function showConversation(){
  const wasHidden=!$('messages').clientHeight;
  document.body.classList.add('showChat');
  document.body.classList.remove('showActivity');
  if(wasHidden)$('messages').scrollTop=$('messages').scrollHeight;
}
function detail(c){
  const same=current && current.id===c?.id;
  if(!same){
    $('text').value='';
    draftRevision='';
    desk=c?.status==='Human';
    $('activity').scrollTop=0;
    document.body.classList.remove('showActivity');
  }else if(current.status!==c.status && c.status==='Human'){
    desk=true;
  }
  current=c;
  compose();
  if(!c){
    for(const k of ['messages','details','events'])$(k).replaceChildren();
    $('chatHead').textContent='Select a shipment';
    return;
  }
  const mode=c.status==='Human'?'resume':c.status==='Retry'&&!c.review?'retry':'take';
  const label={resume:'Resume bot',retry:'Retry write',take:'Take over'}[mode];
  const control=canReply(c)||mode==='retry'?'<button data-mode="'+mode+'">'+label+'</button>':pill(c.status);
  $('chatHead').innerHTML=`<div class="row">
    <div class="identity"><h2>${esc(c.brand)} · ${esc(c.city)}</h2>
      <small>${esc(c.awb)} · ${langs[c.lang]}</small>
      <a id="openChat" href="/chat.html#${c.id}" target="_blank" rel="noopener">Open customer chat ↗</a>
    </div><span class="space"></span>${control}
    <button class="info" aria-label="Shipment details and timeline" data-info="1">${icon('info')}</button>
  </div>`;
  const box=$('messages');
  const nearBottom=box.scrollHeight-box.scrollTop-box.clientHeight<60;
  const scroll=box.scrollTop;
  const history=c.events.filter(e=>e.who);
  box.innerHTML='<span class="date">'+(c.demo?'Practice chat':'Sandbox chat')+' · IST</span>'+
    history.map(e=>`<div class="bubble ${esc(e.who)}"><b>${esc(e.who)}</b>${esc(e.text)}<small>${stamp(e.at)}</small></div>`).join('');
  box.scrollTop=!same||nearBottom?box.scrollHeight:scroll;
  const action=c.resolution?.action||c.outcome;
  const fields={'Status':pill(c.status),'Failure':esc(reasons[c.reason]||c.reason),
    'Language':langs[c.lang],'Source':c.demo?'Practice batch':'TMS sandbox',
    'Outcome':esc(action?.replaceAll('_',' ')||'Pending')};
  if(c.attempt_no)fields['Attempt']=esc(c.attempt_no);
  if(c.business_write?.path==='reattempt'){
    const slot=c.business_write.body;
    fields['Requested slot']=esc(slot.date+' · '+slot.slot);
  }
  if(c.pending)fields['Proposed']=esc(c.pending[0].replaceAll('_',' '));
  $('details').innerHTML='<h2>Shipment details</h2><dl>'+
    Object.entries(fields).map(([k,v])=>'<dt>'+k+'</dt><dd>'+v+'</dd>').join('')+'</dl>';
  const events=[...c.events];
  for(const report of c.other_reports){
    events.push(...report.events.map(e=>({...e,label:report.ndr+' · '+e.label})));
  }
  for(const e of events.slice()){
    const attempt=Date.parse(e.attempted);
    if(Number.isFinite(attempt))events.push({at:attempt/1000,label:'Delivery attempt failed'});
  }
  $('events').innerHTML=events.reverse().sort((a,b)=>b.at-a.at).map(e=>
    `<div class="event">${esc(e.label.replaceAll('_',' '))}<small>${date.format(e.at*1000)} · ${stamp(e.at)} IST</small></div>`).join('');
}
function lockView(locked){
  $('chat').inert=locked;
  $('chat').setAttribute('aria-busy',String(locked));
  $('list').inert=busy;
  document.querySelector('.filters').inert=busy;
  document.querySelector('.title').inert=busy;
  document.querySelector('.pager').inert=busy;
}
// Read list and conversation together. Keep the old controls inert until the
// newly selected shipment is rendered. Only an unchanged poll sends "since".
async function refresh(focus=current?.id||'first',poll=false){
  if(busy)return;
  activeRead?.abort();
  const read=activeRead=new AbortController();
  const query=new URLSearchParams({offset,focus});
  for(const key of filterKeys)if($(key).value)query.set(key,$(key).value);
  if(poll)query.set('since',version);
  if(focus===current?.id)query.set('known',current.revision);
  if(!poll)lockView(true);
  try{
    const data=await request('cases?'+query,null,read.signal);
    if(read!==activeRead)return;
    if(data){
      if(data.detail)detail(data.detail);
      else if(focus==='first'||!current)detail(null);
      summary(data,current?.id);
      version=data.version;
    }
    $('live').textContent='Live';
    $('live').classList.remove('offline');
  }catch(e){
    if(read!==activeRead||read.signal.aborted)return;
    $('live').textContent='Offline';
    $('live').classList.add('offline');
    if(!poll)notice(e.message);
    version='';
  }finally{
    if(read===activeRead){
      activeRead=null;
      if(!busy)lockView(false);
    }
  }
}
function beginWrite(){
  busy=true;
  clearTimeout(debounce);
  debounce=null;
  activeRead?.abort();
  activeRead=null;
  lockView(true);
}
async function action(mode,text='',typed=false){
  if(busy||!current||$('chat').inert)return;
  const id=current.id;
  const revision=typed && draftRevision?draftRevision:current.revision;
  beginWrite();
  try{
    await request('cases/'+id+'/'+mode,{text,revision});
    $('text').value='';
    draftRevision='';
    desk=mode==='take'||(desk&&mode==='desk');
  }catch(e){
    notice(e.message);
    draftRevision='';
  }finally{
    busy=false;
    await refresh(id);
    if(!desk&&canReply(current)&&typed)$('text').focus();
  }
}
function reset(){
  clearTimeout(debounce);
  debounce=null;
  offset=0;
  $('list').scrollTop=0;
  refresh('first');
}
function clearFilters(){
  for(const key of filterKeys)$(key).value='';
}
$('list').onclick=e=>{
  const b=e.target.closest('button');
  if(!b||busy||debounce)return;
  showConversation();
  refresh(b.dataset.id);
};
$('chatHead').onclick=e=>{
  const button=e.target.closest('button');
  if(button?.dataset.mode)action(button.dataset.mode);
  if(button?.dataset.info)document.body.classList.add('showActivity');
};
$('back').onclick=()=>document.body.classList.remove('showChat','showActivity');
$('returnChat').onclick=showConversation;
$('quick').onclick=e=>{if(e.target.tagName==='BUTTON')action('message',e.target.textContent)};
$('switch').onclick=()=>{desk=!desk;compose()};
$('text').oninput=()=>{if(!$('text').value)draftRevision='';else if(!draftRevision)draftRevision=current.revision};
$('compose').onsubmit=e=>{
  e.preventDefault();
  if(!canReply(current))return;
  if(desk)action(assisted[$('template').value]?'assist':'desk',$('template').value);
  else if($('text').value.trim())action('message',$('text').value,true);
};
$('text').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();$('compose').requestSubmit()}
};
for(const key of ['status','lang','reason'])$(key).oninput=reset;
$('q').oninput=()=>{
  clearTimeout(debounce);
  debounce=setTimeout(reset,180);
};
$('more').onclick=()=>{
  $('advanced').hidden=!$('advanced').hidden;
  $('more').classList.toggle('on');
  $('more').setAttribute('aria-expanded',String(!$('advanced').hidden));
};
$('clear').onclick=()=>{clearFilters();reset()};
$('handoff').onclick=()=>{
  const active=$('status').value==='Human';
  clearFilters();
  if(!active)$('status').value='Human';
  reset();
};
for(const [id,step] of [['next',50],['prev',-50]])$(id).onclick=()=>{
  offset+=step;
  $('list').scrollTop=0;
  refresh('first');
};
$('scorecard').onclick=()=>$('report').showModal();
$('practice').onclick=()=>{
  $('newReason').value=$('reason').value||'CUSTOMER_NOT_REACHABLE';
  $('newLang').value=$('lang').value||'en';
  $('newChat').showModal();
};
$('cancel').onclick=()=>$('newChat').close();
$('practiceForm').onsubmit=async e=>{
  e.preventDefault();
  if(busy)return;
  beginWrite();
  $('newChat').close();
  let focus=current?.id||'first';
  try{
    const result=await request('practice',{reason:$('newReason').value,lang:$('newLang').value});
    clearFilters();
    offset=0;
    $('list').scrollTop=0;
    focus=result.id;
    showConversation();
  }catch(e){notice(e.message)}
  finally{busy=false;await refresh(focus)}
};
function poll(){
  if(!busy&&!document.hidden&&!activeRead&&!debounce)refresh(current?.id||'first',true);
}
refresh();
setInterval(poll,4000);
document.addEventListener('visibilitychange',poll);
