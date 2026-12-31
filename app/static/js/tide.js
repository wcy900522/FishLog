(function () {
 'use strict';
 const $ = id => document.getElementById(id);
 const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const time = t => new Intl.DateTimeFormat('zh-CN', {timeZone:'Asia/Shanghai',month:'numeric',day:'numeric',hour:'2-digit',minute:'2-digit',hour12:false}).format(t*1000);
 const day = t => new Intl.DateTimeFormat('sv-SE',{timeZone:'Asia/Shanghai',year:'numeric',month:'2-digit',day:'2-digit'}).format(t*1000);
 const hm = t => new Intl.DateTimeFormat('zh-CN',{timeZone:'Asia/Shanghai',hour:'2-digit',minute:'2-digit',hour12:false}).format(t*1000);
 let activeData=null, timer=null;
 function countdown(t, now) { const m=Math.max(0,Math.ceil((t-now)/60));return m>=60?`${Math.floor(m/60)}小时${m%60}分后`:`${m}分后`; }
 function overview() {
  if(!activeData || !$('tideOverview'))return;
  const now=Date.now()/1000, rows=activeData.heights||[], events=activeData.extremes||[];
  const index=rows.findIndex(r=>r.time>now), before=rows[index-1], after=rows[index];
  let trend='当前时段暂无预报';
  if(before&&after&&after.time-before.time<=3600){const delta=after.height_m-before.height_m;trend=Math.abs(delta)<.01?'潮位变化平缓':delta>0?'潮位呈上涨趋势 ↗':'潮位呈下降趋势 ↘';}
  const next=type=>events.find(e=>e.type===type&&e.time>now);
  $('tideOverview').innerHTML=`<div class="tide-trend"><span>当前预报趋势</span><strong>${trend}</strong></div>`+['high','low'].map(type=>{const e=next(type);return `<div><span>下一次${type==='high'?'满潮':'干潮'}</span><strong>${e?esc(time(e.time)):'暂无预报'}</strong><small>${e?countdown(e.time,now)+' · '+e.height_m.toFixed(2)+' m':''}</small></div>`;}).join('');
 }
 function renderDay(selectedDay) {
  const rows=(activeData.heights||[]).filter(r=>day(r.time)===selectedDay), events=(activeData.extremes||[]).filter(r=>day(r.time)===selectedDay);
  document.querySelectorAll('[data-tide-day]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.tideDay===selectedDay)));
  const highs=events.filter(e=>e.type==='high'), lows=events.filter(e=>e.type==='low');
  $('tideRange').textContent=highs.length&&lows.length?`当天预报潮差 ${(Math.max(...highs.map(e=>e.height_m))-Math.min(...lows.map(e=>e.height_m))).toFixed(2)} m`:'当天满干潮数据不足，暂无潮差';
  $('tideEvents').innerHTML=events.length?events.map(e=>`<div class="tide-event ${e.type}"><span>${e.type==='high'?'↑ 满潮':'↓ 干潮'}</span><strong>${hm(e.time)}</strong><small>${e.height_m.toFixed(2)} m</small></div>`).join(''):'当天暂无满干潮事件。';
  if(rows.length<2){$('tideDayChart').textContent='当天暂无足够的潮位采样数据。';return;}
  const values=[...rows,...events].map(r=>r.height_m),low=Math.min(...values),high=Math.max(...values),span=Math.max(.1,high-low);
  const start=rows[0].time,end=rows.at(-1).time,duration=end-start||1;
  const x=t=>48+(t-start)/duration*644,y=h=>155-(h-low)/span*110;
  const path=rows.map((r,i)=>`${i?'L':'M'}${x(r.time).toFixed(1)},${y(r.height_m).toFixed(1)}`).join(' ');
  const markers=events.filter(e=>e.time>=start&&e.time<=end).map(e=>`<circle cx="${x(e.time)}" cy="${y(e.height_m)}" r="5" class="tide-extreme"/><text x="${Math.max(90,Math.min(650,x(e.time)))}" y="${e.type==='high'?y(e.height_m)-14:y(e.height_m)+24}" text-anchor="middle">${e.type==='high'?'满':'干'} ${hm(e.time)}</text>`).join('');
  const now=Date.now()/1000, nowLine=now>=start&&now<=end?`<line x1="${x(now)}" x2="${x(now)}" y1="30" y2="166" class="tide-now"/><text x="${Math.max(72,Math.min(665,x(now)))}" y="20" text-anchor="middle">现在</text>`:'';
  $('tideDayChart').innerHTML=`<svg id="tidePlot" viewBox="0 0 720 205" role="img" aria-label="${esc(selectedDay)}潮位曲线，可拖动选时或使用下方滑块"><defs><linearGradient id="tideFill" x2="0" y2="1"><stop class="tide-fill-stop" stop-opacity=".3"/><stop offset="1" class="tide-fill-stop" stop-opacity=".02"/></linearGradient></defs><line x1="48" x2="692" y1="155" y2="155" class="tide-grid"/><text x="0" y="48">${high.toFixed(1)}m</text><text x="0" y="160">${low.toFixed(1)}m</text><path d="${path} L692,170 L48,170 Z" fill="url(#tideFill)"/><path d="${path}" class="tide-line"/>${markers}${nowLine}<line id="tideCursor" y1="28" y2="170"/><circle id="tideDot" r="6"/><text x="48" y="200">${hm(start)}</text><text x="370" y="200" text-anchor="middle">${hm(start+duration/2)}</text><text x="692" y="200" text-anchor="end">${hm(end)}</text></svg><div class="tide-reading"><label for="tideTime">查看预报潮位</label><output id="tideValue" aria-live="polite"></output></div><input id="tideTime" type="range" min="0" max="${rows.length-1}" value="0"><p class="marine-grid-note">拖动曲线或滑块查看各时刻 · 北京时间</p>`;
  const select=index=>{const row=rows[index];$('tideTime').value=String(index);$('tideValue').textContent=`${hm(row.time)} · ${row.height_m.toFixed(2)} m`;$('tideTime').setAttribute('aria-valuetext',`${time(row.time)}，潮位 ${row.height_m.toFixed(2)} 米`);$('tideCursor').setAttribute('x1',x(row.time));$('tideCursor').setAttribute('x2',x(row.time));$('tideDot').setAttribute('cx',x(row.time));$('tideDot').setAttribute('cy',y(row.height_m));};
  $('tideTime').addEventListener('input',e=>select(Number(e.target.value)));
  const svg=$('tidePlot');
  const pick=e=>{const p=new DOMPoint(e.clientX,e.clientY).matrixTransform(svg.getScreenCTM().inverse()),t=start+Math.max(0,Math.min(1,(p.x-48)/644))*duration;let index=0;rows.forEach((r,i)=>{if(Math.abs(r.time-t)<Math.abs(rows[index].time-t))index=i;});select(index);};
  svg.addEventListener('pointerdown',e=>{svg.setPointerCapture(e.pointerId);pick(e);});
  svg.addEventListener('pointermove',e=>{if(svg.hasPointerCapture(e.pointerId))pick(e);});
  let index=0;rows.forEach((r,i)=>{if(Math.abs(r.time-now)<Math.abs(rows[index].time-now))index=i;});select(index);
 }
 function render(data) {
  activeData=data;
  const days=[...new Set([...(data.heights||[]),...(data.extremes||[])].map(r=>day(r.time)))].sort().slice(0,3), today=day(Date.now()/1000);
  const point=data.response_point||{},pointLabel=Number.isFinite(point.latitude)&&Number.isFinite(point.longitude)?`${point.latitude.toFixed(3)}, ${point.longitude.toFixed(3)}`:'未提供';
  $('tideStatus').textContent='WorldTides 潮汐预报 · 未来三天';
  $('tideResult').innerHTML=`<div id="tideOverview" class="tide-overview"></div><div class="tide-days" role="group" aria-label="潮汐日期">${days.map((d,i)=>`<button type="button" class="chip" data-tide-day="${d}" aria-pressed="false">${d===today?'今天':d.slice(5)}</button>`).join('')}<button id="tideNow" type="button" class="btn btn-ghost btn-sm">回到当前</button></div><p id="tideRange" class="tide-range"></p><div id="tideDayChart"></div><div id="tideEvents" class="tide-events"></div><details class="tide-source"><summary>预测位置与数据说明 · ${esc(data.station||'模型预测点')}</summary><p>预测点：${esc(pointLabel)}${Number.isFinite(data.distance_km)?' · 距查询位置约 '+data.distance_km.toFixed(1)+' km':''}<br>潮高基准：${esc(data.datum||'供应商未提供，请勿当作实际水深')}<br>数据集：${esc(data.atlas||'未提供')}<br>获取于 ${esc(new Date(data.retrieved_at).toLocaleString('zh-CN',{timeZone:'Asia/Shanghai'}))}</p></details><p class="marine-grid-note tide-copyright">${esc(data.copyright)} <a href="https://www.worldtides.info/copyright" target="_blank" rel="noopener">WorldTides 数据来源与版权</a></p>`;
  document.querySelectorAll('[data-tide-day]').forEach(b=>b.addEventListener('click',()=>renderDay(b.dataset.tideDay)));
  $('tideNow').addEventListener('click',()=>{overview();renderDay(days.includes(day(Date.now()/1000))?day(Date.now()/1000):days[0]);});
  overview();renderDay(days.includes(today)?today:days[0]);
  clearInterval(timer);timer=setInterval(()=>{if(!document.hidden)overview();},60000);
 }

 let revision = 0;
 document.addEventListener('marinechange', () => {
  revision++; clearInterval(timer);activeData=null; $('tideResult').replaceChildren(); $('tideLoad').disabled = false;
  $('tideStatus').textContent = '点击查询所选位置的未来三天潮汐。';
 });
 document.addEventListener('DOMContentLoaded', () => {
  $('tideLoad').addEventListener('click', async () => {
   let token; try { token = localStorage.getItem('token'); } catch (_) {}
   if (!token) { $('tideStatus').innerHTML = '请先<a href="/login">登录</a>后查询潮汐。'; return; }
   const region = $('marineRegion').value;
   // The selected forecast carries the rounded GPS point without storing it locally.
   const position = window.marineTidePosition;
   const fallbackRegion = window.marineTideRegion;
   const located = region === 'current_position' || (region.startsWith('spot:') && !!position);
   const targetRegion = region.startsWith('spot:') ? fallbackRegion : region;
   if (!region || (located && !position) || (!located && !targetRegion)) { $('tideStatus').textContent = '请先选择区域或完成定位。'; return; }
   const params = new URLSearchParams(located ? {...position, days:3} : {region: targetRegion, days:3});
   const own = ++revision;
   clearInterval(timer); activeData=null;
   $('tideLoad').disabled = true; $('tideResult').replaceChildren(); $('tideStatus').textContent = '正在查询潮汐…';
   try {
    const response = await fetch('/api/weather/tide?' + params, {headers:{Authorization:'Bearer ' + token}});
    if (own !== revision) return;
    if (response.status === 401) throw Error('登录已过期，请重新登录。');
    if (!response.ok) throw Error('潮汐暂时无法查询。');
    const data = await response.json(); if (own !== revision) return;
    if (data.status !== 'ok') throw Error(data.message || '暂无潮汐数据。');
    render(data);
   } catch (error) { if (own === revision) $('tideStatus').textContent = error.message; }
   finally { if (own === revision) $('tideLoad').disabled = false; }
  });
 });
})();
