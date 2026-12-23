/**
 * 前端回归自检：打开若干页面，收集 JS 错误 / 控制台错误 / 404 资源，
 * 校验关键元素存在，并截图到 /tmp/ui-check/。
 *
 *   node scripts/ui_check.mjs                      # 默认 https://127.0.0.1，匿名
 *   TOKEN=xxx node scripts/ui_check.mjs            # 带登录态（localStorage.token）
 *   BASE=http://localhost:8000 node scripts/ui_check.mjs
 *   node scripts/ui_check.mjs / /spots             # 只检查指定路径
 *
 * 需要 playwright（已在 devDependencies）。
 */
import { chromium } from 'playwright';
import { mkdirSync } from 'fs';

const BASE = process.env.BASE || 'https://127.0.0.1';
const TOKEN = process.env.TOKEN || '';
const OUT = '/tmp/ui-check';
mkdirSync(OUT, { recursive: true });

// 每个页面：必须存在的选择器；auth: true 的页面只在带 TOKEN 时检查
const compactHeader = '.page-head--compact';
const headerArt = '.page-head :is(.scene-art, .water-surface, picture)';
const PAGES = {
    '/': { must: ['.home-hero__landscape img', '.home-hero__title', '.home-hero__actions', '#fishingEnvironment'] },
    '/spots': { must: [compactHeader, '.page-head__title', '#spotScope'], absent: [headerArt] },
    '/marine': { must: ['#marineRegion', '#marineTime', '#marineStatus'] },
    '/techniques': { must: [compactHeader, '#guideResults', '#postsContainer', '#tagFilter'], absent: [headerArt] },
    '/guides': { must: [compactHeader, '#guideResults', '#postsContainer', '#tagFilter'], absent: [headerArt] },
    '/publish': { must: ['.page-head', '.publish-options', 'a[href="/guides/create"]', 'a[href="/forum/create"]'] },
    '/register': { must: ['form', '.auth-seascape'] },
    '/forum': { must: [compactHeader, '#postsContainer', '#tagFilter'], absent: [headerArt] },
    '/leaderboards': { must: ['.page-head', '.page-head--scene', '.scene-art', '#boardBody'] },
    '/login': { must: ['#loginForm', '.page-login .auth-scene img'] },
    '/logs': { auth: true, must: ['.page-head--scene', '.scene-art', '#logsStats'] },
    '/profile': { auth: true, must: ['.identity-card', '.stat-tile', '.page-head--scene'] },
    '/level': { auth: true, must: ['.identity-card', '.medal-grid', '.page-head--scene'] },
    '/logs/create': { auth: true, must: ['#logForm', '.has-focus-flow', '.form-section'] },
};

const only = process.argv.slice(2);
const targets = (only.length ? only : Object.keys(PAGES)).filter(p => !(PAGES[p]?.auth) || TOKEN);

// Optional for this small host's trusted localhost checks; never for arbitrary sites.
const browser = await chromium.launch({ args: ['--disable-gpu', ...(process.env.LOW_MEMORY === '1' ? ['--single-process', '--no-zygote'] : [])] });
let failed = 0;
const ctx = await browser.newContext({ viewport: { width: Number(process.env.WIDTH || 1280), height: 900 }, ignoreHTTPSErrors: true, reducedMotion: process.env.REDUCED_MOTION === '1' ? 'reduce' : 'no-preference' });
if (TOKEN) await ctx.addInitScript(t => localStorage.setItem('token', t), TOKEN);
const page = await ctx.newPage();

for (const path of targets) {
    console.log(`Checking ${path} at ${process.env.WIDTH || 1280}px`);
    // Reuse one page and its font/asset cache on the small production host.
    page.removeAllListeners('pageerror');
    page.removeAllListeners('console');
    page.removeAllListeners('response');
    const errors = [];
    page.on('pageerror', e => errors.push('JS: ' + e.message));
    page.on('console', m => { if (m.type() === 'error') errors.push('console: ' + m.text()); });
    page.on('response', r => {
        const u = r.url();
        if (r.status() >= 400 && !/\/api\/(auth|users\/me|logs|dashboard)/.test(u)) errors.push(`HTTP ${r.status()} ${u}`);
    });

    try {
        await page.goto(BASE + path, { waitUntil: 'networkidle', timeout: 30000 });
    } catch (e) {
        errors.push('goto: ' + e.message);
    }
    await page.waitForTimeout(1500);

    const missing = [];
    if (path === '/marine') {
        await page.waitForFunction(() => !document.querySelector('#marineRefresh').disabled);
        if (await page.locator('[data-day]').count()) {
            await page.locator('[data-day]').last().click();
            await page.locator('#marineTime').fill('0');
            if (await page.locator('.marine-hour[aria-pressed="true"]').count() !== 1) {
                errors.push('marine: selected hour does not track the timeline');
            }
            if (await page.locator('.marine-metric').count() !== 6) {
                errors.push('marine: missing forecast metrics');
            }
        } else {
            console.log('      marine forecast unavailable; verified fallback page only');
        }
    }
    if (await page.locator('.motion-toggle').count()) errors.push('motion: retired toggle remains');
    if (path === '/login') {
        await page.evaluate(() => localStorage.setItem('anglr.motion.paused', '1'));
        await page.reload({ waitUntil: 'networkidle' });
        await page.waitForTimeout(600);
        const reduced = process.env.REDUCED_MOTION === '1';
        const off = await page.locator('html.motion-off').count() > 0;
        if (off !== reduced) errors.push('motion: stale pause preference overrides automatic playback');
        if (await page.evaluate(() => localStorage.getItem('anglr.motion.paused') !== null)) errors.push('motion: stale preference not removed');
        if (await page.locator('.site-main').evaluate(el => Number(getComputedStyle(el).opacity) < 1)) errors.push('motion: main content hidden');
    }
    if (await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)) {
        errors.push('layout: horizontal overflow');
    }
    for (const sel of PAGES[path]?.must || []) {
        if (await page.locator(sel).count() === 0) missing.push(sel);
    }
    for (const sel of PAGES[path]?.absent || []) {
        if (await page.locator(sel).count() !== 0) errors.push('Unexpected element: ' + sel);
    }

    // 额外信息：data-count 是否已滚动、sparkline / 场景插画 / 勋章数量
    const extra = await page.evaluate(() => ({
        counted: document.querySelectorAll('[data-count].is-counted').length,
        counts: document.querySelectorAll('[data-count]').length,
        sparklines: document.querySelectorAll('.sparkline').length,
        scenes: document.querySelectorAll('.page-head--scene .scene-art').length,
        medals: document.querySelectorAll('.medal:not(.medal--locked)').length,
    }));

    const name = path === '/' ? 'home' : path.replace(/^\//, '').replace(/\//g, '_');
    await page.screenshot({ path: `${OUT}/${name}-${process.env.WIDTH || 1280}.png`, fullPage: false });

    const ok = errors.length === 0 && missing.length === 0;
    if (!ok) failed++;
    console.log(`${ok ? 'OK  ' : 'FAIL'} ${path}  counts=${extra.counted}/${extra.counts} sparklines=${extra.sparklines} scenes=${extra.scenes} medals=${extra.medals}`);
    for (const e of errors) console.log('      ' + e);
    for (const m of missing) console.log('      missing: ' + m);
    if (path === '/login') await page.evaluate(() => localStorage.removeItem('anglr.motion.paused'));
}

await ctx.close();
await browser.close();
console.log(`\nscreenshots -> ${OUT}/`);
process.exit(failed ? 1 : 0);
