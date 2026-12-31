const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const base=process.env.BASE || 'http://127.0.0.1:18121';
const host=process.env.DETAIL_HOST;
const live=base==='https://www.anglrlog.com';
const dir=process.env.OUTPUT||'.local-dev/spot-page';
fs.mkdirSync(dir,{recursive:true});
const sample={id:43, name:'老渔翁钓场',province:'北京市',city:'北京市',user_nickname:'北京钓友',target_species:'鲈鱼，白鲳，黑鱼，翘嘴，鲶鱼，银龙',tags:'路亚',best_season:'四季',fishing_status:'conditional_fishing',water_type:'pay_pond',coordinates_verified:true,coordinate_crs:'WGS84',coordinate_source:'reviewed',latitude:40.2477,longitude:116.63533,direct_navigation:true,description:'路亚及休闲垂钓基地，以黑鱼路亚竞技和高密度放鱼为特色。',fishing_status_source:'管理员审核确认 · https://www.anglrlog.com/spots/43',last_verified_at:'2026-12-25',classification:[{label:'经营性钓场',key:'venue_type:pay_pond',dimension:'venue_type',active:true}]};
const img='/static/images/brand/anglr-lake-island-20261228.webp';
const cases={
 43:sample,
 38:{id:38,name:'万泉河',province:'海南',city:'琼海',water_type:'river',description:'海南东部河流，水质较好。',fishing_status:'unknown'},
 44:{...sample,id:44,water_type:'sea',name:'海钓钓点'.repeat(12),image_url:[img,img,img].join(','),target_species:'鲫鱼、鲤鱼、草鱼、'.repeat(30).slice(0,255),catalog_data:{fishing_restrictions:'限制说明'.repeat(15),access_method:'沿岸',booking_required:true,sources:[{url:'https://example.org/',title:'资料来源',organization:'测试',license:'测试',verified_at:'2026-12-22'}]}},
 45:{id:45,name:'参考位置',area_reference:{latitude:31,longitude:120},water_type:'river',fishing_status:'prohibited'},
 46:{id:46,name:'个人存档',publish_status:'archived',water_type:'lake'}
};
async function check(browser,id){
 const page=await browser.newPage({viewport:{width:1440,height:960},reducedMotion:'reduce'});
 page.setDefaultTimeout(12000);
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.addInitScript(({id})=>{localStorage.setItem('anglrlog.theme','dark');if(id===46)localStorage.setItem('token','test-only')},{id});
 await page.route('**/*',r=>{
    const u=new URL(r.request().url()),path=u.pathname;
    if(r.request().method()!=='GET')return r.abort();
    if(live && /^https:\/\/t[0-7]\.tianditu\.gov\.cn$/.test(u.origin))return r.continue();
    if(u.origin!==base)return r.abort();
    if(!live&&path.startsWith('/api/')){
        if(path.includes('/catch-logs'))return r.fulfill({json:id===44?[{species:'鲈鱼',quantity:3,fishing_at:'2026-12-05',duration:140,photo_urls:[img,img,img],bait:'虾',note:'笔记'.repeat(100),wind_speed:1,temperature:22,pressure:1010}]:[]});
        if(path.startsWith('/api/spots/'))return r.fulfill({json:cases[id]});
        if(path==='/api/auth/me')return r.fulfill({json:{id:1,nickname:'测试钓友'}});
        return r.fulfill({status:503,json:{}});
    }
    return r.continue();
 });
 try{
    const sheet=page.waitForResponse(r=>r.url().includes('/spot_detail.css?'));
    const response=await page.goto(base+'/spots/'+id+(id===46?'?mine=1':''),{waitUntil:'domcontentloaded',timeout:35000});
    const css=await sheet;
    for(const r of [response,css]){
        assert.equal(r.status(),200);
        if(host)assert.equal((await r.serverAddr()).ipAddress.replace(/^::ffff:/,''),host);
    }
    assert.ok((await css.text()).replaceAll('\r','')===fs.readFileSync('app/static/css/pages/spot_detail.css','utf8').replaceAll('\r',''));
    await page.waitForSelector('#spot-status [data-status-badge]');
    await page.waitForFunction(()=>document.querySelector('#environmentWeather').dataset.state!=='loading',null,{timeout:20000});
    await page.evaluate(()=>document.fonts.ready);
    await page.waitForTimeout(live?900:150);
    assert.equal(await page.locator('#spotLoadError').isVisible(),false);
    if(id===38||id===46){
      assert.ok(await page.locator('#missingPosition').isVisible());
      assert.equal(await page.locator('#map').isVisible(),false);
    }
    if(id===45||id===38)assert.equal(await page.locator('#navigateBtn').isVisible(),false);
    if(id===46)assert.equal(await page.locator('#recordBtn').isDisabled(),true);
    if(id===44){
      assert.equal(await page.locator('#spot-target').innerText(),cases[id].target_species);
      assert.equal(await page.locator('#spot-gallery img').count(),3);
      assert.ok(await page.locator('#spot-stats').isVisible());
      assert.ok(await page.locator('#environmentMarine').isVisible());
    }
    console.log(id,await page.locator('#spot-name').textContent(),await page.locator('#environmentWeather').getAttribute('data-state'));
    for (const width of (live?[1440,1024,390,320]:[1440,1024,960,768,390,320])){
        await page.setViewportSize({width,height:width<768?844:960});
        await page.waitForTimeout(130);
        const metrics=await page.evaluate(()=>{
          const rect=sel=>document.querySelector(sel).getBoundingClientRect();
          const info=rect('.spot-info'),location=rect('.spot-location'),weather=rect('#environmentWeather');
          return {overflow:document.documentElement.scrollWidth-innerWidth,info:Math.round(info.height),map:Math.round(location.height),weather:Math.round(weather.width),sidebar:Math.round(location.bottom-info.bottom),overlap:location.height>0&&location.left<info.right-1&&location.top<info.bottom-1};
        });
        if(width===1440||width===390)await page.screenshot({path:dir+'/'+id+'-'+width+'.png',fullPage:true});
        assert.equal(metrics.overflow,0,JSON.stringify({width,metrics}));
        assert.equal(metrics.overlap,false);
        if(width>=960&&metrics.map)assert.equal(metrics.sidebar,0);
        if(width===1440||width===390)console.log(width,metrics);
    }
    await page.click('#correctSpot');
    assert.ok(await page.locator('#catalogCorrection').isVisible());
    await page.click('#correctSpot');
    await page.getByRole('link',{name:'查天气',exact:true}).click();
    const details=page.locator('#environmentWeather summary');
    if(await details.isVisible())await details.click();
    else assert.ok(await page.locator('#environmentWeatherStatus').innerText());
    await page.evaluate(()=>document.documentElement.setAttribute('data-bs-theme','light'));
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    assert.deepEqual(errors,[]);
 }catch(e){await page.screenshot({path:dir+'/failure-'+id+'.png',fullPage:true});console.log(id,errors);throw e;}
 finally{await page.close();}
}
(async()=>{
 const browser=await chromium.launch({channel:'chrome',args:host?['--no-proxy-server','--host-resolver-rules=MAP www.anglrlog.com '+host]:[]});
 try{for(const id of (live?[43,38]:[43,38,44,45,46]))await check(browser,id);}
 finally{await browser.close();}
})().catch(e=>{console.error(e.message.slice(0,500));process.exitCode=1});
