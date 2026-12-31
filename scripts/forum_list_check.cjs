const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const base=process.env.BASE||'http://127.0.0.1:18121';
assert.equal(new URL(base).hostname,'127.0.0.1');
const dir='docs/ui-upgrade/forum-list';
const stage=process.argv[2]==='before'?'before':'after';
const sizes=[[1440,900],[390,844],[1920,1080],[1366,768],[1280,800],[1024,768],[768,1024],[430,932],[375,812],[360,800]];
const images=Array.from({length:5},(_,i)=>`/static/uploads/forum/17_${String(i+1).padStart(32,'0')}.webp`);
const people=['远山','阿川','潮汐笔记','小渔','一叶轻舟','老陈','南岸','听风'];
const term=(key,label)=>({key,label,dimension:key.split(':')[0],active:true});
function fixture(path,i){
    const n=i%8, guide=path==='guides', count=[5,0,guide?1:0,1,0,2,0,0][n];
    const titles=guide?['新手入门：从选竿到调漂，读懂第一套台钓线组','春季野钓如何根据水温和风向选择钓位','海钓入门：看懂潮汐表，找准鱼口窗口','溪流路亚实战：浅滩与回水湾的标点选择','长竿短线，草洞走钓的绑线技巧','黑坑作钓如何判断鱼层变化','冬季水库作钓，深浅交界处怎么找？','海边礁石区的安全站位和装备清单']:
        ['钓友们集合！聊聊你今年最难忘的一次出钓经历','降温后的第一尾鲫鱼，在老地方等了两个小时','周末水库探钓，记录一下今天的收获','小河湾的清晨，水面刚起了一层薄雾','第一次用纺车轮，收线时总是打结怎么办？','分享一套适合新手的轻量装备','海边夜钓，大家习惯几点出发？','野塘走钓的几个小心得'];
    const channel=term('channel:'+['taiwan','wild','sea','lure','traditional','pay_pond'][n%6],['台钓','野钓','海钓','路亚','传统钓','黑坑'][n%6]);
    const topic=term('content_type:'+['discussion','catch','catch','field','question','equipment','event','experience'][n],['钓友交流','鱼获分享','鱼获分享','出钓实战','技术问答','装备交流','活动交流','经验心得'][n]);
    const replies=[23,0,4,7,11,3,1,5][n];
    const date=mins=>new Date(Date.now()-mins*60000).toISOString();
    return {id:i+1,section:guide?'guide':'community',tag:guide?'技术分享':n===1||n===2?'秀出鱼获':'钓友交流',title:titles[n],
        content:n===3?'':'天气转凉，沿着岸边找了一处避风的地方，记录这一次出钓的过程。',
        classification:guide?[channel,term('knowledge_topic:basics','入门基础')]:n?[topic,channel]:[topic],
        user_nickname:people[n],user_id:n+1,comment_count:replies,like_count:7,view_count:[13298,56,238,378,167,250,61,112][n],
        participants:people.slice(0,Math.min(4,replies)).map((_,j)=>({user_id:(n+j+1)%8+1,nickname:people[(n+j+1)%8]})),
        is_pinned:i===0,created_at:date(120+i*175),activity_at:date(replies?5+i*85:120+i*175),
        image_urls:images.slice(0,count),cover_url:count===5?images[2]:null};
}
function geometry(){
    const rows=[...document.querySelectorAll('.post-row')];
    const rect=el=>el.getBoundingClientRect();
    const lefts=row=>[...row.children].map(el=>rect(el).left);
    const first=rect(rows[0]), header=lefts(document.querySelector('.topic-header'));
    const footer=[...document.querySelectorAll('body nav,body footer')].find(el=>
        getComputedStyle(el).position==='fixed' && rect(el).bottom===innerHeight && rect(el).height);
    const limit=footer?rect(footer).top:innerHeight;
    const delta=innerWidth<768?0:Math.max(...rows.flatMap(row=>lefts(row).map((x,i)=>Math.abs(x-header[i]))));
    return {top:first.top,plain:rows[1].offsetHeight,image:first.height,full:rows.filter(r=>rect(r).bottom<=limit).length,
        overflow:document.documentElement.scrollWidth-innerWidth,delta,columns:lefts(rows[0]),
        titleDelta:Math.max(...rows.map(r=>Math.abs(rect(r.querySelector('h3')).left-rect(rows[0].querySelector('h3')).left)))};
}

