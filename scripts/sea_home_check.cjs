const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const base = process.env.BASE_URL || 'http://127.0.0.1:18121';

async function check(browser, initialTheme) {
    const page = await browser.newPage({ reducedMotion: 'reduce' });
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    try {
        await page.route('**/*', route => new URL(route.request().url()).origin === new URL(base).origin
            ? route.continue() : route.abort());
        await page.addInitScript(theme => localStorage.setItem('anglrlog.theme', theme), initialTheme);
        await page.goto(base + '/sea', { waitUntil: 'domcontentloaded' });
        await page.evaluate(() => document.fonts.ready);
        await page.locator('.home-hero__art img').evaluate(img => img.decode());
        assert.equal(await page.locator('html').getAttribute('data-bs-theme'), initialTheme);
        const shortcuts = page.locator('.home-hero__features a');
        assert.equal(await shortcuts.count(), 4);
        for (const width of [320, 390, 720, 768, 960, 961, 1024, 1101, 1280, 1440, 1920]) {
            const height = width < 720 ? 844 : 900;
            await page.setViewportSize({width, height});
            const label = initialTheme + ' ' + width;
            // The picture source can switch a frame after a viewport change.
            await page.waitForFunction(() => {
                const img = document.querySelector('.home-hero__art img');
                return img.currentSrc.includes(innerWidth > 960 ? 'coast-angler' : 'coast-boat');
            });
            const layout = await page.evaluate(async () => {
                const img = document.querySelector('.home-hero__art img');
                await img.decode();
                const box = selector => document.querySelector(selector).getBoundingClientRect();
                const image = img.getBoundingClientRect();
                const dock = box('.home-hero__dock');
                const title = box('#sea-home-title');
                const frame = box('.home-hero__art');
                const scene = getComputedStyle(img.parentElement, '::before');
                const center = parseFloat(scene.left) + new DOMMatrix(scene.transform).m41 + parseFloat(scene.width) / 2;
                // The bow is at 47.5% of the island illustration.
                const boatLeft = frame.left + center - parseFloat(scene.width) * 0.025;
                const layered = innerWidth > 960;
                return {
                    width: document.documentElement.scrollWidth,
                    readings: box('.sea-home-readings').bottom,
                    scene: layered
                        ? img.currentSrc.includes('coast-angler') && scene.backgroundImage.includes('coast-island') &&
                            center / frame.width > 0.51 && center / frame.width <= 0.551
                        : img.currentSrc.includes('coast-boat'),
                    clear: layered ? dock.right < boatLeft : title.top >= image.bottom - 1,
                    fits: [...document.querySelectorAll('.home-hero__features a')].every(a =>
                        a.clientHeight >= 44 && a.scrollWidth <= a.clientWidth + 1)
                };
            });
            assert.equal(layout.width, width, label);
            assert.ok(layout.scene, label + ' wrong coastal scene or island alignment');
            assert.ok(layout.clear && layout.fits, label + ' hero overlap');
            assert.ok(layout.readings < height, label + ' readings below the fold');
        }
        await page.locator('[data-theme-toggle]:visible').first().click();
        assert.equal(await page.locator('html').getAttribute('data-bs-theme'), initialTheme === 'dark' ? 'light' : 'dark');
        const region = page.locator('.sea-home-forecast select');
        await region.waitFor();
        const next = await region.evaluate(s => [...s.options].find(o => o.value !== s.value).value);
        await region.selectOption(next);
        for (const [index, hash] of [[0, ''], [1, '#tidePanel']]) {
            const url = new URL(await shortcuts.nth(index).getAttribute('href'), base);
            assert.equal(url.pathname, '/marine');
            assert.equal(url.searchParams.get('region'), next);
            assert.equal(url.hash, hash);
        }
        assert.deepEqual(errors, []);
        console.log(initialTheme, 'PASS sea layout, theme toggle and region links');
    } finally {
        await page.close();
    }
}

(async () => {
    const browser = await chromium.launch({channel: process.env.BROWSER_CHANNEL || 'chrome'});
    try {
        for (const theme of ['dark', 'light']) await check(browser, theme);
    } finally {
        await browser.close();
    }
})();
