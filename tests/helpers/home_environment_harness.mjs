// Behavioral regression of the shipped controller with deterministic DOM/network doubles.
import vm from 'node:vm';import fs from 'node:fs';import assert from 'node:assert/strict';
const source=fs.readFileSync('app/static/js/home-environment.js','utf8').replace("document.addEventListener('DOMContentLoaded',init);","window.test={init,startWeather,loadWeather,chooseCity,locate,checkAge,startMarine,loadMarine,searchCities,regionOptions,chooseSpot,hourlyDrag,retryWeather,loadRequestedSpot,spotOptions};");
class Element{
 constructor(){this.children=[];this.dataset={};this.attrs={};this.listeners={};this.hidden=false;this.disabled=false;this.value='';this._text='';this.classList={add(){},remove(){},toggle(){}};}
 set textContent(v){this._text=String(v);this.children=[];}get textContent(){return this._text+this.children.map(x=>x.textContent||'').join('');}
 append(...v){this.children.push(...v);}replaceChildren(...v){this._text='';this.children=v;}
 setAttribute(k,v){this.attrs[k]=v;}removeAttribute(k){delete this.attrs[k];}
 addEventListener(k,fn){this.listeners[k]=fn;}querySelector(){return this.button??=new Element();}
 setPointerCapture(){}
 focus(){this.focused=true;}close(){this.open=false;this.listeners.close?.();}showModal(){this.open=true;}
}
function harness({home=true}={}){
 const ids=new Map(),local=new Map(),session=new Map(),requests=[],timers=new Map();let seq=0,now=Date.parse('2026-11-26T08:00:00Z'),geoCalls=0;
 const el=id=>{if(!ids.has(id))ids.set(id,new Element());return ids.get(id);};
 let permission='prompt',geo=(ok)=>ok({coords:{latitude:31.23,longitude:121.47}}),weather=()=>({temperature:12,humidity:63,wind_speed:6,pressure:1016,weather:'多云'}),marine=()=>({marine_available:true,marine_coverage:'available',hourly:[{time:now/1000,wave_height:0,wind_speed_10m:0,sea_surface_temperature:0}],retrieved_at:new Date(now).toISOString()});
 let spots=()=>[];let geocode=()=>({results:[]}),spot=()=>new Error('Spot fixture missing');const events={};
 const store=map=>({getItem:k=>map.get(k)||null,setItem:(k,v)=>map.set(k,v)});
 const view={advice:()=>['数据不足'],render(){}};
 const context={location:{search:''},AnglrEnvironmentView:view,window:{addEventListener:(name,fn)=>{events[name]=fn;},AnglrEnvironmentView:view,AnglrMap:{canPromptForLocation:()=>true,getLocationPermissionState:()=>Promise.resolve(permission)},AnglrIcon:{weather(){}}},document:{hidden:false,getElementById:id=>!home&&['environmentRefreshLabel','environmentLocationCurrent','environmentLocationOpen'].includes(id)?null:el(id),createElement:()=>new Element(),createTextNode:t=>({textContent:String(t)}),querySelectorAll:()=>[],addEventListener(){}},navigator:{geolocation:{getCurrentPosition(ok,fail){geoCalls++;geo(ok,fail);}}},localStorage:store(local),sessionStorage:store(session),Intl,URLSearchParams,AbortController,Option:class extends Element{constructor(text,value){super();this.textContent=text;this.value=value;}},Date:class extends Date{constructor(...args){super(...(args.length?args:[now]));}static now(){return now;}},setTimeout:(fn,ms)=>{timers.set(++seq,{fn,ms});return seq;},clearTimeout:id=>timers.delete(id),requestAnimationFrame:fn=>fn(),fetch:async(url,options)=>{requests.push(url);let data;
  if(url.includes('/weather/current'))data=await weather(url,options);
  else if(url.includes('/weather/geocode'))data=await geocode(url,options);
  else if(url==='/api/spots')data=await spots();
  else if(url.startsWith('/api/spots/'))data=await spot(url,options);
  else if(url.includes('/marine/regions'))data={regions:[{id:'qinhuangdao',name:'秦皇岛',latitude:39.94,longitude:119.6}]};
  else if(url.includes('/marine/forecast')||url.includes('/marine/position'))data=await marine();
  else data={results:[]};
  if(data instanceof Error)throw data;return {ok:true,json:async()=>data};
 }};
 if(home){
  vm.runInNewContext(fs.readFileSync('app/static/js/home-weather-request.js','utf8'),context);
  context.window.AnglrHomeWeatherView={render(){},renderAssessment(){},renderAdvice(){},zoneFor:()=> 'Asia/Shanghai'};
 }
 vm.runInNewContext(source,context);
 return {api:context.window.test,el,local,session,requests,timers,events,setSpots:s=>spots=s,setSpot:s=>spot=s,setPermission:p=>permission=p,setGeo:g=>geo=g,setWeather:w=>weather=w,setMarine:m=>marine=m,setGeocode:g=>geocode=g,geoCalls:()=>geoCalls,advance:ms=>now+=ms,now:()=>now};
}

export {harness};
