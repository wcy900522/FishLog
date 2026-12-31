// Browser-only user and write fixtures. Only page and static asset GETs leave the browser.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const base = process.env.BASE || 'http://127.0.0.1:18121';
const ip = process.env.COMPOSE_HOST;
const output = process.env.OUTPUT || '.local-dev/quick-compose';
fs.mkdirSync(output, { recursive: true });

async function check(browser, width) {
    const page = await browser.newPage({
        viewport: { width, height: width < 768 ? 844 : 900 },
        isMobile: width < 768, hasTouch: width < 768, reducedMotion: 'reduce', serviceWorkers: 'block',
    });
    page.setDefaultTimeout(12000);
    const errors = [], posts = [], spots = [];
    let resolve = true;
    const point = {latitude:30.2741, longitude:120.1551, coordinate_crs:'WGS84', coordinate_source:'tianditu_search', location_accuracy:'point', province:'浙江省', city:'杭州市'};
    await page.addInitScript(() => {
        localStorage.setItem('token', 'browser-test-only');
        sessionStorage.removeItem('anglr.flash');
    });
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', async route => {
        const req = route.request(), url = new URL(req.url()), path = url.pathname;
        if (base.startsWith('https:') && req.method() === 'GET' && /^https:\/\/t[0-7]\.tianditu\.gov\.cn$/.test(url.origin)) return route.continue();
        if (url.origin !== base) return route.abort();
        const reply = json => route.fulfill({json});
        if (path === '/api/auth/me') return reply({id:1, nickname:'测试钓友', can_post:true});
        if (path === '/api/classifications') return reply({terms:[{key:'channel:sea',label:'海钓',dimension:'channel',active:true}], dimensions:{}, redirects:{}});
        if (path === '/api/provinces') return reply([{name:'浙江省',cities:['杭州市']}]);
        if (path === '/api/spots/resolve-location') return reply(resolve ? {status:'resolved', selected:point, message:'已匹配钓点位置'} : {status:'ambiguous',message:'请补充地址或点选地图。'});
        if (path === '/api/spots/19/edit') return reply({...point, id:19, name:'旧钓点', water_type:'lake', coordinates_verified:true, target_species:'鲤鱼', tags:'路亚', description:'桥下'});
        if (path === '/api/forum/posts' && req.method() === 'POST') {
            posts.push(req.postDataJSON());
            return reply({id:12});
        }
        if ((path === '/api/spots' && req.method() === 'POST') || (path === '/api/spots/19' && req.method() === 'PUT')) {
            spots.push(req.postDataJSON());
            return reply({id:19});
        }
        if (path === '/forum/posts/12' || path === '/spots/19') return route.fulfill({contentType:'text/html', body:'OK'});
        if (req.method() === 'GET' && (path.startsWith('/static/') || ['/forum/create','/guides/create','/spots','/api/weather/map-config'].includes(path))) return route.continue();
        return reply([]);
    });
    const go = async path => {
        const css = page.waitForResponse(r => r.url().includes('/quick-compose.css?'));
        const res = await page.goto(base+path, {waitUntil:'domcontentloaded', timeout:35000});
        assert.equal(res.status(), 200);
        const sheet = await css;
        assert.ok((await sheet.text()).replaceAll('\r','') === fs.readFileSync('app/static/css/pages/quick-compose.css','utf8').replaceAll('\r',''));
        if (ip) for (const r of [res,sheet]) assert.ok((await r.serverAddr()).ipAddress.replace(/^::ffff:/,'') === ip);
        await page.evaluate(() => document.fonts.ready);
    };
    const fits = async () => assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth &&
        [...document.querySelectorAll('#spotModal.show .offcanvas-body, #postForm')].every(el => el.scrollWidth <= el.clientWidth+1)));
    const capture = async name => {
        await page.waitForTimeout(350);
        await fits();
        await page.screenshot({path:output+'/'+name+'-'+width+'.png'});
    };
    const save = async () => {
        await page.click('#saveSpotBtn');
        await page.waitForURL('**/spots/19?mine=1#map');
    };
    try {
        await go('/forum/create');
        assert.equal(await page.locator('#postForm select:visible').count(), 0);
        await capture('post');
        await page.fill('#content','钓');
        await page.click('#submitBtn');
        assert.equal(posts.length,0);
        await page.fill('#content','清晨的第一竿🎣\n今天收获不错');
        await page.click('#submitBtn');
        await page.waitForURL('**/forum/posts/12');
        assert.equal(posts[0].title, '清晨的第一竿🎣');
        assert.equal(posts[0].tag, '钓友交流');
        assert.deepEqual(posts[0].taxonomy.terms, ['content_type:discussion']);
        await go('/guides/create?term=channel:sea');
        await page.fill('#content','实战技巧');
        await page.click('#submitBtn');
        assert.equal(posts.length,1);
        await page.fill('#title','海钓钓点分享');
        await page.click('#postClassification > summary');
        await page.selectOption('#tag','钓点攻略');
        await fits();
        await page.click('#submitBtn');
        await page.waitForURL('**/forum/posts/12');
        assert.equal(posts[1].taxonomy.primary_channel, 'channel:sea');
        assert.equal(posts[1].tag,'钓点攻略');
        await go('/spots?add=1');
        await page.waitForSelector('#spotModal.show');
        assert.equal(await page.locator('#spotForm select:visible').count(),0);
        await capture('spot');
        await page.fill('#spotName','河边桥洞');
        await save();
        assert.equal(spots[0].city,point.city);
        assert.equal(spots[0].latitude,point.latitude);
        assert.equal(spots[0].water_type,null);
        await go('/spots?add=sea');
        await page.waitForSelector('#spotModal.show');
        assert.equal(await page.inputValue('#waterType'),'sea');
        resolve = false;
        await page.fill('#spotName','临时钓位');
        await page.click('#saveSpotBtn');
        await page.getByText('请补充地址或点选地图。',{exact:true}).waitFor();
        assert.equal(spots.length,1);
        await page.locator('#spotPickerMap').click({position:{x:120,y:45}});
        assert.ok(await page.inputValue('#latitude'));
        await page.fill('#spotName','港口钓位');
        await page.click('#spotDetails > summary');
        await page.click('.species-choices summary');
        await page.click('[data-species="海鲈"]');
        await page.click('#spotTags [data-tag="海钓"]');
        await page.click('#spotMedia > summary');
        await page.fill('#spotDesc','堤岸');
        await fits();
        await save();
        assert.equal(spots[1].coordinate_source,'tianditu_map');
        assert.equal(spots[1].target_species,'海鲈');
        assert.equal(spots[1].tags,'海钓');
        assert.equal(spots[1].water_type,'sea');
        assert.equal(spots[1].description,'堤岸');
        await go('/spots');
        await page.evaluate(() => editSpot(19));
        await page.waitForSelector('#spotModal.show');
        await save();
        assert.equal(spots[2].target_species,'鲤鱼');
        assert.equal(spots[2].description,'桥下');
        assert.equal(spots[2].tags,'路亚');
        assert.equal(spots[2].city,'杭州市');
        await page.context().grantPermissions(['geolocation'], {origin:base});
        await page.context().setGeolocation({latitude:30.23, longitude:120.12});
        await go('/spots?add=1');
        await page.click('#useCurrentLocationBtn');
        await page.fill('#spotName','当前位置钓点');
        await page.waitForFunction(() => document.getElementById('latitude').value === '30.230000');
        await save();
        assert.equal(spots[3].coordinate_source,'browser_wgs84');
        assert.equal(spots[3].latitude,30.23);
        assert.ok(spots.every(spot => !spot.publish_immediately));
        assert.deepEqual(errors,[]);
        console.log('OK',width,'community, guide, auto location, map, sea, edit');
    } catch(e) {
        console.log('Failed at',width,new URL(page.url()).pathname,errors);
        await page.screenshot({path:output+'/failure-'+width+'.png'});
        throw e;
    } finally { await page.close(); }
}
(async()=>{
    const browser = await chromium.launch({channel:'chrome', args:ip?['--no-proxy-server','--host-resolver-rules=MAP '+new URL(base).hostname+' '+ip]:[]});
    try { for (const width of (process.env.WIDTHS || '1440,390,320').split(',')) await check(browser,Number(width)); }
    finally {await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
