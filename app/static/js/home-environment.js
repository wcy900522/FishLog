/* Homepage presentation over existing APIs. No automatic permission or tide query. */
(() => {
 'use strict';
 const $=id=>document.getElementById(id);
 const CITY_KEY='anglr.weather.city.wgs84.v2', CACHE_KEY='anglr.weather.cache.wgs84.v4', REGION_KEY='anglr.marine.region';
 const DEFAULT_REGION='qinhuangdao';
 const FRESH=15*60*1000, MAX_CACHE=60*60*1000;
 function expiresAt(sample){
  if (sample.data.data_kind==='hourly_forecast') {
   const hour=sample.data.forecast_valid_at;
   return Math.min(sample.fetched+24*MAX_CACHE, numeric(hour)?(Number(hour)+3600)*1000:sample.fetched+MAX_CACHE);
  }
  return sample.fetched+MAX_CACHE;
 }
 const DEFAULT={name:'秦皇岛',lat:39.94,lng:119.60,source:'default'};
 const PRESETS=[DEFAULT,{name:'北京',lat:39.90,lng:116.40},{name:'上海',lat:31.23,lng:121.47},{name:'杭州',lat:30.27,lng:120.15},{name:'广州',lat:23.13,lng:113.26}];
 const COMPASS=['北','东北','东','东南','南','西南','西','西北'];
 const numeric=v=>v!==null&&v!==undefined&&String(v).trim()!==''&&typeof v!=='boolean'&&Number.isFinite(Number(v));
 const value=(n,suffix='',digits=0)=>numeric(n)?Number(n).toFixed(digits)+suffix:'未提供';
 const time=n=>new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit'}).format(new Date(n));
 const text=(id,v)=>{const el=$(id);if(el)el.textContent=v;};
 const compass=(deg,flow=false)=>{
  if(!numeric(deg))return '';
  const norm=(((Number(deg)%360)+360)%360);
  const dir=COMPASS[Math.round(norm/45)%8];
  return (flow?'流向'+dir:dir)+' '+Math.round(norm)+'°';
 };
 function marineReading(id,n,unit,digits=1){
  const el=$(id);if(!el)return;
  const ok=numeric(n);
  el.classList.toggle('is-missing',!ok);
  el.replaceChildren(document.createTextNode(ok?Number(n).toFixed(digits):'未提供'));
  if(!ok||!unit)return;
  const span=document.createElement('span');
  span.className='weather-assistant__unit';
  span.textContent=unit;
  el.append(' ',span);
 }
 const storage={get(key,session=false){try{return (session?sessionStorage:localStorage).getItem(key);}catch{return null;}},set(key,v,session=false){try{(session?sessionStorage:localStorage).setItem(key,v);}catch{}}};
 function place(raw,source='manual'){
  if(!raw||typeof raw.name!=='string'||!raw.name.trim()||!numeric(raw.lat)||!numeric(raw.lng)||Math.abs(Number(raw.lat))>90||Math.abs(Number(raw.lng))>180)return null;
  return {name:raw.name.trim().slice(0,100),lat:Number(raw.lat),lng:Number(raw.lng),source,water_type:raw.water_type,spot_id:raw.spot_id,referenceFor:raw.referenceFor};
 }
 function savedCity(){try{return place(JSON.parse(storage.get(CITY_KEY)));}catch{return null;}}
 function validWeather(data){return data&&['temperature','wind_speed','pressure','humidity'].some(k=>numeric(data[k]))||Array.isArray(data?.hourly)&&data.hourly.some(row=>numeric(row.temperature));}
 function cacheFor(location){
  try{const c=JSON.parse(storage.get(CACHE_KEY,true));const age=Date.now()-c.fetched;
   return c.key===`${location.lat},${location.lng},${location.source==='spot'||location.source==='position'?'precise':'city'}`&&validWeather(c.data)&&age>=0&&Date.now()<expiresAt(c)?c:null;
  }catch{return null;}
 }
 function pulse(el){if(!el)return;el.classList.remove('is-updated');requestAnimationFrame(()=>el.classList.add('is-updated'));}
 async function json(url,signal){
  const controller=new AbortController();const abort=()=>controller.abort();
  signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)controller.abort();
  const timer=setTimeout(abort,15000);
  try{const headers={};
   // Private pending spots are visible only to their owner/admin. Never send tokens to providers.
   if(/^\/api\/(spots|weather\/marine\/spots)(?:\/|$)/.test(url)){const token=storage.get('token');if(token)headers.Authorization='Bearer '+token;}
   const response=await fetch(url,{signal:controller.signal,headers});if(!response.ok)throw Error('request failed');return await response.json();}
  finally{clearTimeout(timer);signal?.removeEventListener('abort',abort);}
 }
 let current=DEFAULT,sample=null,weatherRequest=null,weatherRevision=0,intent=0,expiryTimer=0,referenceSpot=null;
 let recoveryTimer=0,recoveryAttempt=0;
 let homeWeather=null,homeRenderedSample=null;
 let spotRequest=null,pendingSpotId=null;
 let marineLocation=null,marineSummary=null,isDefaultRegion=false,marineAdviceTimer;
 let region='',regions=[],regionsRequest=null,coastalSpots=[],coastalSpotsLoaded=false,coastalSpotsRequest=null,marineRequest=null,marineRevision=0,marineIntent=0,searchRequest=null,searchRevision=0;
 function updateAdvice(){
  if(marineSummary) evaluateMarineRow(marineSummary,Date.now()-marineSummary.fetched>FRESH);
  if(window.AnglrHomeWeatherView){
   const wave=marineSummary&&Date.now()-marineSummary.fetched<FRESH&&numeric(marineSummary.wave_height)&&Number(marineSummary.wave_height)>=1.5;
   text('environmentMarineAdvice',wave?'海况（'+(marineLocation?.name||seaLabel())+'）：有效波高 '+value(marineSummary.wave_height,' m',1)+'，海浪较大，请关注当地预警。':'');
   return;
  }
  if(!sample)return;
  if(sample.data.status==='stale'||Date.now()-sample.fetched>=FRESH){text('environmentAdvice','缓存数据已过期，数据不足，暂无法评估；请刷新。');return;}
  let notes=AnglrEnvironmentView.advice(sample.data).join(' ');
  if(marineSummary&&Date.now()-marineSummary.fetched<FRESH&&numeric(marineSummary.wave_height)&&Number(marineSummary.wave_height)>=1.5){
   notes+=' 海况（'+(marineLocation?.name||seaLabel())+'）：有效波高 '+value(marineSummary.wave_height,' m',1)+'，海浪较大，请关注当地预警。';
  }
  text('environmentAdvice',notes);
 }
 function hourlyDrag(){
  const el=$('environmentHourly');if(!el)return;let drag=null;
  el.addEventListener('pointerdown',e=>{if(e.pointerType!=='mouse'||e.button!==0)return;drag={id:e.pointerId,x:e.clientX,left:el.scrollLeft};el.setPointerCapture(e.pointerId);el.classList.add('is-dragging');});
  el.addEventListener('pointermove',e=>{if(drag&&e.pointerId===drag.id){el.scrollLeft=drag.left+drag.x-e.clientX;e.preventDefault();}});
  const end=()=>{drag=null;el.classList.remove('is-dragging');};
  el.addEventListener('pointerup',end);el.addEventListener('pointercancel',end);el.addEventListener('lostpointercapture',end);
 }
 function homeWeatherState(view){
  const hasData=!!view.sample,failed=view.lastRequestFailed,busy=view.inFlight;
  const retry=$('environmentWeatherRetry'),showRetry=failed||view.retrying;
  const hadFocus=document.activeElement===retry;
  const card=$('environmentWeather');
  card.dataset.state=hasData?(failed?'stale':'ready'):(view.status==='error'?'error':'loading');
  card.dataset.requestState=view.status;
  card.dataset.hasData=String(hasData);
  card.dataset.fromCache=String(view.fromCache);
  if(!hasData)text('environmentCondition',view.status==='loading'?'正在获取天气':'天气暂不可用');
  $('weatherReadings').setAttribute('aria-busy',String(busy));
  retry.hidden=!showRetry;retry.disabled=busy;
  retry.setAttribute('aria-busy',String(busy&&showRetry));
  const label=busy?'正在重试':hasData?'重试':'重试获取';
  retry.setAttribute('aria-label',busy?'正在重试天气获取':'重试获取天气');
  text('environmentRefreshLabel',label);
  const title=failed&&!hasData?'天气暂时无法获取':'';
  let message=failed?(hasData?'最新天气更新失败，当前显示缓存数据。':'天气服务暂时异常，请稍后重试。'):view.message||(!hasData?'正在获取天气…':'');
  text('environmentWeatherErrorTitle',title);
  text('environmentWeatherStatus',message);
  $('environmentWeatherNotice').hidden=!message&&!showRetry;
  $('environmentWeatherNotice').dataset.error=String(failed);
  $('environmentWeatherNoticeIcon').hidden=!failed;
  if(hadFocus&&!showRetry)$('environmentCityOpen').focus({preventScroll:true});
 }
 function getHomeWeather(){
  if(!$('environmentRefreshLabel'))return null;
  if(homeWeather)return homeWeather;
  homeWeather=window.AnglrHomeWeatherRequest.create({storage,
   request:(selected,signal)=>json('/api/weather/current?'+new URLSearchParams({latitude:selected.lat,longitude:selected.lng,precise:['spot','position'].includes(selected.source),home_assistant:true}),signal),
   render:view=>{
    sample=view.sample;
    // Keep usable readings and open disclosures mounted during a background request.
    const assessmentOptions={failed:view.lastRequestFailed,loading:view.inFlight};
    if(homeRenderedSample!==sample){readings(sample?.data,assessmentOptions);homeRenderedSample=sample;}
    else window.AnglrHomeWeatherView?.renderAssessment(sample?.data,assessmentOptions);
    stamp(view.updatedAt);homeWeatherState(view);updateAdvice();
   }
  });
  return homeWeather;
 }
 function weatherState(state,message){
  if($('environmentRefreshLabel')){
   const retrying=state==='loading'&&!$('environmentWeatherRetry').hidden;
   homeWeatherState({status:state==='loading'?'loading':'error',sample:null,lastRequestFailed:state!=='loading'||retrying,inFlight:state==='loading',retrying,message});
   // Place lookup failures are distinct from weather-provider failures.
   window.AnglrHomeWeatherView?.renderAssessment({}, {loading:state==='loading',locationMessage:message});
   text('environmentWeatherStatus',message);
   text('environmentWeatherErrorTitle','');
   return;
  }
  $('environmentWeather').dataset.state=state;
  $('weatherReadings').setAttribute('aria-busy',String(state==='loading'));
  $('environmentWeatherRetry').hidden=false;$('environmentWeatherRetry').disabled=state==='loading';
  text('environmentWeatherStatus',current.source==='regional'?`${current.referenceFor}坐标待核实；以下为${current.name}地区参考，非钓点实况。${message}`:message);
 }
 function locationNotice(message){
  const el=$('environmentLocationStatus');if(el){el.textContent=message;el.hidden=!message;}
 }
 function origin(){
  text('environmentCity',current.name);
  text('weatherOrigin',current.source==='manual'?'手选地区':current.source==='position'?($('environmentRefreshLabel')?'定位地区':'定位位置'):current.source==='spot'?'钓点坐标':current.source==='regional'?'地区参考':current.source==='unverified'?'坐标待核实':'默认城市');
  text('weatherTitle',current.source==='regional'?'地区天气参考':'当前天气');
  const locationLabel=$('environmentLocationCurrent');
  if(locationLabel){
   locationLabel.textContent='当前：'+current.name+' · '+$('weatherOrigin').textContent;
   const isSpot=['spot','regional','unverified'].includes(current.source);
   for(const [button,marker,active] of [
    ['environmentLocate','environmentPositionSelected',current.source==='position'],
    ['environmentSpotOpen','environmentSpotSelected',isSpot]
   ]){
    $(marker).hidden=!active;
    if(active)$(button).setAttribute('aria-current','true');else $(button).removeAttribute('aria-current');
   }
  }
 }
 function readings(data={},assessmentOptions){
  homeRenderedSample=null;
  const temperature=$('environmentTemperature');temperature.replaceChildren(document.createTextNode(numeric(data.temperature)?Math.round(Number(data.temperature)):'—'));
  const unit=document.createElement('small');unit.textContent='°C';
  temperature.classList.toggle('is-missing',!numeric(data.temperature));
  if(numeric(data.temperature))temperature.append(unit);
  text('environmentCondition',data.weather||'天气状态未提供');
  if(window.AnglrHomeWeatherView)window.AnglrHomeWeatherView.render(data,assessmentOptions);
  else window.AnglrEnvironmentView?.render(data);
 }
 function stamp(fetched){
  const el=$('environmentWeatherTime');
  if(window.AnglrHomeWeatherView){
   if(!fetched){el.textContent='';el.removeAttribute('datetime');return;}
   const zone=window.AnglrHomeWeatherView.zoneFor(sample?.data||{});
   const day=new Intl.DateTimeFormat('zh-CN',{timeZone:zone,year:'numeric',month:'numeric',day:'numeric'});
   const today=day.format(fetched)===day.format(Date.now());
   const display=new Intl.DateTimeFormat('zh-CN',{timeZone:zone,...(today?{}:{month:'numeric',day:'numeric'}),
    hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(fetched);
   el.textContent='更新于 '+display;el.dateTime=new Date(fetched).toISOString();return;
  }
  const today=fetched&&new Date(fetched).toLocaleDateString('zh-CN')===new Date().toLocaleDateString('zh-CN');
  const display=fetched&&(today?new Intl.DateTimeFormat('zh-CN',{hour:'2-digit',minute:'2-digit'}).format(new Date(fetched)):time(fetched));
  el.textContent=fetched?($('environmentRefreshLabel')?'更新于 '+display:'获取于 '+time(fetched)):'';
  if(fetched)el.dateTime=new Date(fetched).toISOString();else el.removeAttribute('datetime');
 }
 function checkAge(){
  if(getHomeWeather()){homeWeather.checkAge();return;}
  clearTimeout(expiryTimer);if(!sample)return;
  const age=Date.now()-sample.fetched;
  const remaining=expiresAt(sample)-Date.now();
  if(remaining<=0){
   readings();stamp(null);sample=null;
   weatherState('empty','正在获取下一时段的天气。');
   if(!recoveryTimer)scheduleRecovery(weatherRevision);
   return;
  }
  if(age>=FRESH){text('environmentAdvice','缓存数据已过期，数据不足，暂无法评估；请刷新。');weatherState('stale',sample.data.data_kind==='hourly_forecast'?'显示此前获取的本时段预报，将自动更新。':'显示上次获取的天气，正在等待更新。');expiryTimer=setTimeout(checkAge,remaining+20);if(!recoveryTimer)scheduleRecovery(weatherRevision);return;}
  expiryTimer=setTimeout(checkAge,Math.min(remaining,FRESH-age)+20);
 }
 function scheduleRecovery(own,delay){
  clearTimeout(recoveryTimer);recoveryTimer=0;
  if(document.hidden)return;
  const backoff=[5000,15000,35000,90000,300000];
  const wait=Math.max(delay||0, backoff[Math.min(recoveryAttempt,backoff.length-1)]);
  recoveryAttempt++;
  recoveryTimer=setTimeout(()=>{recoveryTimer=0;if(own===weatherRevision&&!document.hidden)void loadWeather(current,'',true);},wait);
 }
 async function loadWeather(location,note='',automatic=false){
  const selected=place(location,location.source);if(!selected)return;
  if(getHomeWeather()){
   weatherRequest?.abort();++weatherRevision;
   cancelSpotLookup();referenceSpot=null;current=selected;origin();
   if(!automatic)locationNotice(note.includes('定位')?note:current.source==='regional'&&current.referenceFor?`${current.referenceFor}坐标待核实；以下为${current.name}地区参考，非钓点实况。`:'');
   return homeWeather.load(selected,{automatic});
  }
  cancelSpotLookup();
  current=selected;referenceSpot=null;origin();clearTimeout(expiryTimer);clearTimeout(recoveryTimer);recoveryTimer=0;if(!automatic)recoveryAttempt=0;sample=null;
  weatherRequest?.abort();homeWeather?.cancel();weatherRequest=new AbortController();const own=++weatherRevision;
  const cached=cacheFor(current);readings(cached?.data);stamp(cached?.fetched);
  weatherState('loading',cached?'正在更新天气；以下为上次获取的数据。':'正在获取'+current.name+'天气…');
  try{
   const data=await json('/api/weather/current?'+new URLSearchParams({latitude:current.lat,longitude:current.lng,precise:['spot','position'].includes(current.source)}),weatherRequest.signal);
   if(own!==weatherRevision)return;
   if(data.status==='unavailable'){scheduleRecovery(own,data.retry_after_seconds?data.retry_after_seconds*1000+500:undefined);if(cached){sample={...cached,data:{...cached.data,status:'stale'}};readings(sample.data);stamp(cached.fetched);weatherState('stale','更新失败，显示上次获取的数据；可重试或切换城市。');updateAdvice();checkAge();return;}readings();stamp(null);weatherState(data.refreshing?'loading':data.error_code?'error':'empty',data.refreshing?'正在获取备用天气数据，稍后自动更新。':'暂未取得这个地点的天气，页面会自动重试。');return;}
   if(!validWeather(data)){scheduleRecovery(own);readings();stamp(null);weatherState('empty','该城市暂无天气数据，请重试或切换城市。');return;}
   sample={data,fetched:Number.isFinite(Date.parse(data.retrieved_at))?Date.parse(data.retrieved_at):Date.now(),key:`${current.lat},${current.lng},${current.source==='spot'||current.source==='position'?'precise':'city'}`};
   if(current.source==='position'&&typeof data.city==='string'&&data.city.trim()){current.name=data.city.slice(0,100);origin();}
   readings(data);stamp(sample.fetched);storage.set(CACHE_KEY,JSON.stringify(sample),true);
   weatherState(data.status==='stale'?'stale':'ready',data.status==='stale'?(data.refreshing?'正在后台更新，当前显示上次获取的数据。':'更新失败，当前显示带时间的缓存数据。'):data.source==='met-norway'?'MET Norway 分时段预报，部分指标暂缺。':data.status==='partial'?'部分天气字段暂不可用；已展示可用数据，可重新获取。':note||(current.source==='default'?'默认城市，可切换。':'天气已更新。'));
   updateAdvice();
   if(data.status==='stale')scheduleRecovery(own,data.refreshing?5000:data.retry_after_seconds?data.retry_after_seconds*1000+500:undefined);else recoveryAttempt=0;
   pulse($('environmentWeather'));checkAge();
  }catch{
   if(own!==weatherRevision)return;
   scheduleRecovery(own);
   if(cached){sample={...cached,data:{...cached.data,status:'stale'}};readings(sample.data);stamp(cached.fetched);weatherState('stale','更新失败，以下为缓存数据，可能已过期。请重试。');updateAdvice();checkAge();}
   else{readings();stamp(null);weatherState('error','天气连接暂时中断，页面会自动重试。');}
  }
 }
 function position(){return new Promise((resolve,reject)=>{
  let settled=false;const end=(fn,result)=>{if(settled)return;settled=true;clearTimeout(timer);fn(result);};
  const timer=setTimeout(()=>end(reject,{code:3}),8000);
  try{navigator.geolocation.getCurrentPosition(p=>end(resolve,p),e=>end(reject,e),{enableHighAccuracy:false,timeout:7500,maximumAge:300000});}catch(e){end(reject,e);}
 });}
 async function locate(){
  const own=++intent;$('environmentLocate').disabled=true;
  locationNotice('正在获取位置…');
  cancelSpotLookup();
  // Cancel a previous location's response while obtaining a new position.
  ++weatherRevision;weatherRequest?.abort();homeWeather?.cancel();clearTimeout(recoveryTimer);recoveryTimer=0;
  try{
   if(!navigator.geolocation||!window.AnglrMap?.canPromptForLocation())throw {code:2};
   const p=await position();if(own!==intent)return;
   await loadWeather({name:'当前位置',lat:p.coords.latitude,lng:p.coords.longitude,source:'position'});
  }catch(error){
   if(own!==intent)return;
   const fallback=($('environmentRefreshLabel')&&place(current,current.source))||savedCity()||DEFAULT;
   await loadWeather(fallback,error.code===1?'定位未授权，已显示'+fallback.name+'天气，可切换城市。':'暂时无法定位，已显示'+fallback.name+'天气。');
  }finally{if(own===intent)$('environmentLocate').disabled=false;}
 }
 async function startWeather(){
  const own=++intent,manual=savedCity();
  if(manual){await loadWeather(manual);return;}
  let timer;const permission=await Promise.race([window.AnglrMap?.getLocationPermissionState()||Promise.resolve('unknown'),new Promise(resolve=>{timer=setTimeout(()=>resolve('unknown'),1200);})]).catch(()=> 'unknown');clearTimeout(timer);
  if(own!==intent)return;
  if(permission==='granted'){await locate();return;}
  // No IP-city API exists in this project. Never mislabel the default as IP location.
  await loadWeather(DEFAULT,permission==='denied'?'定位未授权，当前为默认城市，可切换城市。':'默认城市，可切换。');
 }
 function chooseCity(selected){
  const valid=place(selected);if(!valid)return;
  ++intent;$('environmentLocate').disabled=false;
  storage.set(CITY_KEY,JSON.stringify(valid));$('environmentCityDialog').close();void loadWeather(valid);
 }
 function cancelSearch(){++searchRevision;searchRequest?.abort();$('environmentCitySearch').querySelector('button').disabled=false;}
 async function searchCities(event){
  event.preventDefault();const keyword=$('environmentCityQuery').value.trim();if(!keyword)return;
  cancelSearch();const own=searchRevision;searchRequest=new AbortController();
  const button=$('environmentCitySearch').querySelector('button');button.disabled=true;
  $('environmentCityResults').replaceChildren();text('environmentSearchStatus','正在查找城市…');
  try{
   const data=await json('/api/weather/geocode?'+new URLSearchParams({keyword}),searchRequest.signal);if(own!==searchRevision)return;
   const list=(Array.isArray(data.results)?data.results:[]).map(item=>{
    const selected=place({name:item.name||item.city,lat:item.latitude,lng:item.longitude});
    if(!selected)return null;
    const detail=item.address||[item.province,item.city,item.district].filter(v=>v&&v!==selected.name).join(' · ');
    return {...selected,label:[selected.name,detail].filter(Boolean).join(' · ')};
   }).filter(Boolean).slice(0,8);
   text('environmentSearchStatus',data.error_code?(data.message||'地点服务不可用'):list.length?'选择城市或位置：':'未找到该城市，请换个名称。');
   list.forEach(item=>{const li=document.createElement('li'),b=document.createElement('button');b.type='button';b.textContent=item.label;b.addEventListener('click',()=>chooseCity(item));li.append(b);$('environmentCityResults').append(li);});
  }catch{if(own===searchRevision)text('environmentSearchStatus','城市搜索暂不可用，可重试或选择常用城市。');}
  finally{if(own===searchRevision)button.disabled=false;}
 }
 let quickChipButtons=[];
 function syncQuickRegions(){
  for(const item of quickChipButtons){
   const active=!marineLocation&&region===item.id;
   item.btn.setAttribute('aria-pressed',String(active));
   item.btn.classList.toggle('is-active',active);
  }
 }
 function renderQuickRegions(){
  const bar=$('environmentMarineQuickRegions');
  if(!bar||!regions.length)return;
  const featured=regions.filter(r=>r.featured);
  let visible=(featured.length?featured:regions).slice(0,9);
  if(region&&!visible.some(r=>r.id===region)){
   const active=regions.find(r=>r.id===region);
   if(active)visible=[active,...visible.slice(0,8)];
  }
  const ordered=[...visible].sort((a,b)=>(a.id===DEFAULT_REGION?-1:b.id===DEFAULT_REGION?1:0));
  quickChipButtons=[];
  const nodes=ordered.map(item=>{
   const btn=document.createElement('button');
   btn.type='button';
   btn.className='environment-region-chip';
   btn.textContent=item.name;
   const active=!marineLocation&&region===item.id;
   btn.setAttribute('aria-pressed',String(active));
   btn.classList.toggle('is-active',active);
   btn.addEventListener('click',()=>{
    ++marineIntent;marineLocation=null;isDefaultRegion=false;region=item.id;
    storage.set(REGION_KEY,region);renderQuickRegions();void loadMarine();
   });
   quickChipButtons.push({id:item.id,btn});
   return btn;
  });
  bar.replaceChildren(...nodes);
 }
 function setMarineAssessment(state,label,summary,detail=''){
  if(window.AnglrHomeWeatherView){
   window.AnglrHomeWeatherView.renderAdvice('environmentMarineAssessment',state,label,summary,detail);
   return;
  }
  const box=$('environmentMarineAssessment'),badge=$('environmentWaveLevel');
  if(box)box.dataset.assessment=state;
  if(badge)badge.dataset.statusBadge=state;
  text('environmentWaveLevel',label);
  text('environmentWaveBasis',summary);
 }
 function evaluateMarineRow(row,outdated){
  const wave=numeric(row.wave_height)?Number(row.wave_height):null, wind=numeric(row.wind_speed_10m)?Number(row.wind_speed_10m)*3.6:null, gust=numeric(row.wind_gusts_10m)?Number(row.wind_gusts_10m)*3.6:null, swell=numeric(row.swell_wave_height)?Number(row.swell_wave_height):null;
  const basis=[wave===null?'浪高待补充':'有效波高 '+wave.toFixed(1)+' m',wind===null?'风速待补充':'海风 '+wind.toFixed(1)+' km/h',gust===null?'阵风待补充':'阵风 '+gust.toFixed(1)+' km/h'].join(' · ');
  const sameSpot=marineLocation&&current&&marineLocation.spot_id&&marineLocation.spot_id===current.spot_id;
  const landState=sameSpot?sample?.data?.assistant?.assessment?.state:null;
  // Keep the original thresholds and precedence, retaining the triggering readings for display.
  const readings=[
   {name:'浪高',value:wave,unit:'m',severe:1.3,caution:.6},
   {name:'海风',value:wind,unit:'km/h',severe:50,caution:29},
   {name:'阵风',value:gust,unit:'km/h',severe:60,caution:35},
   {name:'涌浪',value:swell,unit:'m',severe:1.1,caution:.6}
  ];
  const risks=readings.filter(item=>item.value!==null&&item.value>=item.caution);
  const severe=risks.some(item=>item.value>=item.severe);
  const cautious=risks.length>0;
  const incomplete=[wave===null,wind===null,gust===null].some(Boolean);
  const state=severe||landState==='avoid'?'avoid':cautious||outdated||landState==='caution'?'caution':incomplete?'unknown':'good';
  const labels={avoid:'不建议出钓',caution:'谨慎出钓',good:'适宜出钓',unknown:'暂无法评估'};
  const explanation=sameSpot&&['avoid','caution'].includes(landState)?' · 同地点气象评估也提示风险，采用更谨慎结论。':' · 海况按该时段风浪判断，气温、降水及未来天气风险以气象卡为准。';
  const detail=basis+(outdated?' · 缓存数据':'');
  if(!window.AnglrHomeWeatherView){setMarineAssessment(state,labels[state],detail+explanation);return;}
  const notes=[];
  if(outdated)notes.push('预报获取时间较早');
  if(cautious)notes.push(risks.map(item=>item.name+' '+item.value.toFixed(1)+'\u00a0'+item.unit).join('、'));
  if(landState==='avoid'||landState==='caution')notes.push('同钓点天气提示风险');
  if(incomplete)notes.push('缺少'+readings.slice(0,3).filter(item=>item.value===null).map(item=>item.name).join('、')+'数据');
  if(!notes.length)notes.push('仅依据风浪');
  notes.push(outdated?'请核对最新预报':'请另查当地天气预警');
  const scope='仅供所选地点该时段参考，网格预报并非岸边实测，不作为出海安全许可。';
  const localNote=sameSpot?explanation:' · 气温、降水及未来天气风险请另查该海域当地预报。';
  setMarineAssessment(state,labels[state],notes.join('，')+'。',detail+localNote+scope);
 }
 function buildMarineTip(row){
  const wh=Number(row.wave_height),cur=Number(row.ocean_current_velocity),sst=Number(row.sea_surface_temperature);
  if(numeric(row.wave_height)&&wh>=1.2){
   return '预报有效波高偏大，建议避开低矮礁石与迎浪防波堤，优先选择内湾背风岸段。';
  }
  if(numeric(row.ocean_current_velocity)&&cur>=0.25){
   return '表层海流较活跃（'+cur.toFixed(2)+' m/s），建议适当加重铅坠控底，重点把握潮水转换口。';
  }
  if(numeric(row.sea_surface_temperature)&&sst<8){
   return '近岸表层海温偏低（'+sst.toFixed(1)+'°C），鱼群多居深水缓流处，宜把握午后回温与满潮前后窗口。';
  }
  return '结合海况评估和潮位预报判断时段，出发前核对当地预警。';
 }
 function seaTempHint(sst){
  if(!numeric(sst))return '近岸表层水温';
  const t=Number(sst);
  if(t<8)return '低温水层 · 鱼口偏慢';
  if(t<15)return '冷温水层 · 宜守底口';
  if(t<=24)return '适温水层 · 近岸活跃';
  return '水温偏高 · 宜钓早晚';
 }
 function marineState(state,message){
  $('environmentMarine').dataset.state=state;
  text('environmentMarineStatus',message);
  $('environmentMarineRetry').hidden=!['error','empty'].includes(state);
  if(state==='unselected'){
   setMarineAssessment('unknown','待选海域','选择上方沿海区域查看实时风浪与海温');
   text('environmentMarineLead','查看有效波高、海面风速、海温、涌浪与海流');
  }else if(state==='unsupported'){
   setMarineAssessment('unknown','非沿海钓点','可点击海域标签或切换海域查看近岸海况');
   text('environmentMarineLead','当前位置为内陆或区域参考，海况可独立查询');
  }else if(state==='loading'){
   setMarineAssessment('unknown','正在读取','正在同步近岸网格风浪与海温预报');
  }else if(state==='error'||state==='empty'){
   setMarineAssessment('unknown','暂不可用','未能取得该海域当前时段网格预报');
  }
 }
 function seaLabel(){const item=regions.find(r=>r.id===region);return item?item.name:'已选海域';}
 function activeRegionMeta(payloadRegion){
  return payloadRegion||regions.find(r=>r.id===region)||null;
 }
 async function loadMarine(){
  clearTimeout(marineAdviceTimer);
  marineRequest?.abort();marineSummary=null;updateAdvice();marineRequest=new AbortController();const own=++marineRevision;
  syncQuickRegions();
  text('environmentMarineTime','');
  const useCoords=marineLocation&&numeric(marineLocation.lat)&&numeric(marineLocation.lng);
  const queryRegion=marineLocation?.fallback_region||region;
  $('environmentMarineLink').href=marineLocation?'/marine?'+new URLSearchParams(marineLocation.spot_id?{spot:marineLocation.spot_id}:useCoords?{latitude:marineLocation.lat,longitude:marineLocation.lng,name:marineLocation.name}:{region:queryRegion}):region?'/marine?'+new URLSearchParams({region}):'/marine';
  const meta=activeRegionMeta();
  text('environmentSea',marineLocation?.name||(region?(meta?.name||seaLabel()):'未选择海域'));
  text('environmentSeaBasin',marineLocation?(marineLocation.fallback_region?'同步钓点 · 参考 '+(marineLocation.fallback_name||meta?.name||''):'钓点近岸坐标'):region?[isDefaultRegion?'默认海域':'',meta?.province,meta?.sea||'近岸海域'].filter(Boolean).join(' · '):'沿岸预报');
  text('environmentTide',queryRegion||useCoords?'海况页支持查询高低潮时刻、潮差曲线与 72 小时风浪趋势':'支持有效波高、海温、涌浪、海流与潮汐曲线');
  if(!queryRegion&&!useCoords){$('environmentMarineMetrics').hidden=true;marineState('unselected','选择海域查看实时与预报海况');return;}
  $('environmentMarineMetrics').hidden=false;
  marineState('loading','正在读取所选海域预报…');
  try{
   const data=await json(useCoords?'/api/weather/marine/position?'+new URLSearchParams({latitude:marineLocation.lat,longitude:marineLocation.lng,days:1}):'/api/weather/marine/forecast?'+new URLSearchParams({region:queryRegion,days:1}),marineRequest.signal);if(own!==marineRevision)return;
   const now=Date.now()/1000,rows=(Array.isArray(data.hourly)?data.hourly:[]).filter(r=>numeric(r.time)&&Number(r.time)>=now-3600&&Number(r.time)<=now+10800).sort((a,b)=>Math.abs(a.time-now)-Math.abs(b.time-now));
   const row=rows[0];
   if(data.marine_available!==true||['grid_too_far','unknown_grid','unavailable'].includes(data.marine_coverage)||!row||!['wave_height','sea_surface_temperature','ocean_current_velocity'].some(k=>numeric(row[k]))){$('environmentMarineMetrics').hidden=true;marineState('empty','所选海域当前暂无可用预报，可切换海域或稍后重试。');return;}
   const resolvedMeta=activeRegionMeta(data.region);
   text('environmentSea',marineLocation?.name||resolvedMeta?.name||seaLabel());
   text('environmentSeaBasin',marineLocation?(marineLocation.fallback_region?'同步钓点 · 参考 '+(marineLocation.fallback_name||resolvedMeta?.name||''):'钓点近岸坐标'):[isDefaultRegion?'默认海域':'',resolvedMeta?.province,resolvedMeta?.sea||'近岸海域'].filter(Boolean).join(' · '));
   marineReading('environmentWaveHeight',row.wave_height,'m',1);
   text('environmentWaveNote',numeric(row.wind_wave_height)?'风浪 '+Number(row.wind_wave_height).toFixed(1)+' m':'近岸有效波高');
   marineReading('environmentMarineWind',numeric(row.wind_speed_10m)?Number(row.wind_speed_10m)*3.6:null,'km/h',1);
   const windDir=numeric(row.wind_direction_10m)?COMPASS[Math.round((((Number(row.wind_direction_10m)%360)+360)%360)/45)%8]+'风':'';
   const windGust=numeric(row.wind_gusts_10m)?'阵风 '+(Number(row.wind_gusts_10m)*3.6).toFixed(1)+' km/h':'';
   text('environmentMarineWindNote',[windDir,windGust].filter(Boolean).join(' · ')||'10米海面风速');
   marineReading('environmentSeaTemperature',row.sea_surface_temperature,'°C',1);
   text('environmentSeaTempNote',seaTempHint(row.sea_surface_temperature));
   if(numeric(row.wave_period)){
    marineReading('environmentWaveDetail',row.wave_period,'s',1);
    text('environmentWaveDirNote',numeric(row.wave_direction)?'来自'+compass(row.wave_direction):'主浪周期');
   }else{
    text('environmentWaveDetail',value(row.wave_direction,'°')+' / '+value(row.wave_period,' s',1));
    text('environmentWaveDirNote','主浪来向与周期');
   }
   marineReading('environmentSwellDetail',row.swell_wave_height,'m',1);
   const swellPeriod=numeric(row.swell_wave_period)?'周期 '+Number(row.swell_wave_period).toFixed(1)+' s':'';
   const swellDir=numeric(row.swell_wave_direction)?'来自'+COMPASS[Math.round((((Number(row.swell_wave_direction)%360)+360)%360)/45)%8]:'';
   text('environmentSwellNote',[swellPeriod,swellDir].filter(Boolean).join(' · ')||'外海涌浪参考');
   marineReading('environmentCurrent',row.ocean_current_velocity,'m/s',2);
   text('environmentCurrentNote',numeric(row.ocean_current_direction)?compass(row.ocean_current_direction,true):'表层海流流速');
   const headlineParts=[
    numeric(row.wave_height)?'浪高 '+Number(row.wave_height).toFixed(1)+' m':'',
    numeric(row.wind_speed_10m)?'海风 '+(Number(row.wind_speed_10m)*3.6).toFixed(1)+' km/h':'',
    numeric(row.sea_surface_temperature)?'海温 '+Number(row.sea_surface_temperature).toFixed(1)+'°C':''
   ].filter(Boolean);
   text('environmentMarineLead',headlineParts.join(' · ')||'风浪、海温、涌浪与表层海流直览');
   text('environmentMarineTip',buildMarineTip(row));
   marineSummary={...row,fetched:Date.parse(data.retrieved_at)};updateAdvice();
   $('environmentMarineMetrics').hidden=false;
   const fetched=Date.parse(data.retrieved_at),outdated=Number.isFinite(fetched)&&Date.now()-fetched>FRESH;
   evaluateMarineRow(row,outdated);
   marineState(outdated?'stale':'ready',(outdated?'预报获取时间较早 · ':'')+time(row.time*1000)+' 北京时间预报');
   // Reuse the existing freshness rule even if the weather panel never re-renders.
   if(window.AnglrHomeWeatherView && Number.isFinite(fetched) && !outdated){
    marineAdviceTimer=setTimeout(()=>{
     if(own===marineRevision && marineSummary)updateAdvice();
    },Math.max(0,fetched+FRESH-Date.now()+20));
   }
   $('environmentMarineRetry').hidden=!outdated;
   if(Number.isFinite(fetched)){text('environmentMarineTime','更新于 '+time(fetched)+' 北京时间');$('environmentMarineTime').dateTime=new Date(fetched).toISOString();}
   pulse($('environmentMarine'));
  }catch{if(own===marineRevision){$('environmentMarineMetrics').hidden=true;marineState('error','海况获取失败或超时，可重试或前往海况页。');}}
 }
 function coastalSpotTarget(spot){
  if(!spot)return null;
  if(spot.coordinate_crs==='WGS84'&&spot.coordinates_verified===true&&numeric(spot.latitude)&&numeric(spot.longitude)){
   return {name:spot.name,lat:Number(spot.latitude),lng:Number(spot.longitude),spot_id:spot.id};
  }
  if(spot.location_accuracy==='area_reference'&&spot.area_reference&&numeric(spot.area_reference.latitude)&&numeric(spot.area_reference.longitude)){
   return {name:spot.name,lat:Number(spot.area_reference.latitude),lng:Number(spot.area_reference.longitude),spot_id:spot.id};
  }
  if(spot.fallback_region_id){
   return {name:spot.name,spot_id:spot.id,fallback_region:spot.fallback_region_id,fallback_name:spot.fallback_region_name};
  }
  return null;
 }
 async function loadCoastalSpots(force=false){
  if(coastalSpotsLoaded&&!force)return coastalSpots;
  if(coastalSpotsRequest)return coastalSpotsRequest;
  coastalSpotsRequest=json('/api/weather/marine/spots').then(data=>{
   coastalSpots=Array.isArray(data?.spots)?data.spots:[];
   coastalSpotsLoaded=true;
   return coastalSpots;
  }).catch(()=>coastalSpots).finally(()=>{coastalSpotsRequest=null;});
  return coastalSpotsRequest;
 }
 async function loadRegions(){
  if(regions.length)return regions;
  if(regionsRequest)return regionsRequest;
  regionsRequest=json('/api/weather/marine/regions').then(data=>{
   regions=(Array.isArray(data.regions)?data.regions:[]).filter(r=>typeof r.id==='string'&&typeof r.name==='string');
   if(!regions.length)throw Error('empty regions');
   renderQuickRegions();
   return regions;
  }).finally(()=>{regionsRequest=null;});return regionsRequest;
 }
 async function regionOptions(){
  const select=$('environmentRegionSelect'),apply=$('environmentRegionApply');select.disabled=true;apply.disabled=true;$('environmentRegionRetry').hidden=true;text('environmentRegionStatus','正在读取海域与海钓钓点…');
  try{
   const [list,spots]=await Promise.all([loadRegions(),loadCoastalSpots(true)]);
   const nodes=[new Option('请选择海域或海钓钓点','')];
   const readySpots=spots.filter(s=>coastalSpotTarget(s));
   if(readySpots.length){
    const group=document.createElement('optgroup');
    group.label=`海钓钓点 · 已同步 ${readySpots.length} 个`;
    for(const s of readySpots){
     const city=s.city&&!s.name.includes(s.city.replace(/市$/,''))?' · '+s.city:'';
     group.append(new Option(s.name+city,'spot:'+s.id));
    }
    nodes.push(group);
   }
   const bySea=new Map();
   for(const r of list){
    const seaName=r.sea||'沿海参考';
    if(!bySea.has(seaName))bySea.set(seaName,[]);
    bySea.get(seaName).push(r);
   }
   for(const [seaName,items] of bySea){
    const group=document.createElement('optgroup');
    group.label='沿海城市参考 · '+seaName;
    for(const r of items){
     const label=r.province&&!r.name.startsWith(r.province)?r.province+' · '+r.name:r.name;
     group.append(new Option(label,r.id));
    }
    nodes.push(group);
   }
   select.replaceChildren(...nodes);
   select.value=marineLocation?.spot_id?'spot:'+marineLocation.spot_id:region;
   select.disabled=false;apply.disabled=false;
   text('environmentRegionStatus',`已同步 ${readySpots.length} 个海钓钓点与 ${list.length} 个沿海城市，首页与海况页共用。`);
  }
  catch{text('environmentRegionStatus','海域列表暂不可用，请重新加载。');$('environmentRegionRetry').hidden=false;}
 }
 async function startMarine(){
  const own=++marineIntent,remembered=storage.get(REGION_KEY);
  const isSpotPage=!!$('fishingEnvironment')?.dataset?.spotId;
  const preferred=remembered||(!isSpotPage?DEFAULT_REGION:'');
  if(!preferred){await loadMarine();return;}
  isDefaultRegion=!remembered;
  marineState('loading',remembered?'正在恢复上次选择的海域…':'正在加载默认海域海况…');
  try{
   const list=await loadRegions();if(own!==marineIntent)return;
   if(preferred.startsWith('spot:')){
    const spots=await loadCoastalSpots();if(own!==marineIntent)return;
    const match=spots.find(s=>'spot:'+s.id===preferred);
    const target=coastalSpotTarget(match);
    if(target){
     marineLocation=target;region=target.fallback_region||'';
     renderQuickRegions();await loadMarine();return;
    }
   }
   marineLocation=null;
   region=list.some(r=>r.id===preferred)?preferred:(list[0]?.id||'');
   renderQuickRegions();
   await loadMarine();
  }catch{if(own===marineIntent){$('environmentMarineMetrics').hidden=true;marineState('error','无法读取海域，请重试或重新选择。');}}
 }
 async function chooseSpot(spot){
  cancelSpotLookup();
  const own=++intent;++marineIntent;++marineRevision;marineRequest?.abort();marineSummary=null;
  $('environmentLocate').disabled=false;
  const selected=spot.coordinate_crs==='WGS84'&&spot.coordinates_verified===true?place({name:spot.name+(spot.catalog_data?.coordinate_accuracy==='area_reference'?'（区域参考）':''),lat:spot.latitude,lng:spot.longitude,water_type:spot.water_type,spot_id:spot.id},'spot'):null;
  if(spot.area_reference){
   marineLocation=null;region='';isDefaultRegion=false;syncQuickRegions();$('environmentMarineMetrics').hidden=true;$('environmentMarineLink').href='/marine';
   text('environmentSeaBasin','区域参考');
   marineState('unsupported','可点击海域标签或切换海域查看沿海海况。');
   const area=place({name:spot.name+'（区域参考）',lat:spot.area_reference.latitude,lng:spot.area_reference.longitude},'regional');
   if(area){await loadWeather(area);return;}
  }
  if(!selected){
   weatherRequest?.abort();homeWeather?.cancel({clear:true});++weatherRevision;clearTimeout(expiryTimer);sample=null;
   referenceSpot=spot;current={name:spot.name||'所选钓点',source:'unverified'};origin();
   marineLocation=null;region='';isDefaultRegion=false;syncQuickRegions();$('environmentMarineMetrics').hidden=true;text('environmentMarineTime','');
   text('environmentSea',current.name);text('environmentSeaBasin','坐标待核实');text('environmentTide','可单独选择沿海海域查看风浪与潮汐');$('environmentMarineLink').href='/marine';
   marineState('unsupported','钓点坐标来源待核实，请单独选择海域；地区天气不会自动匹配海域。');
   readings();stamp(null);
   const city=typeof spot.city==='string'?spot.city.trim():'';
   const province=typeof spot.province==='string'?spot.province.trim():'';
   if(!city||!province){weatherState('empty','钓点坐标待核实，且所属省市不完整，请切换城市选择地区参考。');return;}
   weatherRequest=new AbortController();
   weatherState('loading',`钓点坐标待核实，正在查找${province}${city}的地区天气参考…`);
   try{
    const data=await json('/api/weather/geocode?'+new URLSearchParams({keyword:city,city:province}),weatherRequest.signal);
    if(own!==intent)return;
    // Only an unambiguous administrative reference may replace missing point weather.
    // Never infer WGS84 or a marine position from the legacy numbers or a POI name.
    const areas=(Array.isArray(data.results)?data.results:[]).filter(item=>item.source==='tianditu'&&item.coordinate_crs==='WGS84'&&item.place_type==='administrative'&&[city,city+'市'].includes(item.name));
    const area=areas.length===1?areas[0]:null;
    const reference=area&&place({name:area.name,lat:area.latitude,lng:area.longitude,referenceFor:current.name},'regional');
    if(!reference){weatherState(data.error_code?'error':'empty',data.error_code?`地区查询失败：${data.message||'地点服务暂不可用'}。可重新获取或切换城市。`:'未找到唯一的所属地区，请切换城市输入完整省、市、县区名称。');return;}
    await loadWeather(reference);
   }catch{if(own===intent)weatherState('error','所属地区查询失败或超时，请重新获取或切换城市。');}
   return;
  }
  marineLocation=['sea','brackish'].includes(selected.water_type)?selected:null;region='';isDefaultRegion=false;syncQuickRegions();
  $('environmentMarineMetrics').hidden=true;text('environmentMarineTime','');
  if(marineLocation)void loadMarine();
  else{marineState('unsupported','当前展示内陆钓点天气，可切换海域独立查看沿海海况。');text('environmentSea',selected.name);text('environmentSeaBasin','非沿海钓点');$('environmentMarineLink').href='/marine';}
  await loadWeather(selected);
 }
 async function spotOptions(){
  const list=$('environmentSpotResults');list.replaceChildren();text('environmentSpotStatus','正在读取钓点…');
  try{const spots=await json('/api/spots');
   for(const spot of spots){const li=document.createElement('li'),button=document.createElement('button');button.type='button';button.textContent=spot.name+(spot.coordinates_verified===true?'':' · 地区参考（坐标待核实）');button.addEventListener('click',()=>{$('environmentSpotDialog').close();void chooseSpot(spot);});li.append(button);list.append(li);}
   text('environmentSpotStatus',spots.length?'已核实钓点按坐标查询；待核实钓点尝试显示所属地区参考，并明确标注。':'尚无收录钓点，可手动选择城市。');
  }catch{text('environmentSpotStatus','钓点读取失败，可关闭后重试或手动选择城市。');}
 }
 function openDialog(id){const dialog=$(id);dialog.showModal();dialog.querySelector('input,select,button')?.focus();}
 function cancelSpotLookup(){spotRequest?.abort();spotRequest=null;pendingSpotId=null;}
 async function loadRequestedSpot(id){
  if(!/^\d+$/.test(String(id)))return;
  cancelSpotLookup();pendingSpotId=id;spotRequest=new AbortController();const own=++intent;
  weatherRequest?.abort();homeWeather?.cancel({clear:true});++weatherRevision;clearTimeout(expiryTimer);sample=null;readings();stamp(null);
  current={name:'正在读取钓点…',source:'spot'};origin();
  ++marineIntent;++marineRevision;marineRequest?.abort();marineSummary=null;marineLocation=null;region='';isDefaultRegion=false;syncQuickRegions();
  $('environmentMarineMetrics').hidden=true;text('environmentMarineTime','');
  text('environmentSea','钓点位置待读取');text('environmentSeaBasin','读取中');text('environmentTide','');$('environmentMarineLink').href='/marine';
  marineState('loading','正在读取钓点位置…');weatherState('loading','正在读取钓点并获取天气…');
  try{
   const mine=new URLSearchParams(location.search).get('mine')==='1' && storage.get('token');
   const spot=await json('/api/spots/'+id+(mine?'/edit':''),spotRequest.signal);
   if(own!==intent)return;
   await chooseSpot(spot);
  }catch{
   if(own!==intent)return;
   weatherState('error','钓点读取失败，请重新获取。');marineState('empty','钓点位置尚未读取，请重新获取天气。');
  }
 }
 function retryWeather(){if($('environmentWeatherRetry').disabled)return;return pendingSpotId?loadRequestedSpot(pendingSpotId):referenceSpot?chooseSpot(referenceSpot):loadWeather(current);}
 function closeLocationMenu(){
  const button=$('environmentLocationOpen');
  if(!button)return;
  window.bootstrap?.Dropdown.getInstance(button)?.hide();
  button.focus();
 }
 function init(){
  if(!$('fishingEnvironment'))return;
  hourlyDrag();
  $('environmentSpotOpen').addEventListener('click',()=>{closeLocationMenu();openDialog('environmentSpotDialog');void spotOptions();});
  $('environmentLocate').addEventListener('click',()=>{closeLocationMenu();locationNotice('正在获取位置…');void locate();});
  $('environmentWeatherRetry').addEventListener('click',retryWeather);
  $('environmentCityOpen').addEventListener('click',()=>{openDialog('environmentCityDialog');$('environmentCityQuery').focus();});
  $('environmentCitySearch').addEventListener('submit',searchCities);
  $('environmentCityDialog').addEventListener('close',cancelSearch);
  PRESETS.forEach(item=>{const b=document.createElement('button');b.type='button';b.className='btn btn-secondary';b.textContent=item.name;b.addEventListener('click',()=>chooseCity(item));$('environmentCityPresets').append(b);});
  $('environmentRegionOpen').addEventListener('click',()=>{openDialog('environmentRegionDialog');void regionOptions();});
  $('environmentRegionRetry').addEventListener('click',regionOptions);
  $('environmentRegionForm').addEventListener('submit',e=>{
   e.preventDefault();
   const chosen=$('environmentRegionSelect').value;
   if(chosen.startsWith('spot:')){
    const match=coastalSpots.find(s=>'spot:'+s.id===chosen);
    const target=coastalSpotTarget(match);
    if(!target)return;
    ++marineIntent;marineLocation=target;isDefaultRegion=false;region=target.fallback_region||'';
    storage.set(REGION_KEY,chosen);renderQuickRegions();$('environmentRegionDialog').close();void loadMarine();
    return;
   }
   if(!regions.some(r=>r.id===chosen))return;
   ++marineIntent;marineLocation=null;isDefaultRegion=false;region=chosen;
   storage.set(REGION_KEY,region);renderQuickRegions();$('environmentRegionDialog').close();void loadMarine();
  });
  $('environmentMarineRetry').addEventListener('click',()=>region||marineLocation?loadMarine():startMarine());
  document.querySelectorAll('[data-environment-close]').forEach(b=>b.addEventListener('click',()=>b.closest('dialog').close()));
  const resumeWeather=()=>{if(document.hidden)return;if(getHomeWeather()){if(!pendingSpotId&&!referenceSpot&&!$('environmentLocate').disabled)homeWeather.resume();return;}checkAge();if(['error','empty'].includes($('environmentWeather').dataset.state))void retryWeather();};
  document.addEventListener('visibilitychange',resumeWeather);
  window.addEventListener('online',resumeWeather);
  // Nearby exploration retains its existing action and feeds the same weather card.
  window.AnglrEnvironment={setLocation(raw){++intent;$('environmentLocate').disabled=false;return loadWeather({name:'所选位置',lat:raw.lat,lng:raw.lng,source:'position'});}};
  const requestedSpot=$('fishingEnvironment').dataset.spotId||new URLSearchParams(location.search).get('spot');
  if(requestedSpot&&/^\d+$/.test(requestedSpot)){
   void loadRequestedSpot(requestedSpot);
  }else{void startWeather();void startMarine();}
  window.addEventListener('pageshow',event=>{if(!event.persisted)return;$('environmentLocate').disabled=false;if(homeWeather)$('environmentWeatherRetry').disabled=false;if(requestedSpot)void loadRequestedSpot(requestedSpot);else{void retryWeather();void loadMarine();}});
  window.addEventListener('pagehide',()=>{++intent;++weatherRevision;++marineRevision;spotRequest?.abort();weatherRequest?.abort();homeWeather?.cancel();marineRequest?.abort();searchRequest?.abort();clearTimeout(expiryTimer);clearTimeout(recoveryTimer);recoveryTimer=0;});
 }
 document.addEventListener('DOMContentLoaded',init);
})();
