/* Homepage request state. Provider data, request outcome and location are independent. */
(() => {
 'use strict';
 const FRESH=15*60*1000, HOUR=60*60*1000, CACHE_KEY='anglr.weather.cache.wgs84.v4';
 const numeric=v=>v!==null&&v!==undefined&&typeof v!=='boolean'&&String(v).trim()!==''&&Number.isFinite(Number(v));
 const keyFor=p=>`${p.lat},${p.lng},${['spot','position'].includes(p.source)?'precise':'city'}`;
 function expiresAt(record){
  return record.data.data_kind==='hourly_forecast'
   ?Math.min(record.fetched+24*HOUR,(Number(record.data.forecast_valid_at)+3600)*1000)
   :record.fetched+HOUR;
 }
 function valid(data,location,now=Date.now()){
  if(!data||!['ok','partial','stale'].includes(data.status))return false;
  const knownCondition=typeof data.weather==='string'&&data.weather.trim()&&!/未提供|未知|暂无|unknown/i.test(data.weather);
  const usefulPartial=data.assistant&&(numeric(data.temperature)||knownCondition||numeric(data.wind_speed)
   ||numeric(data.gusts)||numeric(data.pressure)||data.assistant.assessment?.hazards?.length);
  if(!usefulPartial&&(!knownCondition||!numeric(data.temperature)))return false;
  const fetched=typeof data.retrieved_at==='string'?Date.parse(data.retrieved_at):NaN;
  if(!Number.isFinite(fetched)||fetched>now||fetched<=0)return false;
  // The public API omits coordinates. Bind it to the initiating query key/revision;
  // validate echoed coordinates too if a provider adds them in the future.
  for(const [field,expected] of [['latitude',location.lat],['longitude',location.lng]]){
   if(data[field]!==undefined&&(!numeric(data[field])||Math.abs(Number(data[field])-expected)>.00001))return false;
  }
  if(data.data_kind==='hourly_forecast'){
   if(!numeric(data.forecast_valid_at)||Number(data.forecast_valid_at)*1000>now+HOUR)return false;
  }else if(data.observed_at!==undefined&&data.observed_at!==null){
   if(!numeric(data.observed_at)||Math.abs(Number(data.observed_at)*1000-now)>2*HOUR)return false;
  }
  return now<expiresAt({data,fetched});
 }
 function create({request,storage,render,isVisible=()=>!document.hidden}){
  let state={status:'idle',location:null,key:null,sample:null,fromCache:false,lastRequestFailed:false,
   updatedAt:null,inFlight:false,retrying:false,message:''};
  let controller=null,revision=0,pending=null,ageTimer=0,recoveryTimer=0,attempts=0,lastStarted=0;
  const emit=()=>render({...state,hasData:!!state.sample});
  const usable=record=>record&&record.key===state.key&&record.fetched===Date.parse(record.data?.retrieved_at)&&valid(record.data,state.location);
  function stored(){try{const record=JSON.parse(storage.get(CACHE_KEY,true));return usable(record)?record:null;}catch{return null;}}
  function clearTimers(){clearTimeout(ageTimer);clearTimeout(recoveryTimer);ageTimer=0;recoveryTimer=0;}
  function watchAge(){
   clearTimeout(ageTimer);ageTimer=0;
   if(!state.sample)return;
   const expiry=expiresAt(state.sample),freshAt=state.sample.fetched+FRESH;
   const deadline=state.sample.data.assistant?.assessment?.valid_until*1000;
   const now=Date.now();
   const next=Math.min(expiry,freshAt>now?freshAt:Infinity,deadline>now?deadline:Infinity);
   ageTimer=setTimeout(checkAge,Math.max(1,next-Date.now()+20));
  }
  function schedule(own,delay=0){
   clearTimeout(recoveryTimer);recoveryTimer=0;
   const backoff=[5000,15000,35000];
   if(!isVisible()||attempts>=backoff.length)return false;
   const wait=Math.max(backoff[attempts++],Math.min(Number(delay)||0,300000));
   recoveryTimer=setTimeout(()=>{recoveryTimer=0;if(own===revision&&isVisible())void load(state.location,{automatic:true});},wait);
   return true;
  }
  function fail(message=''){
   if(!usable(state.sample))state.sample=null;
   state={...state,status:'error',lastRequestFailed:true,fromCache:!!state.sample,
    updatedAt:state.sample?.fetched??null,inFlight:false,retrying:false,message};
   emit();watchAge();
  }
  function checkAge(){
   if(!state.sample)return;
   const shouldRefresh=!state.lastRequestFailed;
   if(!usable(state.sample)){
    state.sample=null;state.updatedAt=null;state.fromCache=false;
    if(!state.inFlight)fail();else emit();
   }else{emit();watchAge();}
   if(!state.inFlight&&shouldRefresh&&isVisible()&&(!state.sample||Date.now()-state.sample.fetched>=FRESH))
    void load(state.location,{automatic:true});
  }
  function load(location,{automatic=false}={}){
   const key=keyFor(location);
   if(state.inFlight&&key===state.key)return pending;
   controller?.abort();clearTimers();const own=++revision;
   const same=key===state.key,previous=same?state.sample:null,failed=same&&state.lastRequestFailed;
   if(!automatic||!same)attempts=0;
   state={...state,location:{...location},key,sample:previous};
   state.sample=usable(previous)?previous:stored();
   state={...state,status:'loading',inFlight:true,retrying:failed,lastRequestFailed:failed,
    fromCache:!!state.sample,updatedAt:state.sample?.fetched??null,message:''};
   controller=new AbortController();lastStarted=Date.now();emit();watchAge();
   pending=(async()=>{
    try{
     const data=await request(location,controller.signal);
     if(own!==revision)return;
     const delay=numeric(data?.retry_after_seconds)?Number(data.retry_after_seconds)*1000+500:0;
     if(!valid(data,location)){
      // A bounded poll may await a server-side provider fallback. It is not success.
      if(data?.status==='unavailable'&&data.refreshing&&!state.lastRequestFailed&&schedule(own,delay)){
       state.inFlight=false;state.message=state.sample?'当前显示缓存数据，正在后台更新。':'正在获取天气…';emit();watchAge();return;
      }
      fail();schedule(own,delay);return;
     }
     state.sample={data,fetched:Date.parse(data.retrieved_at),key};
     storage.set(CACHE_KEY,JSON.stringify(state.sample),true);
     const stale=data.status==='stale'||data.cache==='stale'||Date.now()-state.sample.fetched>=FRESH;
     const failedRefresh=!!data.error_code||(stale&&(!data.refreshing||state.lastRequestFailed));
     state={...state,status:failedRefresh?'error':'success',lastRequestFailed:failedRefresh,
      fromCache:stale||data.cache==='fresh',updatedAt:state.sample.fetched,inFlight:false,retrying:false,
      message:stale&&!failedRefresh?'当前显示缓存数据，正在后台更新。':''};
     if(!stale&&!failedRefresh)attempts=0;
     emit();watchAge();
     if(stale||failedRefresh)schedule(own,delay);
    }catch{
     if(own!==revision)return;
     fail();schedule(own);
    }finally{if(own===revision)pending=null;}
   })();
   return pending;
  }
  function cancel({clear=false}={}){
   ++revision;controller?.abort();clearTimers();pending=null;state.inFlight=false;state.retrying=false;
   if(clear)state={...state,status:'idle',location:null,key:null,sample:null,fromCache:false,lastRequestFailed:false,updatedAt:null,message:''};
  }
  function resume(){
   if(!isVisible()||state.inFlight||!state.location)return;
   if(Date.now()-lastStarted<30000)return;
   if(state.lastRequestFailed||!usable(state.sample)||Date.now()-state.sample.fetched>=FRESH)void load(state.location,{automatic:true});
  }
  return {load,cancel,resume,checkAge,get state(){return {...state,hasData:!!state.sample,matchesLocation:!!state.sample&&state.sample.key===state.key};}};
 }
 window.AnglrHomeWeatherRequest={create,valid,keyFor,expiresAt};
})();
