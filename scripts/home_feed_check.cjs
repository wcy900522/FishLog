const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {fixture,images}=require('./forum_list_check.cjs');
const base=process.env.BASE||'http://127.0.0.1:18121';
assert.equal(new URL(base).hostname,'127.0.0.1');
const before=process.argv[2]==='before';
const dir=process.env.HOME_FEED_DIR || 'docs/ui-upgrade/home-feed';
require('node:fs').mkdirSync(dir,{recursive:true});

async function check(browser,width,theme){
    const page=await browser.newPage({viewport:{width,height:width<768?844:960},reducedMotion:'reduce'});
    page.setDefaultTimeout(10000);
    const errors=[],originals=[],sorts=[];
    let mode='normal';
    page.on('pageerror',e=>errors.push(e.message));
    await page.addInitScript(t=>localStorage.setItem('anglrlog.theme',t),theme);
    await page.route('**/*',async route=>{
        const url=new URL(route.request().url()),path=url.pathname;
        if(url.origin!==base)return route.abort();
        if(path==='/api/forum/posts' && url.searchParams.get('section')==='community'){
            const sort=url.searchParams.get('sort');
            sorts.push(sort);
            if(mode==='fail')return route.fulfill({status:503});
            const posts=Array.from({length:Number(url.searchParams.get('limit'))},(_,i)=>fixture('forum',i));
            if(sort==='active')await new Promise(resolve=>setTimeout(resolve,350));
            if(sort==='hot')posts[0].title='热门样本';
            return route.fulfill({json:mode==='empty'?[]:posts});
        }
        if(path.startsWith('/static/uploads/forum/')||path.startsWith('/api/forum/thumbnails/')){
            if(path.startsWith('/static/')) originals.push(path);
            const i=images.findIndex(x=>x.endsWith(path.split('/').pop()));
            const asset=['lake-wide','lake-mobile','coast-wide','coast-mobile','lake-wide-2x'][i];
            return route.fulfill({path:`app/static/images/brand/anglr-v5-20261218-${asset}.webp`});
        }
        return route.continue();
    });
    await page.goto(base+'/',{waitUntil:'domcontentloaded'});
    const section=page.locator('#community'),rows=section.locator('article');
    await rows.first().waitFor();
    await section.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    await page.evaluate(()=>document.fonts.ready);
    await section.locator('button img').first().evaluate(i=>i.decode());
    await page.waitForTimeout(350);
    if([1440,390].includes(width))await section.screenshot({path:`${dir}/${before?'before':'after'}-${width}-${theme}.png`});
    const metrics=await section.evaluate(el=>({heights:[...el.querySelectorAll('article')].map(r=>r.offsetHeight),overflow:el.scrollWidth-el.clientWidth,pageOverflow:document.documentElement.scrollWidth-innerWidth}));
    console.log(width,theme,metrics);
    if(!before){
        assert.equal(metrics.overflow,0);
        assert.equal(metrics.pageOverflow,0);
        assert.equal(await rows.count(),5);
        assert.deepEqual(originals,[]);
        assert.equal(await rows.first().locator('.post-row__cover span').innerText(),'5 图');
        assert.equal(await rows.nth(1).locator('.post-row__cover').count(),0);
        assert.equal(await rows.nth(3).locator('.post-row__cover span').count(),0);
        assert.equal(await rows.first().locator('h3 a').getAttribute('href'),'/forum/posts/1');
        assert.equal(await rows.first().locator('.topic-meta a').getAttribute('href'),'/forum?term=content_type%3Adiscussion');
        await rows.first().locator('.post-row__cover').click();
        assert.equal(await page.locator('.post-image-viewer [role=status]').innerText(),'3 / 5');
        await page.keyboard.press('Escape');
        await page.locator('.post-image-viewer').waitFor({state:'detached'});
        const sort=s=>section.locator(`[data-sort="${s}"]`).click();
        await sort('active');
        await sort('hot');
        await page.waitForTimeout(450);
        assert.match(await rows.first().innerText(),/热门样本/);
        assert.equal(await section.locator('a.home-community__all').getAttribute('href'),'/forum?sort=hot');
        mode='empty';
        await sort('latest');
        await section.getByText('还没有讨论').waitFor();
        mode='fail';
        await sort('hot');
        const retry=section.getByRole('button',{name:'重新加载',exact:true});
        await retry.waitFor();
        mode='normal';
        await retry.click();
        await rows.first().waitFor();
        assert.deepEqual(sorts,['latest','active','hot','latest','hot','hot']);
        await section.locator('.home-community__write').evaluate(a=>{a.hidden=false;});
        assert.ok(await section.evaluate(el=>el.scrollWidth<=el.clientWidth));
        await rows.first().locator('.topic-stat').first().click();
        await page.waitForURL(base+'/forum/posts/1');
        assert.deepEqual(errors,[]);
    }
    await page.close();
}
(async()=>{
    const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
    try{
        for(const width of before?[1440,390]:[1440,390,1024,768,360,320]){
            for(const theme of [1440,390].includes(width)?['dark','light']:['dark']) await check(browser,width,theme);
        }
    }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
