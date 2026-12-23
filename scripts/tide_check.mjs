// Simulated provider responses: never spends WorldTides credits.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';
const browser = await chromium.launch();
try {
 const ctx = await browser.newContext({ignoreHTTPSErrors:true,viewport:{width:Number(process.env.WIDTH||390),height:844}});
 await ctx.addInitScript(() => { Date.now = () => 1794184200000; });
 const page = await ctx.newPage();
 const errors=[]; page.on('pageerror',e=>errors.push(e.message));
 let calls=0, mode='ok', pending;
 const payload={status:'ok',station:'QINHUANGDAO <img src=x onerror=alert(1)>',datum:'MSL',atlas:'test',copyright:'test attribution',retrieved_at:new Date().toISOString(),response_point:{latitude:39.8,longitude:119.6},heights:[{time:1794182400,height_m:-.4},{time:1794186000,height_m:.6}],extremes:[{time:1794182400,height_m:-.4,type:'low'}]};
 payload.heights.push(...Array.from({length:96},(_,i)=>({time:1794189600+i*1800,height_m:Math.sin(i/4)})));
 payload.extremes.push({time:1794189600,height_m:.9,type:'high'},{time:1794204000,height_m:-.8,type:'low'});
 await page.route('**/api/weather/marine/**',route=>route.fulfill({json:route.request().url().includes('/regions')?{regions:[{id:'qinhuangdao',name:'秦皇岛',province:'河北'},{id:'yingkou',name:'营口',province:'辽宁'}]}:{status:'unavailable',hourly:[]}}));
 await page.route('**/api/weather/tide?**',async route=>{
  calls++; assert.equal(route.request().headers().authorization,'Bearer test-only');
  if(mode==='pending'){pending=()=>route.fulfill({json:payload});return;}
  await route.fulfill(mode==='expired'?{status:401,json:{detail:'expired'}}:{json:mode==='ok'?payload:{status:'limited',message:'查询额度已达上限'}});
 });
 await page.goto('https://127.0.0.1/marine');
 await page.waitForFunction(()=>document.querySelector('#marineRegion').value==='qinhuangdao');
 await page.waitForFunction(()=>!document.querySelector('#marineRefresh').disabled);
 assert.equal(calls,0);
 await page.locator('#tideLoad').click();
 assert.match(await page.locator('#tideStatus').innerText(),/登录/); assert.equal(calls,0);
 await page.evaluate(()=>localStorage.setItem('token','test-only'));
 await page.locator('#tideLoad').click();
 await page.locator('#tideTime').waitFor();
 await page.locator('#tideTime').fill('1');
 assert.match(await page.locator('#tideValue').innerText(),/0.60/);
 assert.equal(await page.locator('#tideResult img').count(),0);
 assert.match(await page.locator('#tideOverview').innerText(),/上涨趋势/);
 assert.match(await page.locator('#tideOverview').innerText(),/分后/);
 assert.equal(await page.locator('[data-tide-day]').count(),3);
 const spent=calls;
 await page.locator('[data-tide-day]').last().click();
 assert.match(await page.locator('#tideRange').innerText(),/数据不足/);
 await page.locator('#tideNow').click();
 assert.equal(await page.locator('[data-tide-day]').first().getAttribute('aria-pressed'),'true');
 const plot=await page.locator('#tidePlot').boundingBox();
 await page.mouse.click(plot.x+plot.width*.8,plot.y+plot.height*.5);
 assert.ok(Number(await page.locator('#tideTime').inputValue())>1);
 assert.equal(calls,spent,'date and chart interactions must not spend credits');
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.screenshot({path:'/tmp/tide-mobile.png',fullPage:true});
 mode='pending';
 await Promise.all([page.waitForRequest('**/api/weather/tide?**'), page.locator('#tideLoad').click()]);
 await page.locator('#marineRegion').selectOption('yingkou');
 if(pending) await pending();
 await page.waitForTimeout(150);
 assert.equal(await page.locator('#tideResult').innerText(),'');
 mode='limited'; await page.locator('#tideLoad').click();
 await page.waitForFunction(()=>document.querySelector('#tideStatus').textContent.includes('额度'));
 mode='expired'; await page.locator('#tideLoad').click();
 await page.waitForFunction(()=>document.querySelector('#tideStatus').textContent.includes('过期'));
 assert.deepEqual(errors,[]);
 console.log('OK: no automatic requests, login, trend, countdown, date switching, drag, chart, slider, escaped attribution, mobile layout, stale response, limits, expired login');
 await ctx.close();
} finally {await browser.close();}
