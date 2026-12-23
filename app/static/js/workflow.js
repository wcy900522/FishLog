(() => {
  'use strict';
  const read = key => {try{return JSON.parse(sessionStorage.getItem(key));}catch{return null;}};
  const write = (key,value) => {try{sessionStorage.setItem(key,JSON.stringify(value));}catch{}};
  const owner = () => {try{return JSON.parse(atob(localStorage.getItem('token').split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).uid;}catch{return 'guest';}};
  const draftKey = () => 'anglr.draft.'+owner()+location.pathname;
  function safeNext(raw) {
    try {const u=new URL(raw,location.origin);return u.origin===location.origin && !['/login','/register'].includes(u.pathname) ? u.pathname+u.search+u.hash : '/';}catch{return '/';}
  }
  function loginReturn() {
    const value=new URLSearchParams(location.search).get('next')||sessionStorage.getItem('anglr.return')||'/';
    sessionStorage.removeItem('anglr.return'); return safeNext(value);
  }
  function saveDraft(form) {
    const fields={};
    for(const el of form.querySelectorAll('input[id],textarea[id],select[id]')) {
      if(['password','file','hidden'].includes(el.type) || el.disabled)continue;
      fields[el.id]=el.type==='checkbox'?el.checked:el.multiple?[...el.selectedOptions].map(o=>o.value):el.value;
    }
    write(draftKey(),{fields,at:Date.now()});
  }
  function restoreDraft(form, notify=true) {
    const saved=read(draftKey()); if(!saved||Date.now()-saved.at>86400000)return false;
    for(const [id,value] of Object.entries(saved.fields)) {
      const el=form.querySelector('#'+CSS.escape(id));if(!el||el.disabled)continue;
      if(el.type==='checkbox')el.checked=value;else if(el.multiple)for(const o of el.options)o.selected=value.includes(o.value);else el.value=value;
    }
    if(notify)AnglrToast.info('已恢复未保存的内容，请核对后保存；未上传的照片需重新选择。');return true;
  }
  function connectDraft(form) {
    form.addEventListener('input',()=>saveDraft(form));form.addEventListener('change',()=>saveDraft(form));
  }
  function clearDraft(){sessionStorage.removeItem(draftKey());sessionStorage.removeItem(draftKey()+'.submission');}
  function submissionKey(payload){
    const key=draftKey()+'.submission', text=JSON.stringify(payload), saved=read(key);
    if(saved?.key)return saved.key;
    const id=crypto.randomUUID();write(key,{signature:text,key:id});return id;
  }
  async function previousSubmission(form) {
    const saved=read(draftKey()+'.submission');if(!saved)return;
    try {const result=await apiFetch('/api/logs/submission/'+saved.key);if(!result.saved)return;
      const notice=document.createElement('p'),link=document.createElement('a');notice.setAttribute('role','status');notice.textContent='上一次提交已保存。';link.href='/logs/'+result.id+'/edit';link.textContent='打开已保存记录';notice.append(link);form.prepend(notice);
      const submit=form.querySelector('[type="submit"]');if(submit){submit.disabled=true;submit.textContent='上次已保存，请打开记录继续编辑';}return true;
    }catch{/* Keep the draft; retry remains idempotent. */}
  }
  async function recordSpots(logId, selected, q='') {
    const p=new URLSearchParams({q});if(logId)p.set('log_id',logId);
    const rows=await apiFetch('/api/spots/record-options?'+p);
    if(selected&&!rows.some(s=>String(s.id)===String(selected))) {
      p.set('selected',selected);p.delete('q');rows.push(...await apiFetch('/api/spots/record-options?'+p));
    }
    return rows;
  }
  async function suggestions(){
    let recent=[];try{recent=(await apiFetch('/api/dashboard/me')).common_baits||[];}catch{}
    for(const [id,path,label] of [['equipment','/api/equipment','选择我的装备'],['bait','/api/baits','选择用饵']]) {
      const input=document.getElementById(id);if(!input)continue;
      try{let rows=await apiFetch(path+'?limit=100');if(id==='bait')rows=[...recent,...rows].filter((r,i,all)=>all.findIndex(v=>v.name===r.name)===i);if(!rows.length)continue;
        const select=document.createElement('select');select.className='form-select';select.setAttribute('aria-label',label);
        select.append(new Option(label,'',true,true));for(const r of rows)select.append(new Option(r.name,r.name));
        select.onchange=()=>{if(select.value){input.value=select.value;input.dispatchEvent(new Event('input',{bubbles:true}));}};input.after(select);
      }catch{/* Free text remains available. */}
    }
  }
  document.addEventListener('click',async e=>{
    const a=e.target.closest('a[href]');if(!a||!/^\/media\/(spots|logs|fleet)\/[a-f0-9]{32}$/.test(a.getAttribute('href')))return;
    e.preventDefault();
    const dialog=document.createElement('dialog'),close=document.createElement('button'),status=document.createElement('p');
    dialog.style.cssText='max-width:94vw;max-height:90vh;padding:1rem';close.textContent='关闭图片';close.className='btn btn-secondary';
    status.textContent='正在读取图片…';dialog.append(close,status);document.body.append(dialog);dialog.showModal();close.focus();close.onclick=()=>dialog.close();
    let url;dialog.addEventListener('close',()=>{if(url)URL.revokeObjectURL(url);dialog.remove();a.focus();});
    try{const token=localStorage.getItem('token');const response=await fetch(a.href,{headers:token?{Authorization:'Bearer '+token}:{},cache:'no-store'});
      if(!response.ok)throw Error('图片不可用或无查看权限');const blob=await response.blob();if(!dialog.isConnected)return;
      url=URL.createObjectURL(blob);const img=document.createElement('img');img.src=url;img.alt='照片原图';img.style.cssText='display:block;max-width:85vw;max-height:75vh;object-fit:contain';status.replaceWith(img);
    }catch(err){status.textContent=err.message;}
  });
  function tripInput(value=new Date()) {const date=new Date(value);return new Date(date.getTime()+8*3600000).toISOString().slice(0,16);}
  function tripParts(value) {const date=new Date(new Date(value).getTime()+8*3600000);return {year:date.getUTCFullYear(),month:date.getUTCMonth()+1,day:date.getUTCDate(),weekday:date.getUTCDay()};}
  const tripISO=value=>new Date(value+'+08:00').toISOString();
  window.AnglrWorkflow={tripInput,tripParts,tripISO,safeNext,loginReturn,saveDraft,restoreDraft,connectDraft,clearDraft,submissionKey,previousSubmission,recordSpots,suggestions,readDraft:()=>read(draftKey())};
})();
