// Exercise the shipped controller; provider/DOM fixtures do not touch production data.
import {harness} from './helpers/home_environment_harness.mjs';
import assert from 'node:assert/strict';
import fs from 'node:fs';
const results=[];const pass=name=>{results.push(name);console.log('PASS',name);};
const tick=()=>new Promise(r=>setImmediate(r));
const city={name:'杭州',lat:30.27,lng:120.15,source:'manual'};
const good=h=>({status:'ok',source:'open-meteo',temperature:12,weather:'晴',wind_speed:6,retrieved_at:new Date(h.now()).toISOString()});
{
 const h=harness();let finish;h.setWeather(()=>new Promise(r=>finish=r));const pending=h.api.loadWeather(city);
 const retry=h.el('environmentWeatherRetry');
 assert.equal(retry.disabled,true);assert.equal(retry.hidden,true);
 assert.equal(h.el('weatherReadings').attrs['aria-busy'],'true');
 finish(good(h));await pending;
 assert.equal(retry.disabled,false);assert.equal(retry.hidden,true);
 assert.equal(h.el('weatherReadings').attrs['aria-busy'],'false');
 assert.match(h.el('environmentWeatherTime').textContent,/更新于/);
 assert.match(h.el('environmentLocationCurrent').textContent,/杭州.*手选地区/);
 assert.equal(h.el('environmentPositionSelected').hidden,true);assert.equal(h.el('environmentSpotSelected').hidden,true);
 h.setWeather(()=>new Error('offline'));await h.api.retryWeather();
 assert.equal(retry.hidden,false);assert.equal(retry.disabled,false);
 assert.equal(h.el('environmentWeather').dataset.state,'stale');
 assert.match(h.el('environmentWeatherStatus').textContent,/缓存/);
 pass('failed refresh preserves cache and offers retry');
 h.setWeather(()=>new Promise(r=>finish=r));const again=h.api.retryWeather();
 assert.equal(retry.disabled,true);assert.equal(retry.attrs['aria-busy'],'true');
 assert.equal(h.el('environmentRefreshLabel').textContent,'正在重试');
 finish(good(h));await again;
 assert.equal(retry.hidden,true);assert.equal(retry.attrs['aria-busy'],'false');
 assert.equal(h.el('environmentWeather').dataset.state,'ready');
 assert.equal(h.requests.length,3);assert.match(h.requests[2],/latitude=30.27/);assert.match(h.requests[2],/longitude=120.15/);
 pass('retry loading, completion, current coordinates and manual source');
}
{
 const h=harness();h.setWeather(()=>good(h));await h.api.locate();assert.equal(h.geoCalls(),1);assert.match(h.requests[0],/latitude=31.23/);assert.match(h.requests[0],/precise=true/);assert.equal(h.el('environmentLocate').attrs['aria-current'],'true');assert.equal(h.el('environmentPositionSelected').hidden,false);assert.equal(h.el('environmentLocate').disabled,false);pass('browser location uses original precise query and marks source');
}
for(const code of [1,2,3]){
 const h=harness();h.setWeather(()=>good(h));h.setGeo((ok,fail)=>fail({code}));await h.api.locate();assert.equal(h.el('environmentLocate').disabled,false);assert.equal(h.el('environmentPositionSelected').hidden,true);assert.match(h.el('environmentLocationStatus').textContent,code===1?/未授权/:/无法定位/);assert.match(h.requests[0],/latitude=39.94/);pass('geolocation error '+code+' falls back with explicit feedback');
}
{
 const h=harness();h.setWeather(()=>good(h));const spot={id:10,name:'已核实淡水钓点',latitude:30,longitude:120,coordinates_verified:true,coordinate_crs:'WGS84',water_type:'lake'};
 h.setSpots(()=>[spot]);await h.api.spotOptions();assert.equal(h.el('environmentSpotResults').children.length,1);h.el('environmentSpotDialog').showModal();h.el('environmentSpotResults').children[0].children[0].listeners.click();await tick();
 assert.equal(h.el('environmentSpotDialog').open,false);assert.equal(h.el('environmentSpotSelected').hidden,false);assert.equal(h.el('environmentSpotOpen').attrs['aria-current'],'true');assert.equal(h.el('environmentPositionSelected').hidden,true);assert.match(h.el('environmentCity').textContent,/已核实淡水钓点/);assert.match(h.requests.at(-1),/latitude=30&longitude=120&precise=true/);pass('existing spot chooser closes and updates weather/source');
 h.api.chooseCity(city);await tick();assert.equal(h.el('environmentSpotSelected').hidden,true);assert.equal(h.el('environmentSpotOpen').attrs['aria-current'],undefined);assert.match(h.el('environmentLocationCurrent').textContent,/杭州.*手选地区/);pass('city change clears previously selected location source');
}
{
 const h=harness();h.setSpots(()=>new Error('unavailable'));await h.api.spotOptions();assert.match(h.el('environmentSpotStatus').textContent,/读取失败/);pass('spot list failure remains recoverable');
}
{
 const h=harness();h.setWeather(()=>good(h));h.api.init();await tick();
 h.el('environmentSpotOpen').listeners.click();await tick();assert.equal(h.el('environmentLocationOpen').focused,true);assert.equal(h.el('environmentSpotDialog').open,true);
 h.el('environmentSpotDialog').close();h.el('environmentLocate').listeners.click();await tick();assert.equal(h.geoCalls(),1);assert.equal(h.el('environmentLocate').attrs['aria-current'],'true');
 h.el('environmentCityOpen').listeners.click();assert.equal(h.el('environmentCityDialog').open,true);assert.equal(h.el('environmentCityQuery').focused,true);pass('menu options preserve focus return and existing city/spot dialog wiring');
}
{
 const h=harness({home:false});h.setWeather(()=>good(h));await h.api.loadWeather(city);assert.equal(h.el('environmentWeather').dataset.state,'ready');assert.equal(h.el('environmentWeatherRetry').attrs['aria-busy'],undefined);assert.equal(h.el('environmentSpotOpen').attrs['aria-current'],undefined);await h.api.retryWeather();assert.equal(h.requests.length,2);pass('fixed spot page works without homepage-only controls');
}
fs.mkdirSync('.local-dev/home-controls',{recursive:true});
fs.writeFileSync('.local-dev/home-controls/interaction-results.json',JSON.stringify({passed:results.length,cases:results},null,2));
