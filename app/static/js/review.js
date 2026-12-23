(() => {
 'use strict';
 const $=id=>document.getElementById(id),root='/api/admin/review';let offset=0,mediaOffset=0,generation=0;
 const names={pending_review:'待审核',verified:'已核验',published:'已公开',archived:'已归档',unknown:'待核实',confirmed_fishing:'可作钓',conditional_fishing:'有条件开放',restricted:'限制开放',prohibited:'禁止作钓'};
 const node=(tag,text)=>{const el=document.createElement(tag);if(text!==undefined)el.textContent=text;return el;};
 async function run(fn){try{await fn();}catch(e){$('reviewStatus').textContent=e.message;$('reviewStatus').focus();}}
 const button=(text,fn)=>{const b=node('button',text);b.type='button';b.className='btn btn-secondary';b.onclick=()=>run(async()=>{b.disabled=true;try{await fn();}finally{b.disabled=false;}});return b;};
 const req=(path,method='GET',body)=>apiFetch(root+path,{method,...(body?{headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
 function form(title,fields,submit){
   const el=node('form');el.className='card card-body';el.append(node('h3',title));
   for(const f of fields){const label=node('label',f.label),input=node(f.options?'select':f.type==='textarea'?'textarea':'input');input.className='form-control';input.name=f.name;
     if(f.options){for(const [value,text] of f.options)input.append(new Option(text,value));}else input.type=f.type||'text';
     input.required=!!f.required;if(f.step)input.step=f.step;if(f.value!=null)input.value=f.value;label.append(input);el.append(label);
   }
   const save=node('button','保存');save.className='btn btn-primary';el.append(save);el.onsubmit=e=>{e.preventDefault();run(async()=>{save.disabled=true;try{await submit(Object.fromEntries(new FormData(el)));$('reviewStatus').textContent='已保存';}finally{save.disabled=false;}});};return el;
 }
 async function spots(){const seq=++generation;const q=$('reviewSearch').elements.q.value.trim();const data=await req('/spots?'+new URLSearchParams({q,offset}));if(seq!==generation)return;
   const summary=$('reviewResultsSummary');
   if(summary)summary.textContent='本页 '+data.items.length+' 个地点 · '+data.items.filter(item=>item.status==='pending_review').length+' 项待审核';
   $('reviewSpots').replaceChildren(...data.items.map(s=>button(s.name+' · '+(names[s.status]||s.status),()=>edit(s.id))));$('reviewPrev').disabled=!offset;$('reviewNext').disabled=!data.has_more;
 }
 async function edit(id){
   const d=await req('/spots/'+id),box=$('positionEditor');box.replaceChildren(node('h2',d.name));
   box.append(node('p','资料：'+(names[d.publish_status]||d.publish_status)+' · 准入：'+(names[d.fishing_status]||d.fishing_status)+' · 地图：'+(d.public_position?(d.public_position.accuracy==='point'?'点位授权':'区域参考授权')+'，到期 '+d.public_position.expires_at:'尚未授权')));
   const manage=node('a','编辑资料与发布状态 →');manage.href=d.is_sea?'/admin/sea':'/admin/spot-catalog';box.append(manage);
   if(d.public_position)box.append(button('撤回地图位置',async()=>{await req('/spots/'+id+'/public-position','DELETE');await edit(id);}));
   if(d.publish_status==='archived'){box.append(node('p','归档地点保留历史资料，不再开放导航。'));return;}
   box.append(form('1. 补充资料来源',[
     {name:'kind',label:'来源类别',options:[['official','官方'],['operator','经营者'],['open_data','公开数据'],['community','钓友记录'],['unverified','未核实线索']]},
     {name:'title',label:'来源名称',required:true},{name:'url',label:'来源链接',type:'url',required:true},{name:'notes',label:'说明',type:'textarea'}
   ],async data=>{await req('/spots/'+id+'/sources','POST',data);await edit(id);}));
   if(!d.sources.length){box.append(node('p','先添加真实来源，再核验位置和准入。'));return;}
   const sources=d.sources.map(s=>[s.id,s.title+' · '+s.kind]);
   const history=node('ul');for(const v of d.verifications)history.append(node('li',v.subject+' · '+v.result+' · '+v.notes));box.append(history);
   box.append(form('2. 记录核验结论',[
     {name:'source_id',label:'依据来源',options:sources},{name:'subject',label:'核验项目',options:[['identity','地点身份'],['position','坐标'],['access','准入'],['boarding','登船资格']]},
     {name:'result',label:'结论',options:[['verified','已核验'],['unverified','未核实'],['restricted','限制开放'],['closed','已关闭']]},{name:'notes',label:'核验说明',type:'textarea',required:true}
   ],async data=>{data.source_id=Number(data.source_id);await req('/spots/'+id+'/verifications','POST',data);await edit(id);}));
   box.append(form('更新作钓准入状态',[{name:'fishing_status',label:'准入状态',options:[['unknown','待核实'],['confirmed_fishing','可作钓'],['conditional_fishing','有条件开放'],['restricted','限制开放'],['prohibited','禁止作钓']]},{name:'reason',label:'依据与说明',required:true,type:'textarea'}],async data=>{await req('/spots/'+id+'/access','PUT',data);await edit(id);}));
   const pos=d.private_position||{};
   const coords=[{name:'source_id',label:'坐标来源',options:sources},{name:'latitude',label:'纬度（WGS84）',type:'number',step:'any',required:true,value:pos.latitude??''},{name:'longitude',label:'经度（WGS84）',type:'number',step:'any',required:true,value:pos.longitude??''}];
   box.append(form('3. 登记有来源的实际点位（内部）',coords,async data=>{await req('/spots/'+id+'/private-position','PUT',{...data,source_id:Number(data.source_id),coordinate_crs:'WGS84'});await edit(id);}));
   box.append(form('4. 授权公开地图位置',[
     ...coords,{name:'accuracy',label:'展示精度',options:[['area_reference','区域参考（不开放导航）'],['point','实际作钓点（须核验准入和坐标）']]},
     {name:'expires_at',label:'授权到期时间',type:'datetime-local',required:true}
   ],async data=>{await req('/spots/'+id+'/public-position','PUT',{...data,source_id:Number(data.source_id),expires_at:new Date(data.expires_at).toISOString()});await edit(id);}));
   box.append(node('p','区域参考与实际点位分别审核。公开地图不等于地点已发布；过期、受限或撤回的位置不会开放导航。'));
 }
 async function media(){const kind=$('mediaKind').value,data=await req('/media?'+new URLSearchParams({kind,offset:mediaOffset}));
   $('reviewMedia').replaceChildren(...data.items.map(item=>{const card=node('article'),a=node('a','查看授权原图');a.href=item.url;
     const img=node('img');img.src=item.url;img.alt='待审核图片';img.style.cssText='max-width:180px;max-height:140px;object-fit:contain';a.prepend(img);
     card.append(a,node('p',item.approved?'已审核':'待审核'),button(item.approved?'撤下图片':'核准图片',async()=>{await apiFetch('/api/media/'+item.key+'/review?approved='+(!item.approved),{method:'PUT'});await media();}));return card;}));
   if(!data.items.length)$('reviewMedia').append(node('p','暂无已授权图片'));$('mediaPrev').disabled=!mediaOffset;$('mediaNext').disabled=!data.has_more;
 }
 $('reviewSearch').onsubmit=e=>{e.preventDefault();offset=0;run(spots);};$('reviewPrev').onclick=()=>{offset=Math.max(0,offset-24);run(spots);};$('reviewNext').onclick=()=>{offset+=24;run(spots);};
 $('mediaLoad').onclick=()=>{mediaOffset=0;run(media);};$('mediaPrev').onclick=()=>{mediaOffset=Math.max(0,mediaOffset-24);run(media);};$('mediaNext').onclick=()=>{mediaOffset+=24;run(media);};$('mediaKind').onchange=()=>{mediaOffset=0;run(media);};
 run(async()=>{const me=await apiFetch('/api/auth/me');if(!me.is_admin)throw Error('需要管理员权限');$('reviewWorkspace').hidden=false;$('reviewStatus').textContent='按资料、位置和图片分别审核。';await spots();const metrics=await req('/weather');$('weatherHealth').textContent=metrics.sample_count?'最近 '+metrics.sample_count+' 次请求：中位等待 '+metrics.p50_seconds+' 秒，95% 请求在 '+metrics.p95_seconds+' 秒内返回；正在刷新 '+metrics.active_requests+' 处天气。':'服务重启后尚无天气请求。';const id=new URLSearchParams(location.search).get('spot');if(id&&/^\d+$/.test(id))await edit(id);});
})();
