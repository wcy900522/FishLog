const {chromium} = require('playwright');
const assert = require('node:assert/strict');
const base = 'http://127.0.0.1:18121';
const dir = 'docs/ui-upgrade/home-overview';
const sizes = [[1440,900],[390,844],[1920,1080],[1024,768],[768,1024],[360,800],[320,740]];
async function check(browser, width, height, theme) {
    const page = await browser.newPage({viewport:{width,height},reducedMotion:'reduce'});
    page.setDefaultTimeout(8000);
    page.setDefaultNavigationTimeout(30000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', r => new URL(r.request().url()).origin === base ? r.continue() : r.abort());
    await page.addInitScript(t => localStorage.setItem('anglrlog.theme', t), theme);
    const fits = async label => assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width, `${width} ${label}`);
    try {
        await page.goto(base + '/', {waitUntil:'domcontentloaded'});
        await page.waitForSelector('#latest-posts[aria-busy=false]');
        await page.waitForSelector('#home-guide-list[aria-busy=false]');
        await page.waitForSelector('#spots-list[aria-busy=false]');
        await page.waitForFunction(() => ['environmentWeather','environmentMarine'].every(id => document.getElementById(id).dataset.state !== 'loading'));
        await page.evaluate(() => document.fonts.ready);
        await page.locator('.home-hero__art img').evaluate(img => img.decode());
        const hero = await page.locator('.home-hero__art img').evaluate(img => {
            const frame = img.closest('.home-hero__stage').getBoundingClientRect();
            const box = img.getBoundingClientRect();
            const title = document.querySelector('#heroTitle').getBoundingClientRect();
            const dock = document.querySelector('.home-hero__dock').getBoundingClientRect();
            const style = getComputedStyle(img);
            const sceneWidth = box.height * img.naturalWidth / img.naturalHeight;
            const sceneLeft = box.left + (box.width - sceneWidth) * parseFloat(style.objectPosition) / 100;
            const layered = innerWidth > 960;
            const island = getComputedStyle(img.parentElement, '::before');
            const islandCenter = parseFloat(island.left) / img.parentElement.clientWidth;
            const cabinVisible = layered
                ? img.currentSrc.includes('lake-angler') && island.backgroundImage.includes('lake-cabin') &&
                    islandCenter >= 0.49 && islandCenter <= 0.541 && (innerWidth < 1200 || islandCenter > 0.52)
                : img.currentSrc.includes('lake-island') && sceneLeft + sceneWidth * 0.218 > box.left;
            const floatX = sceneLeft + sceneWidth * 0.496;
            const netX = sceneLeft + sceneWidth * 0.952;
            return {
                fit: style.objectFit,
                clear: cabinVisible && netX <= box.right && (dock.top >= box.bottom || dock.right < floatX),
                inset: title.left - frame.left,
                inside: box.width > 0 && box.height > 0 && box.top >= frame.top - 1 &&
                    box.bottom <= frame.bottom + 1 && box.left >= frame.left - 1 && box.right <= frame.right + 1,
                below: title.top >= box.bottom - 1
            };
        });
        assert.equal(hero.fit, 'cover');
        assert.ok(hero.clear, `Cabin, float or net obscured at ${width}px`);
        assert.ok(hero.inset <= 46, `Hero copy shifted right at ${width}px`);
        assert.ok(hero.inside, `Hero clipped at ${width}px`);
        if (width < 768) assert.ok(hero.below, `Title covers photo at ${width}px`);
        await fits('overview');
        const [feed, spots, guides] = await Promise.all(['.home-community', '.home-explore', '.home-guides'].map(s => page.locator(s).boundingBox()));
        const spotCount = await page.locator('#spots-list .home-spot').count();
        assert.ok(spotCount <= 5);
        const fish = page.locator('.home-spot__fish').first();
        if (await fish.count()) {
            const fitsOneLine = await fish.evaluate(el => {
                const original = el.textContent;
                try {
                    el.textContent = '鲫鱼，鲤鱼，草鱼，'.repeat(30).slice(0, 255);
                    const style = getComputedStyle(el);
                    return el.scrollWidth > el.clientWidth && style.textOverflow === 'ellipsis' &&
                        style.overflow === 'hidden' && el.offsetHeight <= Math.ceil(parseFloat(style.lineHeight));
                } finally {
                    el.textContent = original;
                }
            });
            assert.ok(fitsOneLine, 'Long species list must truncate on one line');
        }
        if (width >= 1024) {
            assert.equal(spots.y, feed.y);
            assert.ok(spots.x >= feed.x + feed.width);
            assert.equal(guides.x, feed.x);
            assert.equal(guides.width, feed.width);
            assert.equal(Math.round(guides.y - feed.y - feed.height), 18);
            if (spotCount >= 4) {
                // Directory entries often have no target species. Simulate just one populated row.
                const style = await page.addStyleTag({content: '.home-spot:not(:first-child) .home-spot__fish { display:none }'});
                const [panel, last, footer] = await Promise.all([
                    '.home-explore', '#spots-list .home-spot:last-child', '.home-explore__foot'
                ].map(s => page.locator(s).boundingBox()));
                assert.ok(panel.y + panel.height >= guides.y + guides.height - 1, 'Short spot panel');
                assert.ok(Math.abs(footer.y - last.y - last.height) < 1, 'Gap below the last spot');
                await style.evaluate(el => el.remove());
            }
        } else {
            assert.ok(spots.y >= feed.y + feed.height && guides.y >= spots.y + spots.height);
        }
        assert.equal(await page.locator('html').getAttribute('data-bs-theme'), theme);
        const metrics = await page.evaluate(() => Object.fromEntries(['.home-hero','#fishingEnvironment','#latest-posts','.home-explore'].map(s => {
            const rect = document.querySelector(s).getBoundingClientRect();
            return [s,[rect.y,rect.height].map(Math.round)];
        })));
        console.log(width,theme,JSON.stringify(metrics));
        if ([1440,390].includes(width)) await page.screenshot({fullPage:true,path:`${dir}/${width}-${theme}.png`});
        const weather = page.locator('#environmentWeather'), sea = page.locator('#environmentMarine');
        const tabs = page.locator('.forecast-switch button');
        assert.equal(await sea.isVisible(),width>=1024);
        await weather.locator('summary').focus();
        await page.keyboard.press('Enter');
        await page.locator('#environmentHumidity').waitFor();
        await fits('expanded weather');
        await weather.locator('summary').click();
        assert.equal(await page.locator('#environmentHumidity').isVisible(),false);
        if (width < 1024) {
            await tabs.last().click();
            assert.equal(await weather.isVisible(),false);
            assert.equal(await tabs.last().getAttribute('aria-pressed'),'true');
        }
        await sea.locator('summary').click();
        await sea.locator('#environmentMarineMetrics').waitFor();
        await fits('marine');
        if (width === 390 && theme === 'dark') {
            await page.reload({waitUntil:'domcontentloaded'});
            await sea.waitFor();
            assert.equal(await weather.isVisible(),false);
            await tabs.first().click();
            await weather.waitFor();
            await page.locator('#environmentLocationOpen').click();
            await page.locator('#environmentLocationMenu').waitFor();
        }
        assert.deepEqual(errors,[]);
    } finally { await page.close(); }
}
(async()=>{
    const browser = await chromium.launch({channel:process.env.BROWSER_CHANNEL || 'chrome'});
    try {
        const cases = sizes.flatMap(([w,h]) => ([390,1440].includes(w) ? ['light','dark'] : ['dark']).map(t=>[w,h,t]));
        for(let i=0;i<cases.length;i+=2) {
            const results = await Promise.allSettled(cases.slice(i,i+2).map(args=>check(browser,...args)));
            for (const r of results) if(r.status==='rejected'){console.error(r.reason);process.exitCode=1;}
        }
    } finally { await browser.close(); }
})();
