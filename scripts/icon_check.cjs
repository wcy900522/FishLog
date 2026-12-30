const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const base = process.env.BASE || 'http://127.0.0.1:18121';
const dir = process.argv[2] || 'docs/ui-upgrade/icons/after';
fs.mkdirSync(dir, { recursive: true });
const read = p => fs.readFileSync('app/static/' + p, 'utf8');
const names = [...read('svg/anglr-icons.svg').matchAll(/<symbol id="([^"]+)"/g)].map(m => m[1]);
const ui = [...new Set([...read('css/ui-icons.css').matchAll(/\.(fa-[\w-]+)::before/g)].map(m => m[1]))];
const themes = ['dark', 'light'];
const desktop = { width: 1440, height: 910 };
const mobile = { width: 390, height: 844 };

async function checkIcons(page, context) {
    const problems = await page.evaluate(() => {
        const errors = [];
        for (const el of document.querySelectorAll('svg.brand-icon, i.fas, i.far, i.fa-solid')) {
            if (!el.getClientRects().length) continue;
            const svg = el.matches('svg');
            const style = getComputedStyle(el, svg ? null : '::before');
            if (!style.backgroundImage.includes('-3d.webp') && (svg || style.maskImage === 'none')) {
                errors.push(el.dataset.icon || el.className);
            }
        }
        if (document.documentElement.scrollWidth > innerWidth) errors.push('overflow');
        return errors;
    });
    assert.deepEqual(problems, [], context + ' ' + problems.join(', '));
}

async function gallery(page, theme) {
    await page.evaluate(({ names, ui }) => {
        const grid = document.createElement('div');
        grid.id = 'icon-audit';
        grid.style.cssText = 'display:grid;grid-template-columns:repeat(8,1fr);background:var(--surface-card);width:960px;padding:12px;color:var(--text-secondary)';
        document.body.prepend(grid);
        grid.innerHTML = names.map(n => '<div style="display:grid;place-items:center;padding:8px 0;gap:5px;font:12px Arial">' + AnglrIcon.html(n, 'feature') + n + '</div>').join('') +
            ui.map(n => '<div style="display:grid;place-items:center;gap:5px;padding:6px 0;font:11px Arial"><i class="fas ' + n + '" style="font-size:24px"></i>' + n.slice(3) + '</div>').join('');
    }, { names, ui });
    const panel = page.locator('#icon-audit');
    assert.deepEqual(await panel.locator('svg').evaluateAll(els => els.map(el => el.dataset.icon)), names);
    const counts = await panel.evaluate(async g => {
        const sheets = new Set();
        const glyphs = new Set();
        let rendered = 0;
        for (const el of g.querySelectorAll('svg,i')) {
            const bg = getComputedStyle(el, el.matches('i') ? '::before' : null).backgroundImage;
            if (bg.includes('-3d.webp')) {
                sheets.add(bg.slice(5, -2));
                rendered++;
            } else {
                const mask = getComputedStyle(el, '::before').maskImage;
                glyphs.add(mask.slice(5, -2));
            }
        }
        await Promise.all([...sheets, ...glyphs].map(src => {
            const img = new Image();
            img.src = src;
            return img.decode();
        }));
        return { rendered, sheets: sheets.size };
    });
    assert.equal(counts.sheets, 6);
    assert.ok(counts.rendered >= 135);
    const heartStyles = await panel.evaluate(g => {
        const button = document.createElement('button');
        button.innerHTML = '<i class="fas fa-heart"></i>';
        g.append(button);
        const styles = ['false', 'true'].map(pressed => {
            button.setAttribute('aria-pressed', pressed);
            button.disabled = pressed === 'true';
            return getComputedStyle(button.firstElementChild, '::before').filter;
        });
        button.remove();
        return styles;
    });
    assert.match(heartStyles[0], /grayscale/);
    assert.doesNotMatch(heartStyles[1], /grayscale/);
    await checkIcons(page, theme + ' gallery');
    console.log(theme, names.length, 'symbols', ui.length, 'classes', counts);
    await panel.screenshot({ path: dir + '/' + theme + '-gallery.png' });
    if (theme === 'dark') {
        await page.emulateMedia({ forcedColors: 'active' });
        await page.evaluate(() => document.fonts.ready);
        const empty = await panel.locator('svg').evaluateAll(els => els.filter(e =>
            !e.getBBox().width || getComputedStyle(e.firstElementChild).visibility === 'hidden').map(e => e.dataset.icon));
        assert.deepEqual(empty, []);
        await panel.screenshot({ path: dir + '/forced-colors.png' });
        await page.emulateMedia({ forcedColors: 'none' });
    }
    await panel.evaluate(el => el.remove());
}

