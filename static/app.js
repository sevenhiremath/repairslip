'use strict';
const el = id => document.getElementById(id);
const fields = ['device', 'problem', 'condition', 'accessories'];
const stages = ['login', 'home', 'capture', 'saved', 'recent'];
const languageOrder = ['en-IN', 'kn-IN', 'hi-IN'];
let lang = localStorage.getItem('repairslip.language') || 'en-IN';
if (!languageOrder.includes(lang)) lang = 'en-IN';
const tr = key => words[key][languageOrder.indexOf(lang)];
let page = 'home', backPage = 'home', draft, receipt, config, target = 'summary';
let busy = false, waitingMic = false, recorder, pending, correction = false, saveRequest;
let reviewAudio, objectURL, audioExpiry, recordingTimer, recentRows = [];
const checked = new Set();
function msg(message = '', error = false) {
  el('notice').textContent = message;
  el('notice').className = error ? 'error' : '';
}
function node(tag, value, className) {
  const n = document.createElement(tag); n.textContent = value;
  if (className) n.className = className;
  return n;
}
async function api(path, method = 'GET', body, extra = {}) {
  const headers = {'X-RepairSlip':'1', ...extra};
  if (body && !(body instanceof FormData)) { headers['Content-Type'] = 'application/json'; body = JSON.stringify(body); }
  let response;
  try { response = await fetch(path, {method, headers, body}); } catch { throw Error(tr('failed')); }
  let data;
  try { data = await response.json(); } catch { throw Error(tr('failed')); }
  if (!response.ok) {
    if (response.status === 401) { page = 'login'; draw(); }
    if(data.transcript) {el('typed').value = data.transcript; el('typePanel').hidden = false;}
    const reason = response.status === 409 ? tr('stale') : /No speech|No clear/.test(data.detail || '') ? tr('emptyVoice') : data.detail;
    const err = Error(typeof reason === 'string' ? reason : tr('failed')); err.status = response.status; throw err;
  }
  return data;
}
async function task(fn) {
  if (busy || waitingMic || recorder) return;
  busy = true; controls();
  try { await fn(); } catch (e) { msg(e.message, true); }
  finally { busy = false; controls(); }
}
function clearAudio() {
  clearTimeout(audioExpiry);
  if (objectURL) URL.revokeObjectURL(objectURL);
  reviewAudio = null; objectURL = null;
  el('replay').removeAttribute('src'); el('audioPanel').hidden = true; el('retry').hidden = true;
}
function holdAudio(blob) {
  clearAudio(); reviewAudio = {blob, target, revision:draft.revision, id:draft.id};
  objectURL = URL.createObjectURL(blob); el('replay').src = objectURL; el('audioPanel').hidden = false;
  audioExpiry = setTimeout(() => {clearAudio(); msg(tr('expired'));}, 30*60*1000);
}
function chooseNext() {
  pending = null; correction = false;
  target = fields.find(k => draft.fields[k].status !== 'present' || !draft.fields[k].value) || null;
  el('typePanel').hidden = true; el('typed').value = '';
}
function renderFields() {
  el('fields').replaceChildren();
  for (const k of fields) {
    const item = draft.fields[k], wrap = node('div','','field'), top = node('div','','fieldtop');
    top.append(node('strong',tr(k)));
    const box = document.createElement('input'); box.type = 'checkbox'; box.id = 'check-'+k;
    box.checked = checked.has(k); box.dataset.available = item.status === 'present' && !!item.value ? 'yes':'no';
    box.onchange = () => {if(box.checked) checked.add(k); else checked.delete(k); controls();};
    const label = node('label','','check'); label.append(box,document.createTextNode(tr('checked'))); top.append(label);
    const value = node('p',item.value || tr(item.status === 'ambiguous' ? 'needsClarify':'needsAnswer'), 'fieldval'+(item.value?'':' missing'));
    const fix = node('button', tr('correct'), 'link'); fix.dataset.correct = k;
    fix.onclick = () => {clearAudio(); pending=null; correction=true; target=k; el('typed').value=''; el('typePanel').hidden=true; msg(); draw(); el('question').scrollIntoView({block:'nearest'});};
    wrap.append(top,value,fix); el('fields').append(wrap);
  }
}
function showReceipt(row) {
  receipt = row; page = 'saved'; clearAudio(); msg(); draw();
}
function draw() {
  document.documentElement.lang = lang.slice(0,2); el('language').value = lang;
  for(const n of document.querySelectorAll('[data-t]')) n.textContent = tr(n.dataset.t);
  for(const name of stages) el(name).hidden = page !== name;
  if(page === 'capture' && draft) {
    el('question').textContent = tr(target ? target+'Q':'readyQ');
    el('cue').textContent = tr(target==='summary'?'cue':target?'fieldCue':'readyCue');
    el('micNote').textContent = tr(!config.voice_ready?'modelMissing':config.cloud_enabled?'cloudMic':'mic');
    el('micNote').hidden = !target;
    el('record').textContent = tr(target==='summary'?'record':'recordAnswer');
    el('record').hidden = !target || !!pending;
    el('toolsRow').hidden = !target || !!pending;
    el('unknown').hidden = !!pending || !['condition','accessories'].includes(target);
    if (!el('unknown').hidden) el('unknown').textContent = tr(target==='condition'?'notInspected':'notChecked');
    el('cancelCorrection').hidden = !correction;
    el('proposal').hidden = !pending;
    if(pending) {el('oldValue').textContent = draft.fields[target].value || tr('needsAnswer'); el('newValue').textContent = pending.value;}
    el('transcriptPanel').hidden = !draft.transcript; el('transcript').textContent = draft.transcript;
    renderFields();
  }
  if(page === 'saved' && receipt) {
    el('receiptNumber').textContent = receipt.number;
    el('receiptDate').textContent = new Date(receipt.created*1000).toLocaleString(lang);
    el('receiptFields').replaceChildren();
    for(const k of fields) el('receiptFields').append(node('dt',tr(k)),node('dd',receipt.fields[k].value));
  }
  if(page === 'recent') {
    el('empty').hidden = !!recentRows.length; el('recentList').replaceChildren();
    for(const row of recentRows) {const btn = node('button','','receiptrow'); btn.append(node('span',row.number+' · '+row.fields.device.value),node('small',new Date(row.created*1000).toLocaleDateString(lang))); btn.onclick=()=>showReceipt(row); el('recentList').append(btn);}
  }
  controls();
}
function controls() {
  const lock = busy || waitingMic || !!recorder, frozen = lock || !!saveRequest;
  for(const id of ['start','another','signIn','print','back','recentButton','language','useText','typeButton','audioFile','typed','cancelCorrection','accept','again','unknown','retry']) el(id).disabled = frozen;
  el('recentButton').hidden = page==='login';
  for(const btn of document.querySelectorAll('[data-correct]')) btn.disabled = frozen || !!pending;
  for(const box of document.querySelectorAll('.check input')) box.disabled = frozen || !!pending || correction || box.dataset.available !== 'yes';
  el('record').disabled = busy || waitingMic || !!saveRequest || !config?.voice_ready;
  el('save').textContent = tr(saveRequest?'retrySave':'save');
  el('save').disabled = lock || (!saveRequest && (checked.size !== 4 || !!pending || correction));
  el('count').textContent = checked.size+' / 4';
}
async function openDraft() {
  draft = await api('/api/drafts','POST'); checked.clear(); clearAudio(); saveRequest = null; pending = null; correction = false; target = 'summary';
  page = 'capture'; sessionStorage.setItem('repairslip.draft',draft.id);
  el('typed').value = ''; el('typePanel').hidden=true; msg(); draw();
}
function finishInput(data, selected) {
  if(selected === 'summary') {draft = data; checked.clear(); chooseNext();}
  else {pending = {value:data.fields[selected].value, revision:data.revision};}
  el('typePanel').hidden = true; el('typed').value = ''; el('retry').hidden = true; msg(); draw();
}
async function sendAudio() {
  const a = reviewAudio; if(!a) return;
  const form = new FormData(); form.append('audio',a.blob,'voice-note');form.append('revision',a.revision);form.append('language',lang);form.append('target',a.target);form.append('preview',a.target !== 'summary');
  msg(tr('working')); el('retry').hidden = false;
  const result = await api('/api/drafts/'+a.id+'/audio','POST',form); finishInput(result,a.target);
}
async function startRecord() {
  if(recorder) {if(recorder.state==='recording') recorder.stop(); return;}
  if(busy || waitingMic || !target) return;
  if(!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {msg(tr('noMic'),true);return;}
  waitingMic=true; controls(); let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true}});
    const type = ['audio/webm;codecs=opus','audio/mp4','audio/webm'].find(t=>MediaRecorder.isTypeSupported(t));
    const active = new MediaRecorder(stream,type?{mimeType:type}:undefined); recorder=active;
    const chunks=[]; let discarded=false;
    const started=Date.now();
    active.ondataavailable = e=>{if(e.data.size) chunks.push(e.data);};
    el('discard').onclick = ()=>{discarded=true; if(active.state==='recording') active.stop();};
    active.onerror = ()=>{discarded=true; msg(tr('noMic'),true); if(active.state==='recording')active.stop(); stream.getTracks().forEach(t=>t.stop());};
    active.onstop = ()=>{
      clearInterval(recordingTimer);stream.getTracks().forEach(t=>t.stop());recorder=null;
      el('record').classList.remove('recording');el('discard').hidden=true;draw();
      if(discarded) {msg();return;}
      holdAudio(new Blob(chunks,{type:active.mimeType})); task(sendAudio);
    };
    active.start(); el('record').classList.add('recording');el('discard').hidden=false;
    const tick=()=>{const secs=Math.floor((Date.now()-started)/1000);el('record').textContent=tr('stop')+' · '+secs+'s';if(secs>=25 && active.state==='recording')active.stop();};
    tick();recordingTimer=setInterval(tick,200);msg(tr('listening'));
  } catch {if(stream) stream.getTracks().forEach(t=>t.stop());recorder=null;msg(tr('noMic'),true);}
  finally {waitingMic=false;controls();}
}
async function acceptProposal() {
  const values=Object.fromEntries(fields.map(k=>[k,draft.fields[k].value])); values[target]=pending.value;
  draft=await api('/api/drafts/'+draft.id,'PATCH',{revision:pending.revision,values});
  checked.delete(target); chooseNext();msg();draw();
}
async function save() {
  if(!saveRequest) {
    saveRequest={id:draft.id,key:crypto.randomUUID(),body:{revision:draft.revision,reviewed:Object.fromEntries(fields.map(k=>[k,checked.has(k)]))}};
    sessionStorage.setItem('repairslip.save',JSON.stringify(saveRequest));
  }
  msg(tr('saving'));
  try {
    const r=await api('/api/drafts/'+saveRequest.id+'/confirm','POST',saveRequest.body,{'Idempotency-Key':saveRequest.key});
    saveRequest=null;sessionStorage.removeItem('repairslip.save');sessionStorage.removeItem('repairslip.draft');showReceipt(r);
  } catch(e) {if(e.status && e.status < 500) {saveRequest=null;sessionStorage.removeItem('repairslip.save');}throw e;}
}
async function init() {
  config=await api('/api/config');
  if(!config.authenticated){page='login';draw();return;}
  const id=sessionStorage.getItem('repairslip.draft');
  if(id){
    try {draft=await api('/api/drafts/'+id);const stored=JSON.parse(sessionStorage.getItem('repairslip.save')||'null');
      if(stored?.id===id) {saveRequest=stored;page='capture';chooseNext();draw();await save();return;}
      if(draft.state==='review'){page='capture';if(draft.transcript || fields.some(k=>draft.fields[k].value))chooseNext();draw();return;}
    }catch(e){if(e.status!==404)throw e;}
    sessionStorage.removeItem('repairslip.draft');
  }
  page='home';draw();
}
el('language').onchange=()=>{lang=el('language').value;localStorage.setItem('repairslip.language',lang);draw();};
el('start').onclick=el('another').onclick=()=>task(openDraft);
el('record').onclick=startRecord;el('retry').onclick=()=>task(sendAudio);
el('audioFile').onchange=e=>{const f=e.target.files[0];if(!f)return;holdAudio(f);e.target.value='';task(sendAudio);};
el('typeButton').onclick=()=>{el('typePanel').hidden=!el('typePanel').hidden;if(!el('typePanel').hidden)el('typed').focus();};
el('useText').onclick=()=>task(async()=>{const text=el('typed').value.trim();if(!text)throw Error(tr('enter'));const k=target;msg(tr('preparing'));const data=await api('/api/drafts/'+draft.id+'/text','POST',{text,target:k,revision:draft.revision,preview:k!=='summary'});finishInput(data,k);});
el('unknown').onclick=()=>{pending={value:tr(target==='condition'?'notInspected':'notChecked'),revision:draft.revision};el('typePanel').hidden=true;draw();};
el('accept').onclick=()=>task(acceptProposal);el('again').onclick=()=>{pending=null;el('typed').value='';msg();draw();};el('cancelCorrection').onclick=()=>{clearAudio();chooseNext();msg();draw();};
el('save').onclick=()=>task(save);el('print').onclick=()=>window.print();
el('recentButton').onclick=()=>task(async()=>{recentRows=await api('/api/receipts');if(page!=='recent')backPage=page;page='recent';msg();draw();});
el('back').onclick=()=>{page=backPage;msg();draw();};
el('signIn').onclick=()=>task(async()=>{await api('/api/login','POST',{password:el('password').value});el('password').value='';await init();});
window.addEventListener('pagehide',()=>{clearAudio();if(recorder?.state==='recording')el('discard').click();});
init().catch(e=>msg(e.message,true));