async function interactions(page,path,width,posts,control){
    const rows=page.locator('.post-row'), first=rows.first(), button=first.locator('.post-row__cover');
    const dialog=page.locator('.post-image-viewer');
    const position=()=>dialog.locator('[role=status]').innerText();
    const settled=()=>page.waitForSelector('#postsContainer[aria-busy=false]');
    const search=async value=>{
        await page.fill('#searchInput',value);
        await page.press('#searchInput','Enter');
        await settled();
    };
    await button.locator('span').click();
    assert.equal(await position(),'3 / 5');
    await dialog.locator('img').evaluate(img=>img.decode());
    assert.equal(await dialog.locator('img').evaluate(i=>getComputedStyle(i).objectFit),'contain');
    await page.screenshot({path:`${dir}/preview-${path}-${width}.png`});
    if(width<768){
        const client=await page.context().newCDPSession(page);
        for(const [type,x] of [['touchStart',290],['touchMove',110],['touchEnd',0]])
            await client.send('Input.dispatchTouchEvent',{type,touchPoints:x?[{x,y:340}]:[]});
        await client.detach();
    }else await page.keyboard.press('ArrowRight');
    assert.equal(await position(),'4 / 5');
    await page.keyboard.press('ArrowLeft');
    assert.equal(await position(),'3 / 5');
    await page.keyboard.press('Escape');
    await dialog.waitFor({state:'detached'});
    assert.ok(await button.evaluate(b=>b===document.activeElement && scrollY===0));
    await rows.nth(3).locator('.post-row__cover').click();
    assert.equal(await dialog.locator('footer button:visible').count(),0);
    await dialog.locator('[data-close]').click();
    await dialog.waitFor({state:'detached'});
    // Selecting text must not trigger the delegated row navigation.
    const stat=rows.nth(1).locator('.topic-stat').first();
    await stat.evaluate(el=>{
        const selection=window.getSelection();
        selection.selectAllChildren(el);
        el.click();
        selection.removeAllRanges();
    });
    assert.equal(new URL(page.url()).pathname,`/${path}`);
    await page.evaluate(()=>{document.querySelector('#loadMoreWrap').hidden=true;});
    if(width===1440){
        await page.evaluate(items=>document.querySelector('#postsContainer').replaceChildren(...items.map(ForumList.row)),
            posts.slice(0,30).map(p=>({...p,image_urls:[]})));
        const plain=await page.evaluate(geometry);
        console.log(path,'text only',plain.full,plain.plain);
        assert.ok(plain.full>=7);
    }

    // Exercise the same renderer across sections without merging the real feeds.
    const mixed=[fixture('forum',0),fixture('forum',1),fixture('guides',2)];
    mixed[0].content=images[0];
    mixed[0].image_urls.push(images[0],images[0].replace('/static/uploads/forum/','/api/forum/thumbnails/'));
    mixed[2].content='';
    await page.evaluate(items=>document.querySelector('#postsContainer').replaceChildren(...items.map(ForumList.row)),mixed);
    await page.locator('.post-row__cover img').evaluateAll(imgs=>Promise.all(imgs.map(i=>i.decode())));
    assert.equal((await page.evaluate(geometry)).delta,0);
    assert.equal(await button.locator('span').innerText(),'5 图');
    assert.equal(await rows.nth(1).locator('img').count(),0);
    assert.equal(await rows.nth(2).locator('button img').count(),1);
    assert.equal(await rows.count(),3);
    await page.locator('#postsContainer').screenshot({path:`${dir}/mixed-${path}${width<768?'-mobile':''}.png`});
    await page.evaluate(items=>document.querySelector('#postsContainer').replaceChildren(...items.map(ForumList.row)),[
        {...mixed[0],title:'超长标题LongWord'.repeat(25),user_nickname:'很长的昵称'.repeat(20),view_count:123456789,comment_count:10001},
        {...mixed[2],title:'',view_count:null,comment_count:null},
        {...mixed[2],image_urls:['https://example.invalid/legacy.jpg']}
    ]);
    assert.equal((await page.evaluate(geometry)).overflow,0);
    assert.ok(await first.locator('h3').evaluate(el=>el.offsetHeight<=Math.ceil(2*parseFloat(getComputedStyle(el).lineHeight))));
    assert.match(await rows.nth(1).locator('h3').innerText(),/的图片分享/);
    assert.equal(await rows.nth(1).locator('.topic-stat').first().innerText(),'—');
    assert.equal(await rows.nth(2).locator('.post-row__cover img').count(),0);
    if(width<768){
        await search('钓');
        await page.locator('#loadMoreWrap').evaluate(el=>el.scrollIntoView());
        await rows.nth(59).waitFor();
        const link=rows.nth(40).locator('h3 a');
        await link.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
        const y=await page.evaluate(()=>scrollY);
        const destination=await link.evaluate(el=>el.href);
        await rows.nth(40).click({position:{x:4,y:4}});
        await page.waitForURL(destination);
        await page.waitForSelector('.post-actions');
        await page.goBack();
        await rows.nth(59).waitFor();
        assert.ok(Math.abs(await page.evaluate(()=>scrollY)-y)<=2);
        return;
    }
    const original=posts[0];
    for(const urls of [[images[3],...images.slice(0,3),images[4]],[images[3]],[]]){
        posts[0]={...original,image_urls:urls,cover_url:null};
        await search('附件');
        assert.equal(await button.count(),urls.length?1:0);
        assert.equal(await button.locator('span').count(),urls.length>1?1:0);
        if(urls.length) assert.ok((await button.locator('img').getAttribute('src')).endsWith(images[3].split('/').pop()));
    }
    posts[0]=original;
    const bad=images[2].replace('17_','18_');
    const good=images[0].replace('17_','19_');
    posts[0]={...original,cover_url:bad,image_urls:[bad,good]};
    control.broken=new Set([bad.split('/').pop()]);
    await search('坏图');
    await page.waitForFunction(name=>document.querySelector('.post-row img')?.src.endsWith(name),good.split('/').pop());
    const fourth=posts[3];
    posts[3]={...fourth,image_urls:[bad]};
    await search('失效');
    await rows.nth(3).locator('.post-row__cover').waitFor({state:'detached'});
    posts[3]=fourth;
    posts[0]=original;
    control.broken.clear();
    control.previewFail=true;
    await button.click();
    await dialog.locator('a:visible').waitFor();
    assert.equal(await dialog.locator('a').getAttribute('href'),'/forum/posts/1');
    await page.keyboard.press('Escape');
    control.previewFail=false;
    await search('空结果');
    assert.match(await page.innerText('#postsContainer'),/没找到/);
    control.fail=true;
    await search('重试');
    await page.getByText('重新加载内容').click();
    await settled();
    assert.equal(await rows.count(),30);
    await page.locator('[aria-controls=classificationFilters]').press('Enter');
    await page.waitForSelector('#classificationFilters');
    await page.locator('#classificationFilterFields select').first().selectOption({index:0});
    await settled();
    assert.ok(new URL(page.url()).searchParams.has('term'));
    await page.locator('[aria-controls=classificationFilters]').press('Enter');
    await page.click('#clearFilters');
    if(path==='guides'){
        await page.locator('[aria-controls=knowledgeDirectory]').press('Space');
        await page.locator('#classificationKnowledge a').first().click();
        assert.match(new URL(page.url()).searchParams.get('term'),/^knowledge_topic:/);
        await page.click('#clearFilters');
        await page.click('[aria-controls=knowledgeDirectory]');
    }
    await page.locator('.topic-meta button').first().click();
    await settled();
    const delayed=page.waitForRequest(r=>new URL(r.url()).searchParams.get('keyword')==='慢');
    await page.fill('#searchInput','慢');
    await page.press('#searchInput','Enter');
    await delayed;
    await search('钓');
    await page.click('[data-sort=active]');
    await settled();
    await page.waitForTimeout(400);
    assert.equal(await rows.count(),30);
    const url=page.url();
    assert.ok(new URL(url).searchParams.has('term'));
    control.duplicate=true;
    await page.locator('#loadMoreWrap').evaluate(el=>el.scrollIntoView());
    await rows.nth(58).waitFor();
    assert.equal(await rows.count(),59);
    const link=rows.nth(40).locator('h3 a');
    await link.evaluate(el=>el.scrollIntoView({block:'center',behavior:'instant'}));
    const y=await page.evaluate(()=>scrollY);
    const destination=await link.evaluate(el=>el.href);
    await rows.nth(40).locator('.topic-people').click();
    await page.waitForURL(destination);
    await page.waitForSelector('.post-actions');
    await page.goBack();
    await rows.nth(58).waitFor();
    await settled();
    assert.equal(page.url(),url);
    assert.equal(await page.inputValue('#searchInput'),'钓');
    const restored=await page.evaluate(()=>scrollY);
    assert.ok(Math.abs(restored-y)<=2,`restored ${restored} expected ${y}`);
    await page.locator('#loadMoreWrap').evaluate(el=>el.scrollIntoView());
    await rows.nth(63).waitFor();
    assert.equal(await rows.evaluateAll(rs=>new Set(rs.map(r=>r.querySelector('h3 a').href)).size),64);
    console.log(path,'interactions passed');
}
async function run(browser,path,width,height,theme,archive){
    const page=await browser.newPage({viewport:{width,height},reducedMotion:'reduce',hasTouch:width<768});
    page.setDefaultTimeout(6000);
    const errors=[],requests=[],control={broken:new Set()};
    let release;
    const gate=new Promise(resolve=>{release=resolve;});
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error'&&!m.text().includes('503')) errors.push(m.text());});
    await page.addInitScript(t=>localStorage.setItem('anglrlog.theme',t),theme);
    const posts=Array.from({length:65},(_,i)=>fixture(path,i));
    await page.route('**/*',async route=>{
        const url=new URL(route.request().url()), p=url.pathname, q=url.searchParams;
        if(url.origin!==base) return route.abort();
        if(p.startsWith('/api/forum/')||p.startsWith('/static/uploads/forum/')) requests.push(p);
        if(p.includes('/thumbnails/')||p.startsWith('/static/uploads/forum/')) {
            if(stage==='after')await gate;
            if(p.includes('/thumbnails/')?control.broken.has(p.split('/').pop()):control.previewFail)
                return route.fulfill({contentType:'image/webp',body:'invalid'});
            const index=images.findIndex(u=>u.endsWith(p.split('/').pop().replace(/^\d+_/,'17_')));
            const asset=['lake-wide','lake-mobile','coast-wide','coast-mobile','lake-wide-2x'][index];
            return route.fulfill({path:`app/static/images/brand/anglr-v5-20261218-${asset}.webp`});
        }
        if(['/api/forum/posts','/api/forum/posts/search'].includes(p)) {
            const offset=Number(q.get('skip'));
            if(control.fail){control.fail=false;return route.fulfill({status:503});}
            if(q.get('keyword')==='慢') await new Promise(resolve=>setTimeout(resolve,320));
            const data=posts.slice(offset,offset+Number(q.get('limit')));
            if(offset===30&&control.duplicate)data[0]=posts[29];
            return route.fulfill({json:['慢','空结果'].includes(q.get('keyword'))?[]:data});
        }
        if(p.startsWith('/api/forum/')) return route.fulfill({json:p.endsWith('/reading')?{related:[],latest:[]}:{...posts[0],comments:[]}});
        return route.continue();
    });
    await page.goto(`${base}/${path}`);
    await page.waitForSelector('.post-row');
    await page.evaluate(()=>document.fonts.ready);
    const initial=stage==='after'?await page.evaluate(geometry):null;
    release();
    if(initial) await page.locator('.post-row__cover img').first().evaluate(img=>img.decode());
    await page.waitForTimeout(350);
    if(archive) await page.screenshot({path:`${dir}/${stage}-${path}-${width}-${theme}.png`});
    const metrics=initial?await page.evaluate(geometry):await page.evaluate(()=>{
        const rows=[...document.querySelectorAll('.post-row')], first=rows[0].getBoundingClientRect();
        return {top:first.top,plain:rows[1].offsetHeight,image:first.height,full:rows.filter(r=>r.getBoundingClientRect().bottom<=innerHeight).length,overflow:document.documentElement.scrollWidth-innerWidth};
    });
    console.log(path,width,theme,JSON.stringify(metrics),errors);
    assert.equal(metrics.overflow,0);
    if(initial){
        assert.deepEqual(metrics,initial);
        assert.equal(await page.locator('html').getAttribute('data-bs-theme'),theme);
        assert.ok(metrics.delta<=2&&metrics.titleDelta<=2);
        assert.ok(!requests.some(p=>p.startsWith('/static/uploads/')||/^\/api\/forum\/posts\/\d/.test(p)));
        const rows=page.locator('.post-row');
        assert.equal(await rows.first().locator('.post-row__cover span').innerText(),'5 图');
        assert.equal(await rows.nth(1).locator('.post-row__cover').count(),0);
        assert.equal(await rows.nth(3).locator('.post-row__cover span').count(),0);
        assert.equal(await rows.first().locator('.topic-avatar:visible').count(),width>=1280?5:width>=1024?3:1);
        if(archive&&theme==='dark'){
            await page.locator('[data-theme-toggle]').first().evaluate(b=>b.click());
            assert.equal(await page.locator('html').getAttribute('data-bs-theme'),'light');
            assert.deepEqual(await page.evaluate(geometry),metrics);
            await page.locator('[data-theme-toggle]').first().evaluate(b=>b.click());
            await interactions(page,path,width,posts,control);
        }
    }
    assert.deepEqual(errors,[]);
    await page.close();
}
module.exports={fixture,images};
if(require.main===module) (async()=>{
    require('node:fs').mkdirSync(dir,{recursive:true});
    const browser=await chromium.launch({channel:process.env.BROWSER_CHANNEL||'chrome'});
    try {
        for(const path of ['forum','guides']) for(const [i,[width,height]] of sizes.entries()) {
            if(stage==='before'&&i>1) continue;
            for(const theme of i<2?['dark','light']:['dark']) await run(browser,path,width,height,theme,i<2);
        }
    } finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
