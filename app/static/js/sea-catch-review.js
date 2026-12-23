(() => {
  const panel=document.getElementById('sea-catch-review'), list=panel.querySelector('ul'), info=panel.querySelector('article');
  const status=panel.querySelector('[role="status"]'), prev=panel.querySelector('[data-prev]'), next=panel.querySelector('[data-next]');
  let offset=0, generation=0, urls=[];
  function clear(){
    generation++;info.replaceChildren();
    for(const url of urls) URL.revokeObjectURL(url);
    urls=[];
  }
  function action(text,fn){
    const b=document.createElement('button');b.type='button';b.className='btn btn-secondary';b.textContent=text;
    b.onclick=async()=>{b.disabled=true;try{await fn();}catch(e){status.textContent=e.message;}finally{b.disabled=false;}};
    return b;
  }
  async function inspect(id){
    clear();const revision=generation;
    const doc=await apiFetch((panel.dataset.root||'/api/admin/sea/catches')+'/'+id);
    if(revision!==generation)return;
    const details=document.createElement('dl'), p=doc.item.sea_profile||{}, r=doc.item;
    const pairs=[['作钓时间（UTC）',r.fishing_at],['时长（分钟）',r.duration],['原记鱼种',r.species],
      ['标准鱼种',(p.species||[]).map(s=>s.name).join('、')],['数量',r.quantity],['总重（kg）',r.weight],['作钓方式',p.method],
      ['水深（米）',p.depth_m],['假饵',p.lure],['钓组',p.rig],['潮汐资料',r.tide],['潮汐来源',p.tide_source],
      ['气温',r.temperature],['风速',r.wind_speed],['气压',r.pressure]];
    for(const [label,value] of pairs){if(value==null||value==='')continue;
      const term=document.createElement('dt'), val=document.createElement('dd');term.textContent=label;val.textContent=value;details.append(term,val);}
    info.append(details);
    for(const photo of doc.photos){
      const response=await fetch(photo.url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')},cache:'no-store'});
      if(!response.ok)throw Error('无法读取审核图片');
      const blob=await response.blob();if(revision!==generation)return;
      const url=URL.createObjectURL(blob);urls.push(url);
      const image=document.createElement('img');image.src=url;image.alt='待核对的鱼获照片';image.style.maxWidth='12rem';
      info.append(image,action(photo.approved?'撤下图片':'核准图片',async()=>{
        await apiFetch('/api/media/'+photo.key+'/review?approved='+(!photo.approved),{method:'PUT'});await inspect(id);}));
    }
    info.append(...[true,false].map(approved=>action(approved?'通过公开审核':'撤下公开记录',async()=>{
      await apiFetch('/api/logs/'+id+'/publication/review?'+new URLSearchParams({approved,version:doc.version}),{method:'PUT'});await load(offset);})));
  }
  async function load(start){
    clear();const revision=generation;
    try{const data=await apiFetch((panel.dataset.root||'/api/admin/sea/catches')+'?offset='+start);
      if(revision!==generation)return; offset=start;list.replaceChildren();
      for(const row of data.items){const li=document.createElement('li');li.append(action(row.name+' · '+row.date+(row.approved?' · 已通过':' · 待审核'),()=>inspect(row.id)));list.append(li);}
      status.textContent=data.items.length?'选择一条记录查看公开内容。':'暂无已获作者授权的记录。';
      prev.disabled=!offset;next.disabled=!data.has_more;
    }catch(e){status.textContent=e.message;}
  }
  prev.onclick=()=>load(Math.max(0,offset-24));next.onclick=()=>load(offset+24);
  panel.ontoggle=()=>{if(panel.open)load(0);else clear();};
})();
