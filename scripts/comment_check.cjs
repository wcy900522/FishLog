const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const base = 'http://127.0.0.1:18137';
const out = 'docs/ui-upgrade/comment-system/screenshots';
const password = fs.readFileSync('.local-dev/comment-check.env','utf8').match(/^LOCAL_USER_PASSWORD=(.+)$/m)[1].trim();

async function login(i=0) {
    const r = await fetch(base+'/api/auth/login', {method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({email:'reader'+i+'@example.com',password})});
    assert.equal(r.status,200);
    return (await r.json()).access_token;
}
const mode = process.argv[2] || 'all';
const errors = [];
const action = name => '[data-action="'+name+'"]';
const wait = (page, ms=300) => page.waitForTimeout(ms);
async function setup(browser,token,width=1440,height=900,theme='dark') {
    const page = await browser.newPage({viewport:{width,height},isMobile:width<768,hasTouch:width<768});
    page.setDefaultTimeout(12000);
    page.setDefaultNavigationTimeout(30000);
    page.on('pageerror',e=>{errors.push(e.message);console.error(e);});
    page.on('console',msg=>{if(msg.type()==='error'&&!msg.text().includes('Failed to load resource')) errors.push(msg.text());});
    await page.addInitScript(({token,theme})=>{
        if(token) localStorage.setItem('token',token);
        localStorage.setItem('anglrlog.theme',theme);
    },{token,theme});
    return page;
}
async function visit(page,id,scroll=true){
    await page.goto(base+'/forum/posts/'+id,{waitUntil:'domcontentloaded'});
    await page.waitForSelector('.comment-dock',{state:'attached'});
    if(scroll) await into(page,'#comments','start');
}
async function into(page,sel,block='center'){
    await page.locator(sel).first().evaluate((el,block)=>el.scrollIntoView({block,behavior:'instant'}),block);
    await wait(page,100);
}
async function geometry(page){
    return page.evaluate(()=>{
        const element = s=>document.querySelector(s);
        const box = s=>element(s)?.getBoundingClientRect();
        const dock=box('.comment-dock'), main=box('.post-card');
        const last=box('.comment-thread:last-child'), end=box('#readingContinue');
        return {height:dock.height,top:dock.top,bottom:dock.bottom,alignment:Math.abs(dock.left-main.left)+Math.abs(dock.right-main.right),
            overflow:document.documentElement.scrollWidth-innerWidth,last:last?.bottom,end:end.top,
            visible:getComputedStyle(element('.comment-dock')).visibility,
            tab:box('#tabbar').height,editor:box('#newComment').height,
            send:box('#submitCommentBtn').bottom,focus:document.activeElement.id,
            avatar:[...document.querySelectorAll('#postContent .avatar')].every(el=>el.offsetWidth===el.offsetHeight)};
    });
}
async function screenshots(browser,token,width,theme) {
    const mobile=width<768;
    const page=await setup(browser,token,width,mobile?844:900,theme);
    const capture=async name=>{
        await wait(page);
        console.log(width,theme,name,JSON.stringify(await geometry(page)));
        await page.screenshot({path:out+'/after/'+(mobile?'mobile':'pc')+'-'+theme+'-'+name+'.png'});
    };
    await visit(page,7);
    await capture('default');
    await into(page,'.comment-thread:nth-child(14)');
    await capture('sticky');
    await page.click('.dock-prompt');
    await page.fill('#newComment','我一般先看水流，再试试铁板落底的速度。');
    await capture('editor');
    await page.keyboard.press('Escape');
    await visit(page,8);
    await capture('threads');
    await page.locator('.thread-replies [data-action=reply]').first().click();
    await capture('reply');
    await page.keyboard.press('Escape');
    await page.evaluate(()=>window.scrollTo({top:document.body.scrollHeight,behavior:'instant'}));
    await capture('end');
    if(!mobile) {
        for(const id of [1,2]) { await visit(page,id); await capture(id===1?'empty':'one'); }
    }
    await page.close();
}
async function matrix(browser,token) {
    for (const [width,height] of [[1920,1080],[1440,900],[1366,768],[1280,800],[1024,768],[768,1024],[430,932],[390,844],[375,812],[360,800]]) {
        for(const theme of ['dark','light']) {
            const page=await setup(browser,token,width,height,theme);
            const mobile=width<768;
            await visit(page,7,false);
            const initial=await geometry(page);
            assert.ok(mobile ? initial.tab===0 && initial.bottom===height : initial.visible==='hidden'||initial.top>=height);
            assert.equal(await page.getAttribute('html','data-bs-theme'),theme);
            await into(page,'#comments','start');
            await wait(page,210);
            const g=await geometry(page);
            assert.equal(g.visible,'visible');
            assert.equal(g.bottom,height);
            assert.equal(g.height,mobile?56:60);
            assert.equal(g.alignment+g.overflow,0);
            assert.equal(await page.locator('.comment-dock').count(),1);
            assert.equal(await page.locator('#newComment').count(),1);
            assert.ok(g.avatar);
            await page.click(action('write'));
            assert.equal((await geometry(page)).focus,'newComment');
            await page.fill('#newComment','鱼'.repeat(2000));
            await wait(page,100);
            const expanded=await geometry(page);
            assert.ok(expanded.height<=300 && expanded.send<=height && expanded.overflow===0);
            await page.keyboard.press('Escape');
            await into(page,'.comment-thread:nth-child(12)');
            await page.locator('.comment-thread:nth-child(12) '+action('reply')).click();
            await wait(page,250);
            const reply=await geometry(page);
            assert.equal(reply.focus,'newComment');
            assert.ok(reply.send<=height && reply.overflow===0 && reply.alignment===0);
            await page.keyboard.press('Escape');
            await into(page,action('more'));
            const end=await geometry(page);
            const more=await page.locator(action('more')).boundingBox();
            assert.ok(end.top>=more.y+more.height-1 && end.bottom<end.end);
            await into(page,'.comment-thread:nth-child(12)');
            assert.equal((await geometry(page)).bottom,height);
            console.log(width,height,theme,'PASS',g.height,expanded.height);
            await page.close();
        }
    }
}
async function sizes(browser,token){
    const page=await setup(browser,token);
    const sizes=[0,1,3,10,50,100,500,34];
    for(const [index,count] of sizes.entries()){
        await visit(page,index+1);
        assert.equal(await page.locator('#commentsTitle span').innerText(),String(count));
        const roots=page.locator('.comment-thread');
        const total=index===7?10:count;
        assert.equal(await roots.count(),Math.min(total,30));
        for(let n=30;n<total;n+=30) {
            await into(page,action('more'));
            const last=await roots.last().boundingBox();
            await page.click(action('more'));
            await page.waitForFunction(n=>document.querySelectorAll('.comment-thread').length>n,n);
            const moved=await roots.nth(n-1).boundingBox();
            assert.ok(Math.abs(last.y-moved.y)<3,'paging shifted reading position');
        }
        assert.equal(new Set(await roots.evaluateAll(rows=>rows.map(r=>r.dataset.root))).size,total);
        if(!count) assert.ok(await page.isVisible('.discussion-empty'));
        await page.evaluate(()=>scrollTo({top:document.body.scrollHeight,behavior:'instant'}));
        await wait(page,180);
        const g=await geometry(page);
        assert.ok((!count||Math.abs(g.top-g.last)<2)&&g.bottom<=g.end&&g.overflow===0);
        console.log('count PASS',count);
    }
    await page.close();
}
async function api(token, path, method='GET', body, status=200){
    const response=await fetch(base+'/api/forum/'+path,{method,headers:{...(token?{Authorization:'Bearer '+token}:{}),
        'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});
    const text=await response.text();
    assert.equal(response.status,status,path+' '+text.slice(0,180));
    return JSON.parse(text);
}
async function backend(token) {
    const other=await login(2), muted=await login(4);
    const url='posts/1/comments';
    const initial=(await api(token,url)).comment_count;
    const data={content:'原始评论',request_key:crypto.randomUUID()};
    const [root,duplicate]=await Promise.all([api(token,url,'POST',data),api(token,url,'POST',data)]);
    assert.equal(root.id,duplicate.id);
    assert.equal(root.comment_count,initial+1);
    await api(token,url,'POST',{...data,content:'其他'},409);
    await api(null,url,'POST',data,401);
    await api(muted,url,'POST',data,403);
    for(const content of ['   ','鱼'.repeat(2001)]) await api(token,url,'POST',{content},422);
    const payload={content:'海'.repeat(2000),parent_id:root.id,reply_to_user_id:999,user_id:999,root_id:999};
    await api(other,'posts/2/comments','POST',payload,409);
    const reply=await api(other,url,'POST',payload);
    assert.equal(reply.reply_to_user_id,root.user_id);
    assert.equal(reply.root_id,root.id);
    const nested=await api(token,url,'POST',{content:'回复二级',parent_id:reply.id});
    assert.equal(nested.reply_to_user_id,reply.user_id);
    assert.equal(nested.root_id,root.id);
    await api(other,'comments/'+root.id,'PUT',{content:'改'},403);
    await api(other,'comments/'+root.id,'DELETE',null,403);
    const edited=await api(token,'comments/'+root.id,'PUT',{content:'新内容'});
    assert.equal(edited.content,'新内容');
    await api(token,'comments/'+root.id,'DELETE');
    await api(other,url,'POST',payload,409);
    const remaining=await api(null,url);
    const placeholder=remaining.comments.find(c=>c.id===root.id);
    assert.ok(placeholder.deleted&&!placeholder.content&&!placeholder.replies[0].reply_to_user_id);
    assert.equal(remaining.comment_count,initial+2);
    await api(other,'comments/'+reply.id,'DELETE');
    await api(token,'comments/'+nested.id,'DELETE');
    assert.equal((await api(null,url)).comment_count,initial);
    console.log('API PASS');
}
async function flows(browser,token){
    const page=await setup(browser,token);
    const input=page.locator('#newComment');
    const roots=page.locator('.comment-thread');
    const button=name=>page.locator(action(name));
    async function loadTo(n) {
        while(await roots.count()<n){
            const count=await roots.count();
            await into(page,action('more'));
            await button('more').click();
            await roots.nth(count).waitFor();
        }
    }
    async function remove(id){
        await into(page,'#comment-'+id);
        await page.locator('#comment-'+id+' '+action('delete')).click();
        await page.click('#anglrConfirmOk');
        await page.locator('#comment-'+id).waitFor({state:'detached'});
    }
    await visit(page,7);
    const total=Number(await page.locator('#commentsTitle span').innerText());
    await button('write').click();
    await input.fill('钓'.repeat(222));
    await input.press('Enter');
    assert.ok((await input.inputValue()).endsWith('\n'));
    await input.press('Escape');
    await page.click('[data-sort=latest]');
    await page.waitForSelector('[data-sort=latest][aria-pressed=true]');
    let first=Number(await roots.first().getAttribute('data-root'));
    await loadTo(50);
    assert.ok(first>Number(await roots.last().getAttribute('data-root')));
    await into(page,'#comments','start');
    await page.click('[data-sort=oldest]');
    await page.waitForSelector('[data-sort=oldest][aria-pressed=true]');
    await loadTo(50);
    await into(page,'.comment-thread:nth-child(50)');
    const y=await page.evaluate(()=>scrollY);
    await page.click('.dock-prompt');
    assert.equal((await input.inputValue()).length,223);
    await input.fill('第 50 条旁边发表的普通评论');
    await input.dispatchEvent('compositionstart');
    await input.press('Control+Enter');
    await input.dispatchEvent('compositionend');
    assert.equal(await input.isVisible(),true);
    let attempts=0;
    const requests=[];
    await page.route('**/posts/7/comments',async route=>{
        if (route.request().method()!=='POST') return route.continue();
        attempts++;
        requests.push(route.request().postDataJSON());
        if(attempts===1) {
            const saved=await route.fetch();
            assert.equal(saved.status(),200);
            return route.fulfill({status:503,json:{detail:'模拟响应丢失'}});
        }
        await wait(page,180);
        return route.continue();
    });
    await input.press('Control+Enter');
    await page.waitForSelector('#submitCommentBtn:enabled');
    assert.equal(await input.inputValue(),'第 50 条旁边发表的普通评论');
    await page.evaluate(()=>{for(let i=0;i<3;i++)document.querySelector('#submitCommentBtn').click();});
    await page.waitForSelector('.comment-notice button');
    assert.equal(attempts,2);
    assert.equal(requests[0].request_key,requests[1].request_key);
    assert.equal(Number(await page.locator('#commentsTitle span').innerText()),total+1);
    assert.ok(Math.abs(await page.evaluate(()=>scrollY)-y)<3);
    await page.click('.comment-notice button');
    const mine=page.locator('.comment').filter({hasText:'第 50 条旁边发表的普通评论'}).last();
    await mine.waitFor();
    const id=await mine.getAttribute('data-id');
    await mine.locator(action('edit')).click();
    await input.fill('已更新这条评论');
    await button('send').click();
    await page.waitForSelector('#comment-'+id+' .comment__content:text("已更新这条评论")');
    await remove(id);
    console.log('50th, IME, sort, scroll, lost response, edit/delete PASS');
    await visit(page,7);
    await loadTo(100);
    await into(page,'.comment-thread:nth-child(100)');
    const hundred=roots.nth(99);
    await hundred.locator(action('reply')).click();
    await input.fill('给第 100 条的回复');
    await roots.nth(98).locator(action('reply')).click();
    assert.equal(await input.inputValue(),'');
    await input.fill('给 99 的草稿');
    await button('cancel').click();
    assert.equal(await input.inputValue(),'');
    await hundred.locator(action('reply')).click();
    assert.equal(await input.inputValue(),'给第 100 条的回复');
    await input.press('Meta+Enter');
    const posted=hundred.locator('.thread-replies .comment');
    await posted.waitFor();
    assert.equal(requests.at(-1).parent_id,Number(await hundred.getAttribute('data-root')));
    await remove(await posted.getAttribute('data-id'));
    console.log('100th, draft switching, Cmd+Enter PASS');
    await visit(page,8);
    const replies=roots.first().locator('.thread-replies .comment');
    assert.equal(await replies.count(),3);
    await replies.nth(1).locator(action('reply')).click();
    await input.fill('二级回复验证');
    await button('send').click();
    await replies.nth(3).waitFor();
    assert.ok((await replies.nth(3).innerText()).includes('回复 阿舟'));
    const replyId=await replies.nth(3).getAttribute('data-id');
    for(let i=0;i<3;i++) {
        const before=await replies.count();
        await into(page,action('expand'));
        await button('expand').first().click();
        await page.waitForFunction(n=>document.querySelectorAll('.thread-replies .comment').length>n,before);
        assert.ok(await replies.count()<=before+10);
    }
    assert.equal(await replies.count(),25);
    assert.equal(new Set(await replies.evaluateAll(elements=>elements.map(row=>row.dataset.id))).size,25);
    assert.equal(await page.locator('.thread-replies .thread-replies').count(),0);
    await remove(replyId);
    await button('fold').first().click();
    assert.equal(await replies.count(),3);
    await into(page,'#comments','start');
    const like=roots.first().locator(':scope > .comment '+action('like'));
    if(await like.isEnabled()) await like.click();
    await page.waitForSelector('.comment [data-action=like][aria-pressed=true]');
    console.log('nested replies, paging, collapse, like PASS');
    await page.close();
}
async function phone(browser,token) {
    const page=await setup(browser,token,390,844);
    await visit(page,7,false);
    assert.equal((await geometry(page)).tab,0);
    const postLike=page.locator('.dock-mobile[data-like-post]');
    if(await postLike.isEnabled()) await postLike.tap();
    await page.waitForSelector('.dock-mobile[data-like-post][aria-pressed=true]');
    await page.tap('.dock-prompt');
    const input=page.locator('#newComment');
    await input.fill('春天出海'.repeat(100));
    // Exercise browser resizing and a separate visual viewport (keyboard overlay) independently.
    await page.setViewportSize({width:390,height:395});
    await wait(page,300);
    assert.ok((await geometry(page)).send<=395);
    await page.setViewportSize({width:390,height:844});
    await wait(page);
    await page.tap(action('collapse'));
    await into(page,'.comment-thread:nth-child(10)');
    const original=await page.evaluate(()=>scrollY);
    await page.locator('.comment-thread:nth-child(10) '+action('reply')).tap();
    await input.fill('手机回复');
    await page.evaluate(()=>{
        Object.defineProperty(visualViewport,'height',{configurable:true,value:330});
        visualViewport.dispatchEvent(new Event('resize'));
    });
    await wait(page);
    const active=await geometry(page);
    assert.ok(active.send>0&&active.send<=330&&active.editor>=40);
    const target=await page.locator('.comment-thread:nth-child(10) .comment').boundingBox();
    assert.ok(target.y+target.height<=active.top+1);
    await page.evaluate(()=>{
        delete visualViewport.height;
        visualViewport.dispatchEvent(new Event('resize'));
    });
    await wait(page);
    await page.tap(action('collapse'));
    await wait(page);
    assert.ok(Math.abs(await page.evaluate(()=>scrollY)-original)<3);
    assert.equal((await geometry(page)).bottom,844);
    await page.tap('.dock-prompt');
    assert.equal(await input.inputValue(),'手机回复');
    await page.setViewportSize({width:844,height:390});
    await wait(page);
    const rotated=await geometry(page);
    assert.ok(rotated.send<=390 && rotated.overflow===0);
    await page.setViewportSize({width:390,height:844});
    await page.evaluate(()=>document.querySelector('[data-theme-toggle]').click());
    assert.equal(await page.getAttribute('html','data-bs-theme'),'light');
    await page.tap(action('collapse'));
    await page.goto(base+'/forum');
    await page.waitForSelector('#tabbar');
    assert.equal(await page.locator('.comment-dock').count(),0);
    await page.close();
    console.log('mobile viewport, orientation, navigation PASS');
}
async function special(browser,token) {
    const guest=await setup(browser,null);
    await visit(guest,8);
    assert.equal(await guest.locator('.dock-prompt').innerText(),'登录后参与讨论');
    const target=guest.locator('.thread-replies .comment').nth(1);
    await target.locator(action('reply')).click();
    await guest.waitForURL('**/login?next=*');
    await guest.evaluate(token=>localStorage.setItem('token',token),token);
    await guest.goto(base+new URL(guest.url()).searchParams.get('next'));
    await guest.waitForSelector('.dock-quote');
    assert.ok((await guest.locator('.dock-quote').innerText()).includes('阿舟'));
    await guest.close();
    const muted=await setup(browser,await login(4));
    await visit(muted,8);
    assert.equal(await muted.locator('.dock-prompt').innerText(),'该帖子已关闭评论');
    assert.equal(await muted.locator(action('reply')).count(),0);
    assert.equal(await muted.locator('#submitCommentBtn:visible').count(),0);
    await muted.close();
    const root=await api(token,'posts/1/comments','POST',{content:'临时回复目标'});
    const page=await setup(browser,token);
    await visit(page,1);
    await page.click(action('reply'));
    await page.fill('#newComment','等待发送');
    await api(token,'comments/'+root.id,'DELETE');
    await page.click(action('send'));
    await page.waitForSelector('#submitCommentBtn:enabled');
    assert.equal(await page.inputValue('#newComment'),'等待发送');
    assert.ok((await page.locator('.dock-quote').innerText()).includes('临时回复目标'));
    assert.equal((await api(token,'posts/1/comments')).comment_count,0);
    await page.close();
    console.log('guest return, muted account, deleted target PASS');
}
async function regression(browser,token){
    for(const [id,width] of [[3,390],[4,1280]]) {
        const page=await setup(browser,token,width,850);
        // Add a local gallery without publishing a test image or editing the post.
        const filename='1_'+'a'.repeat(32)+'.png';
        await page.route('**/'+filename,route=>route.fulfill({path:'app/static/images/brand/about-brand-character-refined.png',contentType:'image/png'}));
        await page.route('**/api/forum/posts/'+id+'?comment_sort=*', async route=>{
            const response=await route.fetch();
            const json=await response.json();
            json.image_urls=['/static/uploads/forum/'+filename];
            json.comments[0].content='长评论测试'.repeat(120);
            return route.fulfill({response,json});
        });
        await visit(page,id,false);
        await page.click('[data-post-image]');
        await page.waitForSelector('.post-image-viewer img');
        await page.locator('.post-image-viewer img').evaluate(el=>el.decode());
        await page.keyboard.press('Escape');
        await page.waitForSelector('.post-image-viewer',{state:'detached'});
        await into(page,'#comments','start');
        await page.click(action('read'));
        assert.equal(await page.locator('.clipped').count(),0);
        await into(page,action('read'));
        await page.click(action('read'));
        await into(page,'#comments','start');
        await page.click(action('write'));
        await page.fill('#newComment','正文草稿');
        await page.keyboard.press('Escape');
        await page.route('**/comments?sort=latest',async route=>{
            const response=await route.fetch();
            await wait(page,400);
            await route.fulfill({response}).catch(()=>{});
        });
        await page.click('[data-sort=latest]');
        await page.click('[data-sort=oldest]');
        await wait(page,700);
        assert.equal(await page.getAttribute('[data-sort=oldest]','aria-pressed'),'true');
        await page.click('.dock-prompt');
        assert.equal(await page.inputValue('#newComment'),'正文草稿');
        await page.keyboard.press('Escape');
        await page.click('.post-actions [onclick*="discussion"]');
        assert.equal((await geometry(page)).focus,'newComment');
        await page.close();
        console.log('gallery, race, long comment, post shortcut PASS',width);
    }
}
async function run(browser,token){
    if(['all','regression'].includes(mode)) await regression(browser,token);
    if(['all','phone'].includes(mode)) await phone(browser,token);
    if(['all','special'].includes(mode)) await special(browser,token);
    if(['all','api'].includes(mode)) await backend(token);
    if(['all','flows'].includes(mode)) await flows(browser,token);
    if(['all','matrix'].includes(mode)) await matrix(browser,token);
    if(['all','sizes'].includes(mode)) await sizes(browser,token);
    if(mode==='before') {
        const page=await setup(browser,token);
        await page.goto(base+'/forum/posts/7');
        await page.waitForSelector('.comment-form');
        await into(page,'#comments','start');
        await wait(page,600);
        return page.screenshot({path:out+'/before/pc.png'});
    }
    if(['all','shots','review'].includes(mode)){
        for(const theme of mode==='review'?['dark']:['dark','light']){
            for(const width of [1440,390]) await screenshots(browser,token,width,theme);
        }
    }
}
async function main() {
    const token = await login();
    const browser = await chromium.launch({channel:'chrome'});
    try {
        await run(browser,token);
        assert.deepEqual(errors,[]);
        console.log('PASS',mode);
    } finally {await browser.close();}
}
main().catch(e=>{console.error(e); process.exitCode=1;});