async function settle(page) {
    await page.evaluate(async () => {
        window.scrollTo({ top: 0, behavior: 'instant' });
        await new Promise(requestAnimationFrame);
        await Promise.all([...document.querySelectorAll('.home-hero img')].map(img => img.decode()));
        await document.fonts.ready;
    });
    await page.waitForTimeout(230);
}

async function chooseTheme(page, theme) {
    await page.setViewportSize(desktop);
    if (await page.locator('html').getAttribute('data-bs-theme') !== theme) {
        await page.locator('[data-theme-toggle]:visible').first().click();
    }
    await page.waitForFunction(t => document.documentElement.dataset.bsTheme === t, theme);
}

async function navigation(page) {
    // Fixture for the logged-in layout only. No real user account or write requests.
    await page.goto(base + '/', { waitUntil: 'load' });
    await page.evaluate(() => {
        renderUserMenu({ nickname: '海边钓友' });
        setAuthVisibility(true, false);
    });
    for (const theme of themes) {
        await chooseTheme(page, theme);
        for (const width of [1024, 768, 320, 390]) {
            await page.setViewportSize({ width, height: 844 });
            await settle(page);
            await checkIcons(page, 'nav ' + theme + width);
        }
        assert.equal(await page.locator('.tabbar svg:visible').count(), 4);
        await page.screenshot({ path: dir + '/tabbar-' + theme + '.png' });
        await page.locator('.topnav__toggle').click();
        await page.waitForSelector('#topnavMobile.show');
        await settle(page);
        await checkIcons(page, 'menu ' + theme);
        await page.screenshot({ path: dir + '/menu-' + theme + '.png' });
        await page.locator('.topnav__toggle').click();
        await page.waitForSelector('#topnavMobile', { state: 'hidden' });
    }
}

(async () => {
    const browser = await chromium.launch({ channel: 'chrome' });
    try {
        const page = await browser.newPage({ viewport: desktop, reducedMotion: 'reduce' });
        page.setDefaultTimeout(12000);
        const errors = [];
        page.on('pageerror', e => errors.push(e.message));
        await page.route('**/*', r => new URL(r.request().url()).origin === base && r.request().method() === 'GET' ? r.continue() : r.abort());
        await page.addInitScript(() => localStorage.setItem('anglrlog.theme', 'dark'));
        for (const path of ['/', '/spots', '/guides', '/forum', '/sea', '/marine', '/login', '/about', '/leaderboards']) {
            await page.setViewportSize(desktop);
            const res = await page.goto(base + path, { waitUntil: 'domcontentloaded' });
            assert.equal(res.status(), 200, path);
            await page.waitForFunction(() => window.AnglrIcon && !!document.querySelector('.topnav__link svg'));
            if (path === '/') await page.waitForFunction(() => document.querySelector('#environmentWeather').dataset.state !== 'loading');
            for (const theme of themes) {
                await chooseTheme(page, theme);
                if (path === '/') await gallery(page, theme);
                for (const size of [desktop, mobile, { width: 320, height: 700 }]) {
                    await page.setViewportSize(size);
                    await settle(page);
                    const label = (path.slice(1) || 'home') + '-' + theme + '-' + size.width;
                    await checkIcons(page, label);
                    if (size.width !== 320) await page.screenshot({ path: dir + '/' + label + '.png' });
                }
            }
            console.log(path, 'ok');
        }
        await navigation(page);
        assert.deepEqual(errors, []);
        console.log('Navigation OK');
    } finally {
        await browser.close();
    }
})().catch(e => { console.error(e); process.exitCode = 1; });
