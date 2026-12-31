(function(){
 'use strict';
 const $=id=>document.getElementById(id);
 const number=v=>typeof v==='number'&&Number.isFinite(v);
 const fmt=(v,u='')=>number(v)?`${v.toFixed(1)}${u?' '+u:''}`:'暂无数据';
 const time=t=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(t*1000);
 const date=t=>new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(t*1000);
 const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const fields=[['wave_height','有效波高','m','fa-water'],['wave_period','波浪周期','s','fa-wave-square'],['wind_speed_10m','风速','km/h','fa-wind'],['wind_gusts_10m','阵风','km/h','fa-wind'],['sea_surface_temperature','海表温度','°C','fa-temperature-half'],['ocean_current_velocity','海流速度','m/s','fa-arrows-left-right']];
 let data=null,rows=[],controller=null,revision=0,position=null,fallbackRegion=null,locationRevision=0,timeline=null;
 let spotRecords=[],referenceRegions=[],directoryRequest=null,directoryRevision=0;
 const SEA_LABELS={bohai:'渤海',northern_yellow_sea:'黄海北部',yellow_sea:'黄海',east_china_sea:'东海',south_china_sea:'南海'};
 const SEA_ORDER=['bohai','northern_yellow_sea','yellow_sea','east_china_sea','south_china_sea'];
 const LEGACY_PROVINCES={liaoning:'辽宁',hebei:'河北',tianjin:'天津'};
 const cleanProvince=v=>String(v||'').trim().replace(/(壮族自治区|自治区|特别行政区|省|市)$/,'');
 const coordinates=(lat,lon)=>`${Math.abs(lat).toFixed(2)}°${lat<0?'S':'N'} / ${Math.abs(lon).toFixed(2)}°${lon<0?'W':'E'}`;
 function finishLocation(){ $('marineLocate').disabled=false;$('marineLocate').innerHTML='<i class="fas fa-location-crosshairs" aria-hidden="true"></i>使用当前位置'; }
 function locate(){
  const hint=$('marineLocationStatus');
  if(!window.isSecureContext){hint.textContent='请使用 HTTPS 打开本站，再使用手机定位。也可以手动选择海岸区域。';return;}
  if(!navigator.geolocation){hint.textContent='这个浏览器不支持定位，请手动选择海岸区域。';return;}
  const own=++locationRevision;
  $('marineLocate').disabled=true;$('marineLocate').textContent='正在定位…';
  hint.textContent='请允许浏览器使用位置，正在获取当前位置…';
  const fail=error=>{
   if(own!==locationRevision)return;
   finishLocation();
   hint.textContent=({1:'定位权限未开启，请在浏览器的站点设置中允许位置访问，或手动选择海岸区域。',2:'暂时无法获取位置，请检查手机定位服务与网络，或手动选择海岸区域。',3:'定位超时，请到信号较好的地方重试，或手动选择海岸区域。'})[error.code]||'定位失败，请重试或手动选择海岸区域。';
  };
  try{navigator.geolocation.getCurrentPosition(result=>{
   if(own!==locationRevision)return;
   finishLocation();
   const {latitude,longitude,accuracy}=result.coords;
   if(!number(latitude)||!number(longitude)||Math.abs(latitude)>90||Math.abs(longitude)>180){fail({code:2});return;}
   if(!number(accuracy)||accuracy<0||accuracy>5000){hint.textContent='当前定位误差较大，暂不查询附近海况。请开启精确定位后重试，或手动选择海岸区域。';return;}
   position={latitude:Number(latitude.toFixed(2)),longitude:Number(longitude.toFixed(2))};
   fallbackRegion=null;
   window.marineTidePosition=position;window.marineTideRegion=null;
   const select=$('marineRegion');
   if(!select.querySelector('option[value="current_position"]'))select.add(new Option('当前位置附近','current_position'));
   select.value='current_position';
   hint.textContent=`已定位，设备报告误差约 ${Math.round(accuracy)} 米。查询位置：${coordinates(position.latitude,position.longitude)}；已取约公里精度。`;
   load();
  },fail,{enableHighAccuracy:true,timeout:12000,maximumAge:60000});}catch(_){fail({code:2});}
 }
 function direction(v,flow=false){if(!number(v))return '暂无数据';const names=['北','东北','东','东南','南','西南','西','西北'];return `${flow?'流向':'来自'}${names[Math.round(v/45)%8]} · ${Math.round(v)}°`;}
 function selectHour(index,immediate=false){
  const row=rows[index]; if(!row)return;
  $('marineTime').value=String(index);$('marineTime').setAttribute('aria-valuetext',time(row.time));$('selectedHour').textContent=time(row.time)+' · 北京时间';
  $('marineOverviewTime').textContent = time(row.time)+' · 北京时间';
  const keyFields = ['wave_height','wind_speed_10m'];
  const metric = ([key,label,unit,icon]) => `<div class="marine-metric"><i class="fas ${icon}" aria-hidden="true"></i><span>${label}</span><strong class="${number(row[key]) ? '' : 'is-missing'}">${fmt(['wind_speed_10m','wind_gusts_10m'].includes(key)&&number(row[key])?row[key]*3.6:row[key],unit)}</strong></div>`;
  $('marineKey').innerHTML = fields.filter(([key]) => keyFields.includes(key)).map(metric).join('');
  $('marineCurrent').innerHTML = fields.filter(([key]) => !keyFields.includes(key)).map(metric).join('');
  updateGraphSelection(index);
  const details=[['风向',direction(row.wind_direction_10m)],['波浪方向',direction(row.wave_direction)],['海流方向',direction(row.ocean_current_direction,true)],['风浪高度',fmt(row.wind_wave_height,'m')],['涌浪高度',fmt(row.swell_wave_height,'m')],['涌浪周期',fmt(row.swell_wave_period,'s')],['气温',fmt(row.temperature_2m,'°C')],['降水',fmt(row.precipitation,'mm')],['海平面气压',fmt(row.pressure_msl,'hPa')],['能见度',number(row.visibility)?fmt(row.visibility/1000,'km'):'暂无数据'],['涌浪方向',direction(row.swell_wave_direction)]];
  $('marineDetails').innerHTML=details.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('');
  timeline?.select(index,immediate);
  if(!immediate)window.AnglrMotion?.arrive($('marineCurrent'));
 }
 function updateGraphSelection(index) {
  const marker = $('waveMarker');
  if (!marker) return;
  const row = rows[index];
  const hasHeight = number(row.wave_height);
  marker.hidden = !hasHeight;
  $('waveReading').textContent = time(row.time)+' · '+fmt(row.wave_height,'m');
  if (hasHeight) {
   marker.style.left = (index / Math.max(1,rows.length-1) * 100)+'%';
   marker.style.bottom = (row.wave_height / Number(marker.dataset.max) * 100)+'%';
  }
 }
 function graph() {
  const values = rows.map(row => row.wave_height).filter(number);
  if (!values.length) {
   $('marinePlot').textContent = '这个日期暂无有效波高数据。';
   return;
  }
  const max = Math.max(.5, Math.ceil(Math.max(...values)*10)/10);
  let path = '', connected = false;
  const dots = [];
  rows.forEach((row,index) => {
   if (!number(row.wave_height)) { connected=false; return; }
   const x = 100 * index / Math.max(1,rows.length-1);
   const y = 100 * (1-row.wave_height/max);
   path += (connected ? 'L' : 'M')+x.toFixed(2)+','+y.toFixed(2)+' ';
   if (!connected && !number(rows[index+1]?.wave_height)) dots.push(`<span class="wave-sample" style="left:${x}%;top:${y}%"></span>`);
   connected = true;
  });
  $('marinePlot').innerHTML = `<div class="wave-graph" role="img" aria-label="有效波高趋势，详细数值见逐小时读数">
   <div class="wave-axis"><span>${fmt(max,'m')}</span><span>0 m</span></div>
   <div class="wave-field"><svg class="marine-plot" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
    <path d="${path}" vector-effect="non-scaling-stroke"/></svg>${dots.join('')}
    <span id="waveMarker" data-max="${max}" hidden></span></div>
   <div class="wave-times"><span>${escape(time(rows[0].time))}</span><span>${escape(time(rows[rows.length-1].time))}</span></div></div>
   <p class="wave-reading">所选时刻 <span id="waveReading"></span></p>`;
 }
 function chooseDay(day){
  rows=(data?.hourly||[]).filter(r=>date(r.time)===day);
  $('marineTime').disabled=!rows.length;$('marineTime').max=String(Math.max(0,rows.length-1));
  $('marineChart').innerHTML=rows.map((r,i)=>`<button class="marine-hour" type="button" data-index="${i}" aria-pressed="false"><time datetime="${new Date(r.time*1000).toISOString()}">${escape(time(r.time))}</time><span class="marine-hour__label"><i class="fas fa-water" aria-hidden="true"></i> 有效波高</span><strong>${fmt(r.wave_height,'m')}</strong><small>风 ${fmt(number(r.wind_speed_10m)?r.wind_speed_10m*3.6:null,'km/h')}</small></button>`).join('');
  const now=Date.now()/1000;let index=rows.findIndex(r=>r.time>=now);if(index<0)index=rows.length-1;timeline?.refresh(Math.max(index,0));graph();selectHour(Math.max(index,0),true);
  document.querySelectorAll('[data-day]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.day===day)));
 }
 function clear(){document.dispatchEvent(new Event('marinechange'));data=null;rows=[];$('marineTime').disabled=true;['marineKey','marineOverviewTime','marineCurrent','marineDetails','marineChart','marinePlot','marineDates','marineGrid','marineUpdated','selectedHour'].forEach(id=>$(id).replaceChildren());timeline?.refresh();}
 async function load(){
  controller?.abort();controller=new AbortController();const own=++revision;clear();
  $('marineStatus').textContent='正在获取风浪与天气预报…';$('marineRefresh').disabled=true;
  const region=$('marineRegion').value;
  const spot=syncSelectedSpot();
  $('marinePlaceHeading').textContent = spot?.name || $('marineRegion').selectedOptions[0]?.textContent || '选择海岸或钓点';
  if((spot&&!position&&!fallbackRegion)||!region){$('marineStatus').textContent='该地点暂缺有效坐标，请补充定位信息或选择地区参考。';$('marineRefresh').disabled=false;return;}
  const located=(region==='current_position'||region.startsWith('spot:'))&&position;
  const forecastRegion=spot?fallbackRegion:region;
  const label=spot?.name||$('marineRegion').selectedOptions[0]?.textContent||'所选区域';
  const params=new URLSearchParams(located?{latitude:position.latitude,longitude:position.longitude,days:3}:{region:forecastRegion,days:3});
  try{
   if(region!=='current_position'){try{localStorage.setItem('anglr.marine.region',region)}catch(_){}}
   const r=await fetch('/api/weather/marine/'+(located?'position':'forecast')+'?'+params,{signal:controller.signal});
   if(!r.ok)throw Error('海况暂时无法获取，请稍后重试。');const result=await r.json();if(own!==revision)return;
   data=result;
   const coverageMessage=data.marine_coverage==='grid_too_far'?`返回的海洋网格距离查询位置约 ${fmt(data.marine_grid_distance_km,'km')}，无法代表附近海况。请手动选择目标海岸区域。`:data.marine_coverage==='unknown_grid'?'无法确认海洋预报网格位置，暂不展示附近海况。':null;
   $('marineGrid').textContent=Object.entries(data.grid_points||{}).filter(([,p])=>p&&number(p.latitude)&&number(p.longitude)).map(([k,p])=>`${k==='marine'?'海洋':'天气'}预报网格：${coordinates(p.latitude,p.longitude)}`).join('；')+(located&&number(data.marine_grid_distance_km)?`；海洋网格距查询位置约 ${fmt(data.marine_grid_distance_km,'km')}`:'')+'。网格距离不代表距海岸的距离，也不保证与具体钓位属于同一海域。';
   if(!Array.isArray(data.hourly)||!data.hourly.length){$('marineStatus').textContent=`${label}：${coverageMessage||'天气和海况服务暂时不可用。当前没有可展示的预报，请稍后重试。'}`;return;}
   $('marineStatus').textContent=`${label} · `+(coverageMessage?coverageMessage+' 以下仅展示可获取的天气。':data.status==='ok'?'区域模型预报 · 非岸边实测':!data.marine_available?'当前位置或所选区域暂无可用海洋预报，可能不在海洋模型覆盖水域内，或数据暂时不可用。以下仅展示天气。':'天气暂不可用，已显示海洋预报。');
   $('marineUpdated').textContent='获取于 '+new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(data.retrieved_at))+'（北京时间）';
   const days=[...new Set(data.hourly.map(r=>date(r.time)))];
   $('marineDates').innerHTML=days.map(d=>`<button type="button" class="chip" data-day="${d}" aria-pressed="false">${d}</button>`).join('');
   const today=date(Date.now()/1000);chooseDay(days.includes(today)?today:days[0]);
  }catch(e){if(e.name!=='AbortError'&&own===revision){clear();$('marineStatus').textContent='海况暂时无法获取，请稍后重试。';}}
  finally{if(own===revision)$('marineRefresh').disabled=false;}
 }
 function spotReady(spot){return spot&&spot.coordinate_crs==='WGS84'&&spot.coordinates_verified===true&&number(spot.latitude)&&number(spot.longitude)&&Math.abs(spot.latitude)<=90&&Math.abs(spot.longitude)<=180;}
 function queryPosition(spot){
  if(spotReady(spot))return {latitude:spot.latitude,longitude:spot.longitude};
  const ref=spot?.area_reference;
  if(spot?.location_accuracy==='area_reference'&&ref&&number(ref.latitude)&&number(ref.longitude))return {latitude:ref.latitude,longitude:ref.longitude};
  return null;
 }
 function syncSelectedSpot(){
  const spot=spotRecords.find(s=>'spot:'+s.id===$('marineRegion').value);
  $('marineSpotInfo').replaceChildren();
  fallbackRegion=null;
  window.marineTideRegion=null;
  if(!spot){
   if($('marineRegion').value!=='current_position'){
    position=null;window.marineTidePosition=null;
    const regionMeta=referenceRegions.find(r=>r.id===$('marineRegion').value);
    $('marineLocationStatus').textContent=regionMeta?`${regionMeta.province} · ${regionMeta.name}（${regionMeta.sea}区域海况参考）`:'以下为所选地区的海况参考。';
   }
   return null;
  }
  const detailHref=spot.is_own&&spot.publish_status!=='published'?`/spots/${Number(spot.id)}?mine=1#fishingEnvironment`:`/spots/${Number(spot.id)}#fishingEnvironment`;
  $('marineSpotInfo').innerHTML=SpotCatalog.summary(spot)+`<a href="${detailHref}">查看同一钓点资料与天气 ↗</a>`;
  position=queryPosition(spot);
  if(position){
   window.marineTidePosition=position;
   const reference=spot.location_accuracy==='area_reference'||spot.catalog_data?.coordinate_accuracy==='area_reference';
   $('marineLocationStatus').textContent=spot.name+' · '+(reference?'区域参考':'钓点已保存坐标')+'：'+coordinates(position.latitude,position.longitude);
  }else if(spot.fallback_region_id&&referenceRegions.some(r=>r.id===spot.fallback_region_id)){
   position=null;window.marineTidePosition=null;
   fallbackRegion=spot.fallback_region_id;window.marineTideRegion=fallbackRegion;
   $('marineLocationStatus').textContent=`${spot.name} · 暂用所属沿海区域参考（${spot.fallback_region_name||spot.fallback_region_id}）查询海况。`;
  }else{
   position=null;window.marineTidePosition=null;$('marineLocationStatus').textContent=spot.name+'的定位资料尚不足，暂不能查询该位置的海况。请补充定位信息或选择地区参考。';
  }
  return spot;
 }
 function matchesScope(item,scope){
  if(!scope)return true;
  if(scope.startsWith('province:'))return cleanProvince(item.province)===scope.slice(9);
  if(LEGACY_PROVINCES[scope])return cleanProvince(item.province)===LEGACY_PROVINCES[scope];
  const area=item.sea_area||item.fallback_sea_area||'';
  if(scope==='yellow_sea')return area==='yellow_sea'||area==='northern_yellow_sea';
  return area===scope;
 }
 function populateScopeOptions(){
  const select=$('marineSea'),previous=select.value;
  select.replaceChildren(new Option('全部沿海地点',''));
  const seaGroup=document.createElement('optgroup');seaGroup.label='按海域筛选';
  for(const code of SEA_ORDER)seaGroup.append(new Option(code==='bohai'?'环渤海':SEA_LABELS[code],code));
  select.append(seaGroup);
  const provinces=[];
  for(const item of [...referenceRegions,...spotRecords]){
   const prov=cleanProvince(item.province);
   if(prov&&!provinces.includes(prov))provinces.push(prov);
  }
  if(provinces.length){
   const provGroup=document.createElement('optgroup');provGroup.label='按沿海省市筛选';
   for(const prov of provinces)provGroup.append(new Option(prov,'province:'+prov));
   select.append(provGroup);
  }
  select.value=[...select.options].some(o=>o.value===previous)?previous:'';
 }
 function regionLabel(row){
  return row.name.startsWith(row.province)?row.name:`${row.province} · ${row.name}`;
 }
 function spotLabel(spot){
  const city=spot.city&&!spot.name.includes(spot.city.replace(/市$/,''))?` · ${spot.city}`:'';
  const suffix=spot.is_own&&spot.publish_status!=='published'?'（我的钓点）':spot.location_accuracy==='area_reference'?' · 区域参考':spotReady(spot)?'':spot.fallback_region_id?' · 区域参考':' · 定位待补充';
  return `${spot.name}${city}${suffix}`;
 }
 function renderPlaces(preferred){
  const select=$('marineRegion'),previous=preferred||select.value;
  const scope=$('marineSea').value,type=$('marinePlaceType').value;
  const matching=spotRecords.filter(s=>matchesScope(s,scope)&&(!type||s.location_type===type));
  const matchingRegions=referenceRegions.filter(r=>matchesScope(r,scope));
  select.replaceChildren();
  if(matching.length){
   const group=document.createElement('optgroup');group.label=`海钓钓点 · 已同步 ${matching.length} 个`;
   for(const spot of matching)group.append(new Option(spotLabel(spot),'spot:'+spot.id));
   select.append(group);
  }
  const bySea=new Map();
  for(const row of matchingRegions){
   const seaName=row.sea||'沿海参考';
   if(!bySea.has(seaName))bySea.set(seaName,[]);
   bySea.get(seaName).push(row);
  }
  for(const [seaName,list] of bySea){
   const group=document.createElement('optgroup');group.label=`沿海城市参考 · ${seaName}`;
   for(const row of list)group.append(new Option(regionLabel(row),row.id));
   select.append(group);
  }
  const options=[...select.options];
  const defaultValue=options.some(o=>o.value===previous)?previous:matchingRegions.some(r=>r.id==='qinhuangdao')&&!scope?'qinhuangdao':matching.length?'spot:'+matching[0].id:matchingRegions[0]?.id||'';
  select.value=defaultValue;
  $('marineDirectoryStatus').textContent=`已同步 ${matching.length} 个海钓钓点 · ${matchingRegions.length} 个沿海城市与海域参考，与钓点列表保持一致。`;
 }
 async function refreshDirectory(preferred){
  directoryRequest?.abort();directoryRequest=new AbortController();const own=++directoryRevision;
  try{
   let token;try{token=localStorage.getItem('token')}catch(_){}
   const headers=token?{Authorization:'Bearer '+token}:{};
   const response=await fetch('/api/weather/marine/spots',{signal:directoryRequest.signal,headers});
   if(!response.ok)throw Error();
   const payload=await response.json();
   if(own!==directoryRevision)return false;
   spotRecords=Array.isArray(payload?.spots)?payload.spots:[];
   populateScopeOptions();
   renderPlaces(preferred);return true;
  }catch(error){
   if(own===directoryRevision&&error.name!=='AbortError')$('marineDirectoryStatus').textContent='钓点资料暂时无法同步，点击更新海况重试；已载入的沿海城市参考仍可使用。';
   return false;
  }
 }
 async function loadSeaSpot(id){
  try{
   if(!/^\d+$/.test(id)) throw Error();
   const response=await fetch('/api/sea/spots/'+id,{cache:'no-store'});
   if(!response.ok) throw Error();
   const spot=await response.json();
   spotRecords=spotRecords.filter(row=>String(row.id)!==id);
   spotRecords.push(spot);populateScopeOptions();renderPlaces('spot:'+id);
   return true;
  }catch(_){
   clear();position=null;fallbackRegion=null;window.marineTidePosition=null;window.marineTideRegion=null;
   spotRecords=spotRecords.filter(row=>String(row.id)!==id);
   renderPlaces();$('marineRegion').value='';$('marineSpotInfo').replaceChildren();
   $('marineLocationStatus').textContent='';$('marinePlaceHeading').textContent='所选地点不可用';
   $('marineStatus').textContent='该地点暂无公开海况位置，请选择其他地区。';
   return false;
  }
 }
 async function init(){
  const select=$('marineRegion');
  const query=new URLSearchParams(location.search);
  const seaId=query.get('sea_spot');
  for(const [key,value] of Object.entries(SpotCatalog.types))$('marinePlaceType').add(new Option(value[0],key));
  const change=()=>{
   ++locationRevision;finishLocation();position=null;fallbackRegion=null;window.marineTidePosition=null;window.marineTideRegion=null;
   select.querySelector('option[value="current_position"]')?.remove();
   $('marineLocationStatus').textContent='已切换到所选地点。';void load();
  };
  $('marineLocate').addEventListener('click',locate);select.addEventListener('change',change);
  for(const id of ['marineSea','marinePlaceType'])$(id).addEventListener('change',()=>{renderPlaces();change();});
  $('marineRefresh').addEventListener('click',async()=>{
   if(seaId && select.value==='spot:'+seaId){
    if(await loadSeaSpot(seaId)) await load();
    return;
   }
   if(select.value!=='current_position')await refreshDirectory();
   await load();
  });
  $('marineDates').addEventListener('click',e=>{const b=e.target.closest('[data-day]');if(b)chooseDay(b.dataset.day)});
  timeline=new AnglrTimeline($('marineChart'),{previous:$('marineEarlier'),next:$('marineLater'),onSelect:selectHour});
  $('marineTime').addEventListener('input',e=>selectHour(Number(e.target.value)));
  select.disabled=true;$('marineRefresh').disabled=true;$('marineLocate').disabled=true;
  try{
   const r=await fetch('/api/weather/marine/regions');if(!r.ok)throw Error();referenceRegions=(await r.json()).regions||[];
  }catch(_) { $('marineStatus').textContent='地区参考列表暂不可用，将尝试加载公开钓点。'; }
  populateScopeOptions();
  let remembered='qinhuangdao';try{remembered=localStorage.getItem('anglr.marine.region')||remembered}catch(_){}
  const preferred=seaId?'spot:'+seaId:query.get('spot')?'spot:'+query.get('spot'):query.get('region')||remembered;
  renderPlaces(preferred);await refreshDirectory(preferred);
  const spotId=seaId||query.get('spot');
  if(seaId && !await loadSeaSpot(seaId)){
   select.disabled=false;finishLocation();$('marineRefresh').disabled=false;return;
  }
  if(!seaId&&spotId&&/^\d+$/.test(spotId)&&!spotRecords.some(s=>String(s.id)===spotId)){
   try{
    let token;try{token=localStorage.getItem('token')}catch(_){}
    const r=await fetch('/api/spots/'+spotId,{headers:token?{Authorization:'Bearer '+token}:{}});if(!r.ok)throw Error();const spot=await r.json();
    if(!['saltwater','brackish'].includes(spot.water_environment)&&spot.water_type!=='sea'&&!spot.sea_area&&!SpotCatalog.types[spot.location_type])throw Error();
    spotRecords=spotRecords.filter(s=>String(s.id)!==spotId);spotRecords.push(spot);populateScopeOptions();renderPlaces('spot:'+spotId);
   }catch(_){clear();$('marinePlaceHeading').textContent='所选地点不可用';$('marineStatus').textContent='所选地点不存在、尚未公开或不适用海况，请选择其他地点。';select.disabled=false;finishLocation();$('marineRefresh').disabled=false;return;}
  }
  const lat=Number(query.get('latitude')),lon=Number(query.get('longitude'));
  if(!spotId&&query.has('latitude')&&query.has('longitude')&&query.get('latitude').trim()&&query.get('longitude').trim()&&number(lat)&&number(lon)&&Math.abs(lat)<=90&&Math.abs(lon)<=180){
   position={latitude:lat,longitude:lon};fallbackRegion=null;window.marineTidePosition=position;window.marineTideRegion=null;
   select.add(new Option(query.get('name')||'所选位置','current_position'));select.value='current_position';
   $('marineLocationStatus').textContent='使用所选位置查询：'+coordinates(lat,lon);
  }
  select.disabled=false;finishLocation();await load();
  window.addEventListener('pagehide',()=>{++revision;++directoryRevision;++locationRevision;controller?.abort();directoryRequest?.abort();});
 }
 document.addEventListener('DOMContentLoaded',init);
})();
