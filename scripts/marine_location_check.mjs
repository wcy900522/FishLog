// Browser regression with simulated GPS and provider responses; no user location is read.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const base = process.env.BASE || 'https://127.0.0.1';
const browser = await chromium.launch();
try {
    const ctx = await browser.newContext({
        viewport: { width: 390, height: 844 }, ignoreHTTPSErrors: true,
        permissions: ['geolocation'], geolocation: { latitude: 39.86412, longitude: 119.57235, accuracy: 24 },
    });
    const page = await ctx.newPage();
    const errors = [], positionQueries = [];
    page.on('pageerror', e => errors.push(e.message));
    let coverage = 'available';
    await page.route('**/api/weather/marine/**', async route => {
        const url = new URL(route.request().url());
        if (url.pathname.endsWith('/regions')) {
            return route.fulfill({ json: { regions: [
                { id: 'qinhuangdao', province: '河北', name: '秦皇岛' },
                { id: 'yingkou', province: '辽宁', name: '营口' },
            ] } });
        }
        const located = url.pathname.endsWith('/position');
        if (located) positionQueries.push(url.searchParams);
        const far = located && coverage === 'grid_too_far';
        await route.fulfill({ json: {
            status: far ? 'partial' : 'ok', marine_available: !far, weather_available: true,
            marine_coverage: far ? 'grid_too_far' : 'available', marine_grid_distance_km: far ? 240 : 7.1,
            grid_points: { marine: { latitude: 39.8, longitude: 119.6 } },
            retrieved_at: new Date().toISOString(),
            hourly: Array.from({ length: 3 }, (_, i) => ({
                time: 1793894400 + 3600 * i, wind_speed_10m: 3 + i, wave_height: far ? null : 0.5 + i / 10,
            })),
        } });
    });
    const ready = () => page.waitForFunction(() => document.querySelectorAll('.marine-metric').length === 6 && !document.querySelector('#marineRefresh').disabled);
    await page.goto(base + '/marine');
    await ready();
    assert.equal(positionQueries.length, 0, 'opening the page must not query device location');
    await page.locator('#marineLocate').click();
    await page.waitForFunction(() => document.querySelector('#marineStatus').textContent.startsWith('当前位置附近'));
    await ready();
    assert.equal(positionQueries[0].get('latitude'), '39.86');
    assert.equal(positionQueries[0].get('longitude'), '119.57');
    assert.match(await page.locator('#marineLocationStatus').innerText(), /24 米/);
    await page.locator('#marineTime').fill('0');
    assert.equal(await page.locator('.marine-hour[aria-pressed="true"][data-index="0"]').count(), 1);
    await page.locator('#marineRefresh').click();
    await ready();
    assert.equal(positionQueries.length, 2, 'refresh must query the selected position');
    assert.deepEqual(await page.evaluate(() => Object.keys(localStorage).filter(k => /marine/.test(k))), ['anglr.marine.region']);
    assert.equal(await page.evaluate(() => localStorage.getItem('anglr.marine.region')), 'qinhuangdao');
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.screenshot({ path: '/tmp/marine-location-mobile.png' });
    await page.locator('#marineRegion').selectOption('yingkou');
    await ready();
    assert.equal(await page.locator('option[value="current_position"]').count(), 0);
    assert.match(await page.locator('#marineStatus').innerText(), /营口/);
    await page.reload();
    await ready();
    assert.equal(positionQueries.length, 2, 'reload must not reuse location');
    assert.equal(await page.locator('#marineRegion').inputValue(), 'yingkou');

    for (const [code, expected] of [[1, '权限未开启'], [2, '无法获取位置'], [3, '定位超时']]) {
        await page.evaluate(code => { navigator.geolocation.getCurrentPosition = (_, fail) => fail({ code }); }, code);
        await page.locator('#marineLocate').click();
        assert.ok((await page.locator('#marineLocationStatus').innerText()).includes(expected));
        assert.equal(await page.locator('#marineLocate').isDisabled(), false);
        assert.equal(positionQueries.length, 2);
        assert.equal(await page.locator('#marineRegion').inputValue(), 'yingkou');
    }
    await page.evaluate(() => { navigator.geolocation.getCurrentPosition = ok => ok({ coords: { latitude: 39.9, longitude: 116.4, accuracy: 10000 } }); });
    await page.locator('#marineLocate').click();
    assert.match(await page.locator('#marineLocationStatus').innerText(), /误差较大/);
    assert.equal(positionQueries.length, 2);

    await page.evaluate(() => { navigator.geolocation.getCurrentPosition = ok => { window.deliverLocation = () => ok({ coords: { latitude: 39.86, longitude: 119.57, accuracy: 20 } }); }; });
    await page.locator('#marineLocate').click();
    await page.locator('#marineRegion').selectOption('qinhuangdao');
    await ready();
    await page.evaluate(() => window.deliverLocation());
    assert.equal(await page.locator('#marineRegion').inputValue(), 'qinhuangdao', 'late GPS callback must not override a manual selection');
    assert.equal(positionQueries.length, 2);

    coverage = 'grid_too_far';
    await page.evaluate(() => { navigator.geolocation.getCurrentPosition = ok => ok({ coords: { latitude: 39.9, longitude: 116.4, accuracy: 20 } }); });
    await page.locator('#marineLocate').click();
    await page.waitForFunction(() => document.querySelector('#marineStatus').textContent.includes('无法代表附近海况'));
    assert.match(await page.locator('.marine-metric strong').first().innerText(), /暂无数据/);
    assert.deepEqual(errors, []);
    console.log('OK: GPS permission success, rounding, timeline, refresh, manual fallback, reload, denial, timeout, low accuracy, late callback, distant grid, mobile layout');
    await ctx.close();
} finally {
    await browser.close();
}
