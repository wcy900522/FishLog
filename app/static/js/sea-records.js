(() => {
  const $ = id => document.getElementById(id);
  const status = $('catch-status'), list = $('catch-list');
  let offset = 0;
  async function load(next) {
    const prev = $('catch-prev'), more = $('catch-next'), retry = $('catch-retry');
    prev.disabled = more.disabled = retry.disabled = true;
    list.replaceChildren(); status.textContent = '正在读取记录…';
    try {
      const data = await apiFetch('/api/sea/records?offset='+next);
      offset = next;
      for (const row of data.items) {
        const card=document.createElement('article'), title=document.createElement('h2');
        const summary=document.createElement('p'), link=document.createElement('a');
        card.className='sea-panel';
        title.textContent=row.name+(row.publish_status==='archived'?' · 已归档':'');
        summary.textContent=[row.fishing_date,row.species,row.quantity!=null?row.quantity+' 尾':'',
          row.weight!=null?row.weight+' kg':'',row.approved?'公开审核已通过':row.consent?'待审核':'仅本人'].filter(Boolean).join(' · ');
        link.href='/logs/'+row.id+'/edit'; link.textContent='编辑记录'; card.append(title,summary,link);
        if (row.consent) {
          const revoke=document.createElement('button'); revoke.type='button'; revoke.className='btn btn-secondary'; revoke.textContent='撤回公开授权';
          revoke.onclick=async()=>{revoke.disabled=true;try{await apiFetch('/api/logs/'+row.id+'/publication?consent=false',{method:'PUT'});await load(offset);}
            catch(error){status.textContent=error.message;revoke.disabled=false;}};
          card.append(revoke);
        }
        const photos=document.createElement('button');photos.type='button';photos.className='btn btn-secondary';photos.textContent='照片授权';
        const photoList=document.createElement('div');
        photos.onclick=async()=>{
          photos.disabled=true;
          try{const rows=await apiFetch('/api/sea/records/'+row.id+'/photos');photoList.replaceChildren();
            if(!rows.length)photoList.textContent='暂无可授权照片';
            rows.forEach((photo,i)=>{const toggle=document.createElement('button');toggle.type='button';toggle.className='btn btn-secondary';
              toggle.textContent='照片 '+(i+1)+(photo.consent?' · 撤回授权':' · 允许审核后公开');
              toggle.onclick=async()=>{toggle.disabled=true;try{await apiFetch('/api/media/'+photo.key+'/consent?granted='+(!photo.consent),{method:'PUT'});await photos.onclick();}
                catch(error){status.textContent=error.message;toggle.disabled=false;}};photoList.append(toggle);});
          }catch(error){status.textContent=error.message;}finally{photos.disabled=false;}
        };
        card.append(photos,photoList);list.append(card);
      }
      status.textContent=data.items.length?'第 '+(offset/24+1)+' 页':'暂无海钓记录。';
      prev.hidden=!offset;more.hidden=!data.has_more;retry.hidden=true;
    } catch(error) {
      status.textContent=error.message;retry.hidden=false;
    } finally {prev.disabled=more.disabled=retry.disabled=false;}
  }
  $('catch-prev').onclick=()=>load(Math.max(0,offset-24)); $('catch-next').onclick=()=>load(offset+24); $('catch-retry').onclick=()=>load(offset);
  if(localStorage.getItem('token')) load(0); else redirectToLogin('登录后查看我的海钓记录');
})();
