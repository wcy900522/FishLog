// Run with bash scripts/limited-task.sh node tests/theme_ui.mjs [routes...]
import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const origin = 'https://127.0.0.1';
const routes = process.argv.slice(2);
const widths = [1440, 1152, 1101, 1024, 992, 820, 390, 320];
const browser = await chromium.launch({
    timeout: 120000,
    args: ['--disable-gpu', '--no-zygote', '--single-process', '--no-proxy-server'],
});
const issues = [];
try {
    const page = await browser.newPage({ ignoreHTTPSErrors: true, reducedMotion: 'reduce' });
    page.setDefaultTimeout(20000);
    page.on('pageerror', error => issues.push(`${page.url()}: ${error.message}`));
    await page.route('**/*', route => {
        const request = route.request();
        const url = new URL(request.url());
        if (url.origin === origin && request.method() === 'GET' &&
            (request.isNavigationRequest() || url.pathname.startsWith('/static/'))) {
            return route.continue();
        }
        return route.abort();
    });
    const desktop = page.locator('.theme-switch--desktop');
    const mobile = page.locator('.theme-switch--mobile');
    const resize = width => page.setViewportSize({ width, height: width < 768 ? 740 : 900 });
    const open = async path => {
        const response = await page.goto(origin + path, { waitUntil: 'domcontentloaded', timeout: 60000 });
        assert.equal(response.status(), 200, path);
        await page.evaluate(() => document.fonts.ready);
    };
    await resize(1440);
    await open('/about');
    assert.equal(await desktop.getAttribute('aria-pressed'), 'false');
    await desktop.press('Space');
    await open('/about');
    assert.equal(await desktop.getAttribute('aria-pressed'), 'true');
    await resize(320);
    await page.locator('.topnav__toggle').click();
    await mobile.waitFor();
    assert.match(await mobile.innerText(), /已开启/);
    await mobile.click();
    assert.match(await mobile.innerText(), /已关闭/);
    assert.equal(await desktop.getAttribute('aria-pressed'), 'false');
    console.log('PASS desktop keyboard, persistence and mobile menu');

    async function check(path, width) {
        await resize(width);
        const errors = await page.evaluate(() => {
            const root = document.documentElement;
            const css = element => getComputedStyle(element);
            const find = selector => document.querySelector(selector);
            const nav = find('.topnav');
            const desktop = find('.theme-switch--desktop');
            const errors = [];
            for (const theme of ['dark', 'light']) {
                const expect = (condition, message) => { if (!condition) errors.push(`${theme}: ${message}`); };
                if (root.dataset.bsTheme !== theme) desktop.click();
                const light = theme === 'light';
                expect(css(root).colorScheme === theme, 'color scheme');
                expect(css(document.body).backgroundColor === (light ? 'rgb(237, 247, 252)' : 'rgb(8, 21, 34)'), 'page');
                expect(css(nav).backgroundColor === (light ? 'rgb(248, 252, 255)' : 'rgb(12, 32, 51)'), 'navigation');
                expect(find('meta[name="theme-color"]').content === (light ? '#F8FCFF' : '#0C2033'), 'browser bar');
                expect(root.scrollWidth <= innerWidth, `overflow ${root.scrollWidth}`);
                expect(!!desktop.offsetWidth === (innerWidth >= 992), 'desktop switch visibility');
                const secondary = find('#anglrConfirmCancel');
                secondary.classList.add('show');
                expect(css(secondary).backgroundColor === (light ? 'rgb(216, 237, 249)' : 'rgb(25, 61, 86)'), 'open button');
                secondary.classList.remove('show');
                for (const button of document.querySelectorAll('[data-theme-toggle]')) {
                    expect(button.getAttribute('aria-pressed') === String(light), 'switch state');
                    expect((css(button.querySelector('.theme-switch__sun')).display !== 'none') === light, 'sun');
                    expect((css(button.querySelector('.theme-switch__moon')).display === 'none') === light, 'moon');
                }
                if (innerWidth >= 992) {
                    const last = find('.topnav__menu li:last-child a').getBoundingClientRect();
                    expect(last.right <= find('.topnav__actions').getBoundingClientRect().left, 'navigation collision');
                    const user = find('.topnav__user');
                    if (user) expect(user.getBoundingClientRect().right <= desktop.getBoundingClientRect().left, 'account collision');
                    for (const link of document.querySelectorAll('.topnav__link')) {
                        expect(link.scrollHeight <= link.clientHeight, 'wrapped navigation');
                    }
                }
            }
            desktop.click();
            return errors;
        });
        for (const error of errors) issues.push(`${path} ${width}px ${error}`);
    }

    // Exercise the real menu layout with a long display name, without a user session.
    await page.evaluate(() => {
        setAuthVisibility(true, true);
        renderUserMenu({ nickname: '海岸观测员和他的钓鱼手记' });
    });
    for (const width of widths) await check('signed-in menu', width);
    console.log('Checked long account name', issues);
    for (const path of routes.length ? routes : ['/login', '/', '/sea', '/marine', '/spots', '/guides', '/forum', '/register']) {
        await open(path);
        for (const width of widths) await check(path, width);
        console.log(`Checked ${path}, both themes at ${widths.join(', ')}px`);
    }
    assert.deepEqual(issues, []);
} finally {
    await browser.close();
}
