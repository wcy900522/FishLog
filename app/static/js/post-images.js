/* Shared ordered upload queue and full-image viewer. No third-party dependency. */
(() => {
 'use strict';
 const safe = url => {try {const u=new URL(url,location.origin);return ['http:','https:','blob:'].includes(u.protocol)?u.href:'';}catch{return '';}};
 const esc = value => String(value).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 class ImageManager {
  constructor({input,preview,existing=[],zone}) {
   this.listeners=[];this.listen=(target,type,handler)=>{target.addEventListener(type,handler);this.listeners.push(()=>target.removeEventListener(type,handler));};this.input=input;this.preview=preview;this.existingImages=[...new Set(existing)];this.removedImageIds=new Set();this.items=this.existingImages.map(url=>({id:crypto.randomUUID(),url,existing:true,status:'success'}));this.removed=[];this.active=0;this.locked=false;this.destroyed=false;
   this.onChange=()=>{this.add(input.files);input.value='';};this.listen(input,'change',this.onChange);
   this.onClick=e=>{if(e.target.tagName==='IMG'){const box=e.target.closest('[data-image-id]');view(this.items.map(x=>x.preview||x.url).filter(Boolean),this.items.findIndex(x=>x.id===box.dataset.imageId));return;}const b=e.target.closest('button[data-action]');if(!b||this.locked)return;const i=this.items.find(x=>x.id===b.dataset.id);if(b.dataset.action==='undo')this.undo();else if(i){if(b.dataset.action==='remove')this.remove(i);if(b.dataset.action==='retry'){i.status='pending';this.pump();}if(b.dataset.action==='prev')this.move(i.id,-1);if(b.dataset.action==='next')this.move(i.id,1);this.render();}};
   this.listen(preview,'click',this.onClick);
   this.listen(preview,'dragstart',e=>{const item=e.target.closest('[data-image-id]');if(item&&!this.locked)e.dataTransfer.setData('text/anglr-image',item.dataset.imageId);});
   this.listen(preview,'dragover',e=>e.preventDefault());
   this.listen(preview,'drop',e=>{e.preventDefault();if(this.locked)return;const id=e.dataTransfer.getData('text/anglr-image');const target=e.target.closest('[data-image-id]');if(id&&target){const a=this.items.findIndex(x=>x.id===id),b=this.items.findIndex(x=>x.id===target.dataset.imageId);if(a>=0&&b>=0)this.items.splice(b,0,this.items.splice(a,1)[0]);this.render();}});
   if(zone){this.listen(zone,'dragover',e=>e.preventDefault());this.listen(zone,'drop',e=>{e.preventDefault();if(e.dataTransfer.files.length)this.add(e.dataTransfer.files);});}
   this.listen(window,'pagehide',event=>event.persisted?this.suspend():this.destroy());this.listen(window,'pageshow',event=>{if(event.persisted&&!this.destroyed){this.suspended=false;for(const item of this.items)if(item.file&&!item.url&&!item.preview)item.preview=URL.createObjectURL(item.file);this.unlock();this.pump();}});this.render();
  }
  get newImages(){return this.items.filter(x=>!x.existing);}
  get imageOrder(){return this.items.map(x=>x.url||x.id);}
  add(files){
   if(this.locked||this.destroyed||this.suspended)return;
   for(const file of files||[]){
    if(this.items.length>=9){this.notice='最多 9 张，已保留原有照片';break;}
    const key=[file.name,file.size,file.lastModified].join(':');
    if(this.items.some(x=>x.key===key)){this.notice='已跳过重复选择的照片';continue;}
    if(!['image/jpeg','image/png','image/webp'].includes(file.type)||file.size>5*1024*1024){this.notice='仅支持 5MB 以内 JPG、PNG、WebP';continue;}
    this.items.push({id:crypto.randomUUID(),file,key,preview:URL.createObjectURL(file),status:'pending',existing:false});
   }
   this.render();this.pump();
  }
  remove(item){
   item.controller?.abort();item.controller=null;this.items=this.items.filter(x=>x!==item);if(item.existing)this.removedImageIds.add(item.url);
   if(item.preview){URL.revokeObjectURL(item.preview);item.preview=null;}if(item.status==='uploading')item.status='pending';
   this.removed.push(item);this.notice='已移除，保存前可撤销';this.render();this.pump();
  }
  undo(){
   if(this.items.length>=Math.max(9,this.existingImages.length)){this.notice='请先腾出图片位置';this.render();return;}
   const item=this.removed.pop();if(!item)return;if(this.items.some(x=>(item.key&&x.key===item.key)||(item.url&&x.url===item.url))){this.notice='该照片已在列表中，无需重复恢复';this.render();return;}if(item.file&&!item.url)item.preview=URL.createObjectURL(item.file);
   if(item.existing)this.removedImageIds.delete(item.url);this.items.push(item);this.notice='已恢复到末尾，可调整顺序';this.render();this.pump();
  }
  move(id,delta){const a=this.items.findIndex(x=>x.id===id),b=a+delta;if(a>=0&&b>=0&&b<this.items.length)this.items.splice(b,0,this.items.splice(a,1)[0]);this.render();}
  pump(){
   if(this.destroyed||this.suspended)return;
   for(const item of this.items){if(this.active>=2)break;if(item.status!=='pending')continue;
    item.status='uploading';item.controller=new AbortController();const controller=item.controller;this.active++;
    const data=new FormData();data.append('image',item.file);const timer=setTimeout(()=>controller.abort(),45000);
    apiFetch('/api/forum/images',{method:'POST',body:data,headers:{'Upload-Id':item.id},signal:controller.signal})
     .then(result=>{if(!this.destroyed&&this.items.includes(item)&&item.controller===controller&&!controller.signal.aborted){item.url=result.url;item.status='success';if(item.preview){URL.revokeObjectURL(item.preview);item.preview=null;}}})
     .catch(error=>{if(!this.destroyed&&!this.suspended&&this.items.includes(item)&&item.controller===controller){item.status='failed';item.error=error.name==='AbortError'?'上传超时，请重试':error.message;}})
     .finally(()=>{clearTimeout(timer);this.active--;this.render();this.pump();});
   }
   this.render();
  }
  async ready(){
   this.locked=true;this.input.disabled=true;this.render();this.pump();
   while(this.items.some(x=>['pending','uploading'].includes(x.status))){if(this.destroyed||this.suspended)throw Error('页面已离开，请返回后重试');await new Promise(r=>setTimeout(r,80));}
   if(this.items.some(x=>x.status==='failed')){this.unlock();throw Error('部分照片未上传，请单张重试或移除后保存');}
   return this.items.map(x=>x.url);
  }
  changes(){return {existing:[...this.existingImages],added:this.newImages.map(x=>x.url),removed:[...this.removedImageIds],order:this.items.map(x=>x.url)};}
  unlock(){this.locked=false;this.input.disabled=false;this.render();}
  suspend(){this.suspended=true;for(const x of this.items){x.controller?.abort();x.controller=null;if(x.status==='uploading')x.status='pending';if(x.preview){URL.revokeObjectURL(x.preview);x.preview=null;}}}
  destroy(){this.destroyed=true;this.suspend();this.listeners.forEach(off=>off());this.listeners=[];this.removed=[];}
  render(){
   if(this.destroyed||this.suspended)return;
   const labels={pending:'等待上传',uploading:'上传中',success:'已就绪',failed:'上传失败'};
   this.preview.innerHTML=this.items.map((x,i)=>`<div class="image-item" data-image-id="${x.id}" draggable="${!this.locked}"><img src="${esc(safe(x.preview||x.url))}" alt="照片 ${i+1}"><button type="button" class="image-remove" data-action="remove" data-id="${x.id}" aria-label="删除照片 ${i+1}" ${this.locked?'disabled':''}>×</button><span class="image-state" role="status">${i===0?'封面 · ':''}${labels[x.status]}</span>${x.status==='failed'?`<button type="button" data-action="retry" data-id="${x.id}">重试</button><small>${esc(x.error||'')}</small>`:''}<div class="image-sort"><button type="button" data-action="prev" data-id="${x.id}" aria-label="照片 ${i+1} 前移" ${i===0||this.locked?'disabled':''}>←</button><button type="button" data-action="next" data-id="${x.id}" aria-label="照片 ${i+1} 后移" ${i===this.items.length-1||this.locked?'disabled':''}>→</button></div></div>`).join('')+`<p class="image-notice" role="status">${esc(this.notice||'可多次添加照片，拖动或用箭头排序，第一张作为封面。')}${this.removed.length?'<button type="button" data-action="undo">撤销移除</button>':''}</p>`;
  }
 }
 function thumbnails(urls){const all=(urls||[]).filter(x=>safe(x));return all.length?`<div class="post-thumbnails">${all.slice(0,3).map((url,i)=>`<span><img src="${esc(safe(url))}" alt="帖子照片 ${i+1}" loading="lazy" decoding="async" width="132" height="99">${i===2&&all.length>3?`<b>+${all.length-3}</b>`:''}</span>`).join('')}</div>`:'';}
 let viewer;
 // Post bodies are escaped plain text. Only ordered attachments form a gallery.
 function gallery(urls){
  const result=new Set();
  for(const raw of Array.isArray(urls)?urls:[]){
   if(typeof raw!=='string'||!raw.trim()||!safe(raw))continue;
   const url=new URL(safe(raw));
   if(!['http:','https:'].includes(url.protocol)||url.username||url.password)continue;
   if(url.origin===location.origin){
    const local=url.pathname.match(/^\/(?:api\/forum\/thumbnails|static\/uploads\/forum)\/(\d+_[a-f0-9]{32}\.(?:jpg|png|webp))$/);
    if(!local)continue;
    url.pathname='/static/uploads/forum/'+local[1];url.search='';
   }else if(!/\.(?:jpe?g|webp|png|gif|avif)$/i.test(url.pathname))continue;
   url.hash='';result.add(url.href);
  }
  return [...result];
 }
 function view(urls,index=0,detail=''){
  urls=urls.filter(x=>safe(x));if(!urls.length)return;
  if(viewer){viewer.close();viewer.cleanup();}
  const dialog=document.createElement('dialog');viewer=dialog;dialog.className='post-image-viewer';dialog.setAttribute('aria-label','帖子照片预览');
  dialog.innerHTML='<button type="button" data-close aria-label="关闭预览">×</button><img alt=""><footer><button type="button" data-prev aria-label="上一张">←</button><span role="status"></span><button type="button" data-next aria-label="下一张">→</button></footer>';
  const photo=dialog.querySelector('img');
  const fallback=document.createElement('a');
  fallback.textContent=detail?'图片加载失败，查看帖子详情':'图片加载失败';
  if(detail)fallback.href=detail;
  fallback.hidden=true;photo.after(fallback);
  photo.onerror=()=>{photo.style.display='none';fallback.hidden=false;};
  if(urls.length===1) for(const button of dialog.querySelectorAll('[data-prev],[data-next]'))button.hidden=true;
  const y=scrollY,focus=document.activeElement,overflow=document.body.style.overflow;
  document.body.append(dialog);document.body.style.overflow='hidden';
  const show=()=>{
   index=(index+urls.length)%urls.length;
   photo.style.display='';fallback.hidden=true;
   photo.src=safe(urls[index]);photo.alt=`照片 ${index+1} / ${urls.length}`;
   dialog.querySelector('span').textContent=`${index+1} / ${urls.length}`;
  };
  dialog.querySelector('[data-close]').onclick=()=>dialog.close();dialog.querySelector('[data-prev]').onclick=()=>{index--;show();};dialog.querySelector('[data-next]').onclick=()=>{index++;show();};
  dialog.addEventListener('keydown',e=>{if(e.key==='ArrowLeft'){index--;show();}if(e.key==='ArrowRight'){index++;show();}});
  let start;dialog.addEventListener('touchstart',e=>{start=e.touches[0].clientX;},{passive:true});dialog.addEventListener('touchend',e=>{const d=e.changedTouches[0].clientX-start;if(Math.abs(d)>50){index+=d<0?1:-1;show();}},{passive:true});
  let cleaned=false;dialog.cleanup=()=>{if(cleaned)return;cleaned=true;document.body.style.overflow=overflow;dialog.remove();if(viewer===dialog)viewer=null;focus?.focus({preventScroll:true});window.scrollTo(0,y);};dialog.addEventListener('close',dialog.cleanup,{once:true});show();dialog.showModal();
 }
 document.addEventListener('click',e=>{const a=e.target.closest('[data-post-image]');if(!a)return;e.preventDefault();const links=[...a.closest('.post-gallery').querySelectorAll('[data-post-image]')];view(links.map(x=>x.href),links.indexOf(a));});
 window.AnglrPostImages={ImageManager,thumbnails,view,safe,gallery};
})();
