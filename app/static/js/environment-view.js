/* Present provider values without inventing observations or a fishing score. */
(() => {
 const num=v=>v!==null&&v!==undefined&&v!==''&&typeof v!=='boolean'&&Number.isFinite(Number(v));
 const fmt=(v,u='',digits=0)=>num(v)?Number(v).toFixed(digits)+u:'未提供';
 const set=(id,value)=>{const e=document.getElementById(id);if(e)e.textContent=value;};
 function at(seconds,zone='UTC',date=false){if(!num(seconds))return '未提供';try{return new Intl.DateTimeFormat('zh-CN',{timeZone:zone,...(date?{month:'numeric',day:'numeric'}:{}),hour:'2-digit',minute:'2-digit',hour12:false}).format(Number(seconds)*1000);}catch{return '时间不可用';}}
 function direction(v){if(!num(v))return typeof v==='string'&&v?v:'未提供';return ['北','东北','东','东南','南','西南','西','西北'][Math.round(Number(v)/45)%8]+'风 '+Math.round(v)+'°';}
 function advice(data,marine){
  if(data.status==='stale')return ['缓存数据已过期，数据不足，暂无法评估；请刷新后查看环境提示。'];
  const future=(data.hourly||[]).filter(x=>num(x.time)&&x.time>=Date.now()/1000&&x.time<=Date.now()/1000+6*3600),notes=[];
  const max=key=>{const values=future.map(x=>x[key]).filter(num).map(Number);return values.length?Math.max(...values):null;};
  const rain=max('rain_probability'),gust=max('gusts'),uv=max('uv_index');
  if(num(rain)&&rain>=60)notes.push(`未来 6 小时最高降雨概率 ${rain}%，带好雨具并预留撤离时间。`);
  if(num(gust)&&gust>=40)notes.push(`未来 6 小时预报阵风最高 ${gust} km/h，避开临水陡岸。`);
  if(future.some(x=>[95,96,99].includes(x.weather_code)))notes.push('未来 6 小时预报含雷暴，停止使用长竿，及时离开水边。');
  const vis=future.map(x=>x.visibility).filter(num);if(vis.some(x=>x<1000))notes.push('未来 6 小时预报能见度低于 1 公里，注意低能见度风险。');
  if(num(uv)&&uv>=6)notes.push(`未来 6 小时最高紫外线指数 ${uv}，注意遮阳和防晒。`);
  if(num(data.apparent_temperature)&&data.apparent_temperature<=5)notes.push(`当前模型体感 ${data.apparent_temperature}°C，注意防寒。`);
  if(marine&&num(marine.wave_height)&&marine.wave_height>=1.5)notes.push(`所选位置预报有效波高 ${marine.wave_height}m，注意海浪风险。`);
  const enough=future.length&&future.every(row=>['gusts','rain_probability','weather_code','visibility'].every(key=>num(row[key])));
  if(!enough)notes.push(notes.length?'数据不足，暂无法评估完整环境风险；已列出可用数据提示。':'数据不足，暂无法评估');
  else if(!notes.length)notes.push('当前可用预报未触发上述提示，请继续关注现场变化。');
  return notes;
 }
 function render(data={}){
  const zone=data.source==='met-norway'?'Asia/Shanghai':data.timezone||'UTC',near=data.forecast_now;
  const sourceLink=document.getElementById('environmentSource');
  if(sourceLink){
   const isMet=data.source==='met-norway';
   sourceLink.href=isMet?'https://www.met.no/en':'https://open-meteo.com/';
   sourceLink.textContent='天气数据：'+(isMet?'MET Norway':'Open-Meteo');
  }
  let dayFormat;
  try { dayFormat = new Intl.DateTimeFormat('en-CA', {timeZone:zone,year:'numeric',month:'2-digit',day:'numeric'}); }
  catch { dayFormat = null; }
  const sameDay = (a,b) => dayFormat && dayFormat.format(a*1000) === dayFormat.format(b*1000);
  const dailyFor = seconds => (data.daily || []).find(d => num(d.sunrise) && num(d.sunset) && sameDay(d.sunrise,seconds));
  function daylight(seconds) {
   if (!num(seconds)) return null;
   const daily = dailyFor(seconds);
   return daily ? seconds >= daily.sunrise && seconds < daily.sunset : null;
  }
  const missing = [];
  function reading(id,label,value,unit,digits=0) {
   const el = document.getElementById(id);
   el.textContent = num(value) ? fmt(value,unit,digits) : '暂无';
   el.classList.toggle('is-missing', !num(value));
   if (!num(value)) missing.push(label);
  }
  reading('environmentApparent','体感',data.apparent_temperature,'°C');
  reading('environmentWind','风速',data.wind_speed,' km/h',1);
  reading('environmentPressure','气压',data.pressure,' hPa');
  reading('environmentHumidity','湿度',data.humidity,'%');
  reading('environmentGusts','阵风',data.gusts,' km/h',1);
  reading('environmentRain','降雨概率',near?.rain_probability,'%');
  reading('environmentVisibility','能见度',num(near?.visibility) ? near.visibility/1000 : null,' km',1);
  set('environmentWindDirection',num(data.wind_direction) || data.wind_direction ? direction(data.wind_direction) : '');
  set('environmentForecastTime',near ? '预报时段 '+at(near.time,zone) : '');
  const trend = data.pressure_trend;
  set('environmentPressureTrend',trend ? `${at(trend.start,zone)}–${at(trend.end,zone)} 预报 ${trend.delta_hpa>0?'+':''}${trend.delta_hpa} hPa` : '');
  set('environmentObservation',data.data_kind==='hourly_forecast' ? (data.forecast_valid_at?'本时段预报 '+at(data.forecast_valid_at,zone,true)+(data.source==='met-norway'?'（北京时间）':''):'逐小时预报') : data.city_reference ? `城市观测 ${data.city_observed_at || '时间未提供'}；风速、气压等为坐标模型天气` : data.observed_at ? '模型天气 '+at(data.observed_at,zone,true) : '');
  const today = dailyFor(Date.now()/1000);
  set('environmentSun',today ? `日出 ${at(today.sunrise,zone)} · 日落 ${at(today.sunset,zone)} · ${zone}` : '');
  if (!today) missing.push('日出日落');
  set('environmentMissing',missing.length ? '暂无资料：'+missing.join('、') : '');
  window.AnglrIcon.weather(document.getElementById('environmentWeatherIcon'),data.weather,daylight(data.city_reference && data.city_observed_at ? Date.parse(data.city_observed_at)/1000 : data.observed_at));
  const list = document.getElementById('environmentHourly');
  list.replaceChildren();
  for (const row of (data.hourly || []).filter(x => x.time >= Date.now()/1000).slice(0,12)) {
   const li = document.createElement('li');
   li.innerHTML = window.AnglrIcon.html(window.AnglrIcon.weatherName(row.weather,daylight(row.time)),'dense');
   for (const value of [at(row.time,zone),row.weather || '暂无',fmt(row.temperature,'°C'),fmt(row.wind_speed,' km/h',1),'降雨 '+fmt(row.rain_probability,'%')]) {
    const span = document.createElement('span');
    span.textContent = value;
    li.append(span);
   }
   list.append(li);
  }
  document.getElementById('environmentHourlySection').hidden = !list.children.length;
  set('environmentAdvice',advice(data).join(' '));
 }
 window.AnglrEnvironmentView={render,advice,at,direction,fmt};
})();
