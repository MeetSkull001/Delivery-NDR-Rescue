const id=location.hash.slice(1);
const $=name=>document.getElementById(name);
const clock=new Intl.DateTimeFormat('en-IN',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'});
let revision='', cursor=0, sending=false, read=null, draftRevision='', closed=false;
function note(text,error=false){
  $('note').textContent=text;
  $('note').classList.toggle('error',error);
}
function draw(chat){
  const messages=$('messages');
  const follow=messages.scrollHeight-messages.scrollTop-messages.clientHeight<60;
  if(chat.after===0)messages.replaceChildren();
  for(const item of chat.events){
    const bubble=document.createElement('div');
    bubble.className='bubble '+item.who;
    const sender=document.createElement('b');
    sender.textContent=item.who==='Customer'?'You':item.who;
    const time=document.createElement('small');
    time.textContent=clock.format(item.at*1000);
    bubble.append(sender,item.text,time);
    messages.append(bubble);
  }
  if(follow||sending)messages.scrollTop=messages.scrollHeight;
  revision=chat.revision;
  cursor=chat.cursor;
  closed=!['Waiting','Confirm','Human'].includes(chat.status);
  $('entry').hidden=closed;
  $('stop').hidden=chat.stopped;
  $('brand').textContent=chat.brand+' · Delivery';
  note(chat.stopped?'Messages stopped':['Writing','Retry'].includes(chat.status)?'Pending TMS confirmation':closed?'Chat closed': 'Mock data only · Times in IST');
}
async function loadChat(){
  const controller=read=new AbortController();
  try{
    if(!/^[a-f0-9]{24}$/.test(id))throw Error();
    const query=new URLSearchParams({since:revision,after:cursor});
    const response=await fetch('/api/chat/'+id+'?'+query,{signal:controller.signal});
    if(!response.ok)throw Error();
    if(response.status===204)return;
    const chat=await response.json();
    if(controller===read)draw(chat);
  }catch(e){
    if(controller.signal.aborted)return;
    note('Chat unavailable. Reconnecting…',true);
    revision='';
  }finally{
    if(controller===read)read=null;
    controls();
  }
}
function controls(){
  $('send').disabled=$('text').disabled=sending||closed||!revision;
  $('stop').disabled=sending;
}
async function send(stop=false){
  const text=stop?'STOP':$('text').value.trim();
  if(sending||!text||(!stop&&(closed||!revision)))return;
  read?.abort();
  sending=true;
  controls();
  try{
    const response=await fetch('/api/cases/'+id+'/message',{
      method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({text,revision:draftRevision||revision})
    });
    await loadChat();
    if(response.status===409){
      note('Chat changed. Check the latest proposal before sending again.',true);
    }else if(!response.ok){
      throw Error();
    }else{
      $('text').value='';
    }
    draftRevision='';
  }catch{
    note('Unable to confirm sending. Check the chat before retrying.',true);
  }finally{
    sending=false;
    controls();
    if(!closed)$('text').focus();
  }
}
$('stop').onclick=()=>send(true);
$('compose').onsubmit=e=>{e.preventDefault();send()};
$('text').oninput=()=>{if(!$('text').value)draftRevision='';else if(!draftRevision)draftRevision=revision};
$('text').onkeydown=e=>{
  if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){
    e.preventDefault();
    $('compose').requestSubmit();
  }
};
function poll(){if(!sending&&!read&&!document.hidden)loadChat()}
loadChat();
setInterval(poll,2000);
document.addEventListener('visibilitychange',poll);
window.addEventListener('hashchange',()=>location.reload());
