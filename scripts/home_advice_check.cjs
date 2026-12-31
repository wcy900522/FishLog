const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const base = process.env.BASE || 'http://127.0.0.1:18121';
const stage = process.argv[2] || 'after';
const dir = 'docs/ui-upgrade/home-advice/' + stage;
fs.mkdirSync(dir, {recursive:true});
const regions = [{id:'qinhuangdao',name:'秦皇岛',province:'河北',sea:'渤海'}, {id:'qingdao',name:'青岛'}, {id:'dalian',name:'大连'}];
const weather = (state='caution',codes=['cold']) => ({
    status:'ok',temperature:1,apparent_temperature:-3,weather:'晴',pressure:1018,wind_speed:2.3,gusts:12.2,humidity:48,
    retrieved_at:new Date(Date.now()-10000).toISOString(),
    assistant:{timezone:'Asia/Shanghai',pressure_type:'msl',rain:{incomplete:false,intervals:[]},
        assessment:{state,primary:codes.slice(0,2),hazards:[],reasons:codes.map(code=>({code})),missing:[],basis:{wind_speed:2.3,gusts:12.2,weather:'晴'}}}
});
const marine = (row={}) => ({
    retrieved_at:new Date(Date.now()-10000).toISOString(),marine_available:true,
    hourly:[{time:Math.floor(Date.now()/1000),wave_height:.5,wind_speed_10m:2.5,wind_gusts_10m:5.2,sea_surface_temperature:.7,...row}]
});
const switchTo = async (page,id) => {
    const btn = page.locator('.forecast-switch [aria-controls="environment'+id+'"]');
    if(await btn.isVisible())await btn.click();
};
async function main(){
    const browser = await chromium.launch({channel:'chrome'});
    const errors=[];
    try{
        const page=await browser.newPage({viewport:{width:1440,height:950},reducedMotion:'reduce'});
        page.setDefaultTimeout(8000);
        page.on('pageerror',e=>errors.push(e.message));
        await page.addInitScript(()=> {
            localStorage.setItem('anglrlog.theme','dark');
            localStorage.setItem('anglr.weather.city.wgs84.v2',JSON.stringify({name:'北京',lat:39.9,lng:116.4}));
        });
        let getWeather=()=>weather(), getMarine=()=>marine();
        await page.route('**/*',async r=>{
            const u=new URL(r.request().url());
            if(u.origin!==base || r.request().method()!=='GET')return r.abort();
            const reply=async promise=>{
                const json=await promise;
                return r.fulfill({json:json||{},status:json?200:503});
            };
            if(u.pathname==='/api/weather/current')return reply(getWeather(u));
            if(u.pathname==='/api/weather/marine/regions')return reply({regions});
            if(u.pathname==='/api/weather/marine/forecast')return reply(getMarine(u));
            return r.continue();
        });
        await page.goto(base+'/',{waitUntil:'domcontentloaded'});
        const ready=()=>page.waitForFunction(()=>['environmentWeather','environmentMarine'].every(id=>document.getElementById(id).dataset.state==='ready'));
        await ready();
        await page.evaluate(()=>document.fonts.ready);
        const themeButton=page.locator('[data-theme-toggle]:visible').first();
        for(const theme of ['dark','light']){
            await page.setViewportSize({width:1440,height:950});
            if(theme==='light')await themeButton.click();
            await page.waitForFunction(t=>document.documentElement.dataset.bsTheme===t,theme);
            for(const width of [1920,1440,1280,1024,768,390,360,320]){
                await page.setViewportSize({width,height:1000});
                for(const panel of (width>=1024?['both']:['Weather','Marine'])){
                    if(panel!=='both')await switchTo(page,panel);
                    await page.locator('#fishingEnvironment').screenshot({path:dir+'/'+theme+'-'+width+'-'+panel+'.png',animations:'disabled'});
                    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),theme+width);
                    if(stage!=='before')await checkLayout(page);
                }
            }
            console.log('PASS',stage,theme,'8 widths');
        }
        if(stage!=='before')await boundaries(page,{weather:fn=>getWeather=fn,marine:fn=>getMarine=fn},ready);
        assert.deepEqual(errors,[]);
    }catch(e){console.error(errors);throw e;}finally{await browser.close();}
}
main().catch(e=>{console.error(e);process.exitCode=1});
async function checkLayout(page){
    const issues=await page.locator('.forecast-advice:visible').evaluateAll(boxes=>{
        const errors=[];
        for(const box of boxes){
            const rect=box.getBoundingClientRect(),row=box.parentElement.getBoundingClientRect(),reading=box.previousElementSibling.getBoundingClientRect();
            const stacked=rect.top>=reading.bottom;
            if(stacked ? Math.abs(rect.width-row.width)>1 : Math.abs(rect.top+rect.height/2-reading.top-reading.height/2)>1)errors.push('alignment');
            if(innerWidth<=390&&!stacked)errors.push('mobile');
            for(const el of [box,...box.querySelectorAll('p,strong,span')])if(el.scrollWidth>el.clientWidth+1&&el!==box)errors.push(el.tagName+' overflow');
            if(box.querySelectorAll('[data-icon]').length!==4||[...box.querySelectorAll('[data-icon]')].filter(e=>getComputedStyle(e).display!=='none').length!==1)errors.push('icon');
            if(getComputedStyle(box.querySelector('.forecast-advice__waves')).pointerEvents!=='none')errors.push('waves');
        }
        return errors;
    });
    assert.deepEqual(issues,[]);
}
async function contrast(page){
    const result = await page.evaluate(()=>{
        const ctx=document.createElement('canvas').getContext('2d');
        const lum=color=>{
            ctx.fillStyle=color;
            ctx.fillRect(0,0,1,1);
            const [r,g,b]=[...ctx.getImageData(0,0,1,1).data].map(n=>n/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4);
            return .2126*r+.7152*g+.0722*b;
        };
        const box=document.getElementById('environmentAssessment'),prev=box.dataset.assessment;
        const rows=[];
        for(const state of ['good','caution','avoid','unknown']){
            box.dataset.assessment=state;
            const bg=lum(getComputedStyle(box).backgroundColor);
            const ratios=['strong','.forecast-advice__scope','p'].map(s=>{
                const fg=lum(getComputedStyle(box.querySelector(s)).color);
                return Number(((Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05)).toFixed(2));
            });
            rows.push([state,...ratios]);
        }
        box.dataset.assessment=prev;
        return rows;
    });
    console.log(await page.locator('html').getAttribute('data-bs-theme'),'status/scope/text',result);
    for(const row of result)assert(row.slice(1).every(n=>n>=4.5));
}
async function boundaries(page,set,ready){
    const el=id=>page.locator('#environment'+id);
    const state=async(id,value)=>page.waitForFunction(([id,value])=>document.getElementById('environment'+id).dataset.assessment===value,[id,value]);
    const city=async name=>{
        await el('CityOpen').click();
        await el('CityPresets').getByText(name,{exact:true}).click();
    };
    const region=async name=>el('MarineQuickRegions').getByText(name,{exact:true}).click();
    const summary=()=>el('AssessmentSummary').innerText();
    const sea=()=>el('MarineAssessmentSummary').innerText();
    const snap=async name=>page.locator('#fishingEnvironment').screenshot({path:dir+'/'+name+'.png',animations:'disabled'});
    await page.setViewportSize({width:1440,height:950});
    const toggle=page.locator('[data-theme-toggle]:visible').first();
    for(let i=0;i<2;i++){await contrast(page);await toggle.click();}
    assert.equal(await el('City').innerText(),'北京');
    assert.equal(await el('Sea').innerText(),'秦皇岛');
    await page.locator('#environmentWeather summary').click();
    await page.locator('#environmentMarine summary').click();
    assert.match(await el('AssessmentBasis').innerText(),/风速.*阵风/);
    assert.match(await el('WaveBasis').innerText(),/阵风.*网格预报.*出海安全许可/);
    assert.match(await el('MarineLink').getAttribute('href'),/region=qinhuangdao/);
    await snap('details');
    await page.locator('#environmentWeather summary').click();
    await page.locator('#environmentMarine summary').click();
    set.weather(()=>null);set.marine(()=>null);
    await city('上海');await region('青岛');
    await el('WeatherRetry').waitFor();await el('MarineRetry').waitFor();
    await state('Assessment','unknown');await state('MarineAssessment','unknown');
    await snap('failure');
    set.weather(()=>weather('good',['calm']));set.marine(()=>marine({wind_gusts_10m:null}));
    await el('WeatherRetry').click();await el('MarineRetry').click();await ready();
    await state('Assessment','good');await state('MarineAssessment','unknown');
    assert.match(await sea(),/缺少阵风/);
    assert(!(await el('WeatherRetry').isVisible())&&!(await el('MarineRetry').isVisible()));
    await snap('missing');
    let finishCity,finishSea;
    const delayedCity=new Promise(resolve=>finishCity=resolve),delayedSea=new Promise(resolve=>finishSea=resolve);
    set.weather(()=>delayedCity);set.marine(()=>delayedSea);
    await city('杭州');await region('大连');
    await state('Assessment','unknown');await state('MarineAssessment','unknown');
    assert.match(await summary(),/正在获取/);assert.match(await sea(),/正在同步/);
    const missing=weather('unknown',['incomplete']);
    missing.assistant.assessment.missing=['阵风','降水'];missing.assistant.rain={incomplete:true,intervals:[]};
    set.weather(()=>missing);set.marine(()=>marine({wave_height:.6}));
    await city('广州');await region('秦皇岛');await ready();
    finishCity(weather('good',['calm']));finishSea(marine({wave_height:4}));
    await toggle.click();await toggle.click();
    assert.equal(await el('City').innerText(),'广州');
    assert.equal(await el('Sea').innerText(),'秦皇岛');
    assert.match(await summary(),/缺少阵风、降水/);assert.doesNotMatch(await summary(),/暂无降水信号/);
    await state('MarineAssessment','caution');assert.match(await sea(),/0.6/);
    set.weather(()=>weather('unexpected',['calm']));await city('北京');await ready();
    await state('Assessment','unknown');assert.doesNotMatch(await summary(),/未触发/);
    const expiry=weather('good',['calm']);
    set.weather(()=>{expiry.assistant.assessment.valid_until=Date.now()/1000+1;return expiry;});
    set.marine(()=>({...marine(),retrieved_at:new Date(Date.now()-899000).toISOString()}));
    await city('上海');await region('大连');await ready();
    await state('Assessment','good');await state('MarineAssessment','good');
    await state('Assessment','caution');await state('MarineAssessment','caution');
    assert.match(await summary(),/过期/);assert.match(await sea(),/较早/);
    const codes=['thunder_hail','heavy_rain','strong_wind','strong_gusts','very_low_visibility'];
    const danger=weather('avoid',codes);
    danger.assistant.assessment.hazards=danger.assistant.assessment.reasons;
    set.weather(()=>danger);
    set.marine(()=>marine({wave_height:1.3,wind_speed_10m:15,wind_gusts_10m:18,swell_wave_height:1.1}));
    await city('北京');await region('青岛');await ready();
    await state('Assessment','avoid');await state('MarineAssessment','avoid');
    assert.match(await summary(),/雷暴伴冰雹.*强阵风.*能见度/);
    assert.match(await sea(),/浪高.*阵风.*涌浪/);assert.doesNotMatch(await sea(),/同钓点/);
    await snap('risk');await toggle.click();await snap('risk-dark');
    await page.setViewportSize({width:320,height:1100});
    for(const scale of ['100%','150%','200%']){
        await page.evaluate(size=>document.documentElement.style.fontSize=size,scale);
        for(const id of ['Weather','Marine']){
            await switchTo(page,id);await checkLayout(page);
            await snap('risk-'+id+'-'+parseInt(scale));
            assert(await page.locator('.forecast-advice:visible .forecast-advice__waves').isHidden());
            assert(await page.locator('.forecast-advice:visible').evaluate(e=>e.getBoundingClientRect().right<=innerWidth && e.querySelector('p').getBoundingClientRect().bottom<=e.getBoundingClientRect().bottom));
        }
    }
    console.log('PASS details, retry, separate places, delayed replies, missing, unknown, expiry, long risks and text zoom');
}
