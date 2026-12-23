// Presentation regression: real brand/weather renderers, deterministic provider payload.
import vm from 'node:vm';import fs from 'node:fs';import assert from 'node:assert/strict';
const nodes=new Map();
class Element {
 constructor(){this.children=[];this.textContent='';this.hidden=false;this.classList={toggle(){}};}
 append(...children){this.children.push(...children);}replaceChildren(...children){this.children=children;}
}
const el=id=>{if(!nodes.has(id))nodes.set(id,new Element());return nodes.get(id);};
const now=Date.parse('2026-12-04T08:00:00Z')/1000;
const context={window:{},document:{getElementById:el,createElement:()=>new Element()},Intl,Date:class extends Date{static now(){return now*1000;}}};
for(const file of ['brand-icons','environment-view'])vm.runInNewContext(fs.readFileSync('app/static/js/'+file+'.js','utf8'),context);
const view=context.window.AnglrEnvironmentView;
const data={source:'open-meteo',timezone:'Asia/Shanghai',status:'ok',data_kind:'model_current',observed_at:now,
 temperature:10,weather:'晴',apparent_temperature:7.3,gusts:0,wind_speed:0,wind_direction:0,pressure:1017,humidity:0,
 forecast_now:{time:now+3600,rain_probability:0,visibility:24000},
 daily:[{time:now-16*3600,sunrise:now-9*3600,sunset:now+3600}],
 hourly:Array.from({length:12},(_,i)=>({time:now+(i+1)*3600,temperature:10,weather:'晴',wind_speed:0,rain_probability:0,gusts:0,visibility:24000,weather_code:0}))};
view.render(data);
for(const [id,value] of Object.entries({environmentApparent:'7°C',environmentGusts:'0.0 km/h',environmentRain:'0%',environmentVisibility:'24.0 km',environmentHumidity:'0%',environmentMissing:''}))assert.equal(el(id).textContent,value,id);
assert.match(el('environmentSun').textContent,/日出 07:00.*日落 17:00/);assert.equal(el('environmentHourly').children.length,12);assert.equal(el('environmentHourlySection').hidden,false);assert.ok(el('environmentWeatherIcon').innerHTML.includes('#sun'));
view.render({...data,apparent_temperature:null,gusts:null,forecast_now:{time:now+3600,rain_probability:null,visibility:null},daily:[]});
assert.equal(el('environmentApparent').textContent,'暂无');assert.equal(el('environmentRain').textContent,'暂无');assert.match(el('environmentMissing').textContent,/体感、阵风、降雨概率、能见度、日出日落/);
assert.ok(el('environmentWeatherIcon').innerHTML.includes('#neutral'));
view.render({...data,status:'stale'});assert.match(el('environmentAdvice').textContent,/缓存数据已过期/);
view.render({...data,source:'met-norway',data_kind:'hourly_forecast',observed_at:null,forecast_valid_at:now,timezone:'UTC'});assert.match(el('environmentSource').textContent,/MET Norway/);assert.match(el('environmentObservation').textContent,/本时段预报.*北京时间/);
console.log('PASS weather presentation: five missing fields, zero values, solar timezone, 12 hours, unknown day/night, stale advice and source attribution');
