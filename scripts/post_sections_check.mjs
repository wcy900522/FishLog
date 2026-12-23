/** Verify listing, publishing and reclassification with browser-local API fixtures.
 * node scripts/post_sections_check.mjs
 * Does not create or edit posts in the application database.
 */
import assert from 'node:assert/strict';
import { mkdirSync } from 'node:fs';
import { chromium } from 'playwright';

const base = process.env.BASE || 'https://127.0.0.1';
const output = '/tmp/post-sections-check';
mkdirSync(output, { recursive: true });
const browser = await chromium.launch({ args: ['--disable-gpu', ...(process.env.LOW_MEMORY === '1' ? ['--single-process', '--no-zygote'] : [])] });
try {
    for (const width of process.env.WIDTH ? [Number(process.env.WIDTH)] : [1280, 390]) {
        const context = await browser.newContext({ viewport: { width, height: 900 }, ignoreHTTPSErrors: true });
        await context.addInitScript(() => localStorage.setItem('token', 'browser-test-fixture'));
        const user = { id: 99000, nickname: '测试钓友', level: 1, title: '初学钓手', is_admin: false, can_post: true };
        const template = {
            user_id: user.id, user_nickname: user.nickname, user_level: 1, user_title: user.title,
            content: '步骤与经验总结', tag: '海钓', image_urls: [], view_count: 12, like_count: 1,
            created_at: '2026-11-09T09:00:00', updated_at: '2026-11-09T09:00:00',
            comments: [{ id: 99100, user_id: 99101, user_nickname: '另一位钓友', content: '原有评论', created_at: '2026-11-09T09:00:00' }],
        };
        let saved = { ...template, id: 99900, title: '海钓实战经验', section: 'guide' };
        const writes = [];
        const requests = [];
        await context.route('**/api/**', async route => {
            const request = route.request();
            const url = new URL(request.url());
            const method = request.method();
            requests.push({ path: url.pathname, params: Object.fromEntries(url.searchParams), method });
            const reply = body => route.fulfill({ json: body });
            if (url.pathname === '/api/auth/me') return reply(user);
            if (method === 'POST' && url.pathname === '/api/forum/posts') {
                writes.push(request.postDataJSON());
                saved = { ...saved, ...writes.at(-1) };
                return reply(saved);
            }
            if (url.pathname === '/api/forum/posts/99900') {
                if (method === 'PUT') {
                    writes.push(request.postDataJSON());
                    saved = { ...saved, ...writes.at(-1) };
                }
                return reply(saved);
            }
            if (method === 'GET' && ['/api/forum/posts', '/api/forum/posts/search'].includes(url.pathname)) {
                const section = url.searchParams.get('section');
                const tag = url.searchParams.get('tag');
                const keyword = url.searchParams.get('keyword');
                const posts = Array.from({ length: 12 }, (_, i) => ({
                    ...template, id: (section === 'guide' ? 1000 : 2000) + i,
                    title: `${section === 'guide' ? '攻略' : '社区'}海钓${i}`, section,
                })).filter(p => (!tag || p.tag === tag) && (!keyword || p.title.includes(keyword)));
                const skip = Number(url.searchParams.get('skip') || 0);
                return reply(posts.slice(skip, skip + Number(url.searchParams.get('limit') || 10)));
            }
            throw new Error(`Unexpected fixture request: ${method} ${url.pathname}`);
        });
        const page = await context.newPage();
        page.setDefaultNavigationTimeout(180000);
        page.setDefaultTimeout(60000);
        const errors = [];
        page.on('pageerror', error => {
            // Chromium may cancel its native cross-document animation on redirects.
            if (error.message === 'Transition was aborted because of invalid state. ViewTransition opt-in disabled') return;
            if (error.message === 'Transition was aborted because of invalid state. Page already revealed') return;
            errors.push(error.message);
        });
        page.on('console', message => {
            if (message.type() === 'error') console.error('Browser:', message.text());
        });
        async function settled() {
            await page.waitForLoadState('networkidle');
            if (await page.locator('#loadMoreBtn').count()) {
                await page.waitForFunction(() => listRevision > 0 && !document.getElementById('loadMoreBtn').disabled);
            }
            assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1), false, 'horizontal overflow');
        }
        if (process.env.PUBLISH_ONLY !== '1') {
        for (const [path, section, heading] of [['/guides', 'guide', '钓鱼攻略'], ['/forum', 'community', '钓友社区']]) {
            await page.goto(base + path);
            await settled();
            assert.equal(await page.locator('.page-head__title').innerText(), heading);
            assert.equal(await page.locator('.post-row').count(), 10);
            await page.locator('#loadMoreBtn').click();
            await settled();
            assert.equal(await page.locator('.post-row').count(), 12);
            assert.equal(requests.at(-1).params.section, section);
            if (section === 'guide') {
                assert.equal(await page.locator('.technique-card').count(), 5);
                await page.evaluate(() => scrollTo(0, 0));
                if (process.env.NO_SCREENSHOTS !== '1') await page.screenshot({ path: `${output}/categories-${width}.png`, fullPage: false });
                for (const tag of ['路亚', '台钓', '黑坑', '野钓', '海钓']) {
                    const loaded = page.waitForResponse(response => {
                        const url = new URL(response.url());
                        return url.pathname === '/api/forum/posts' && url.searchParams.get('tag') === tag;
                    });
                    await page.locator(`[data-guide-tag="${tag}"]`).click();
                    const response = await loaded;
                    await settled();
                    assert.equal(new URL(page.url()).searchParams.get('tag'), tag);
                    assert.equal(await page.locator('#guideResults').innerText(), `${tag}攻略`);
                    assert.equal(await page.locator('.technique-card[aria-current="true"]').getAttribute('data-guide-tag'), tag);
                    assert.equal(new URL(response.url()).searchParams.get('section'), 'guide');
                    assert.equal(response.status(), 200);
                    assert.equal(await page.locator('#createPostLink').getAttribute('href'), '/guides/create?tag=' + encodeURIComponent(tag));
                }
            } else {
                assert.equal(await page.locator('.technique-card').count(), 0);
                await page.locator('#tagFilter [data-tag="海钓"]').click();
            }
            await page.locator('#searchInput').fill('海钓1');
            await page.locator('#searchInput').press('Enter');
            await settled();
            assert.equal(await page.locator('.post-row').count(), 3);
            assert.equal(requests.at(-1).path, '/api/forum/posts/search');
            assert.equal(requests.at(-1).params.section, section);
            assert.equal(requests.at(-1).params.tag, '海钓');
            if (process.env.NO_SCREENSHOTS !== '1') await page.screenshot({ path: `${output}/${section}-${width}.png`, fullPage: false });
            if (section === 'guide') {
                await page.locator('#tagFilter [data-tag=""]').click();
                await settled();
                assert.equal(new URL(page.url()).searchParams.has('tag'), false);
                assert.equal(await page.locator('.technique-card[aria-current]').count(), 0);
                assert.equal(await page.locator('#guideResults').innerText(), '全部攻略');
            }
            console.log(`OK ${width}px: ${section} list, search and pagination`);
        }
        await page.goto(base + '/techniques?tag=海钓');
        await settled();
        assert.equal(new URL(page.url()).pathname, '/guides');
        assert.equal(new URL(page.url()).searchParams.get('tag'), '海钓');
        await page.goto(base + '/forum?tag=技术分享');
        await settled();
        assert.equal(new URL(page.url()).pathname, '/guides');
        // Historical content-type links now land on all guides after reclassification.
        assert.equal(await page.locator('#tagFilter .chip--active').innerText(), '全部');
        assert.equal(new URL(page.url()).searchParams.has('tag'), false);

        await page.locator('.topnav__cta').click();
        await settled();
        } else {
            await page.goto(base + '/publish', { waitUntil: 'domcontentloaded' });
            await settled();
        }
        assert.equal(new URL(page.url()).pathname, '/publish');
        assert.equal(await page.locator('.publish-option').count(), 2);
        await page.locator('.publish-option[href="/forum/create"]').click();
        await settled();
        assert.equal(await page.locator('.page-head__title').innerText(), '发社区');
        assert.equal(await page.locator('#section').inputValue(), 'community');
        assert.equal(await page.locator('#tagChips [data-tag="技术分享"]').count(), 0);
        await page.locator('#tagChips [data-tag="秀出鱼获"]').click();
        assert.match(await page.locator('#postImageLimitText').innerText(), /3/);
        await page.locator('#title').fill('今天的海钓鱼获');
        await page.locator('#content').fill('记录一下今天的出钓经历');
        if (process.env.NO_SCREENSHOTS !== '1') await page.screenshot({ path: `${output}/create-community-${width}.png`, fullPage: true });
        await page.locator('#submitBtn').click();
        await page.waitForURL('**/forum/posts/99900');
        await page.locator('.post-actions').waitFor();
        assert.equal(writes.at(-1).section, 'community');
        assert.equal(await page.locator('#crumb-section').innerText(), '钓友社区');

        if (width === 390) {
            await page.locator('.tabbar__item--cta').click();
            await settled();
            assert.equal(new URL(page.url()).pathname, '/publish');
            await page.locator('.publish-option[href="/guides/create"]').click();
            await settled();
            assert.equal(await page.locator('.page-head__title').innerText(), '写攻略');
        }
        await page.goto(base + '/forum/create?section=guide&tag=海钓');
        await settled();
        assert.equal(new URL(page.url()).pathname, '/guides/create');
        assert.equal(await page.locator('.page-head__title').innerText(), '写攻略');
        assert.equal(await page.locator('#section').inputValue(), 'guide');
        assert.equal(await page.locator('#tagChips .chip').count(), 6);
        assert.equal(await page.locator('#tagChips [data-tag="秀出鱼获"]').count(), 0);
        assert.equal(await page.locator('#tag').inputValue(), '海钓');
        await page.locator('#title').fill('海钓实战经验');
        await page.locator('#content').fill('一、线组\n说明可复用的方法与经验');
        if (process.env.NO_SCREENSHOTS !== '1') await page.screenshot({ path: `${output}/create-${width}.png`, fullPage: true });
        await page.locator('#submitBtn').click();
        await page.waitForURL('**/forum/posts/99900');
        await page.locator('.post-actions').waitFor();
        await settled();
        assert.equal(writes.at(-1).section, 'guide');
        assert.equal(await page.locator('#crumb-section').innerText(), '钓鱼攻略');
        assert.equal(await page.locator('.topnav__link[aria-current="page"]').getAttribute('href'), '/guides');
        assert.equal(await page.locator('.post-actions').count(), 1,
            await page.locator('#postContent').innerText());
        await page.locator('.post-actions').getByRole('button', { name: /编辑/ }).click();
        await page.locator('#editPostSection').selectOption('community');
        await page.getByRole('button', { name: /保存/ }).click();
        await settled();
        await page.locator('#comments').waitFor();
        assert.equal(writes.at(-1).section, 'community');
        assert.equal(await page.locator('#crumb-section').innerText(), '钓友社区');
        assert.equal(await page.locator('#comment-content-99100').innerText(), '原有评论');
        assert.equal(new URL(page.url()).pathname, '/forum/posts/99900');
        assert.deepEqual(errors, []);
        console.log(`OK ${width}px: ${process.env.PUBLISH_ONLY === '1' ? 'publish, edit, comments' : 'sections, search, pagination, redirects, publish, edit, comments'}`);
        await context.close();
    }
} finally {
    await browser.close();
}
if (process.env.NO_SCREENSHOTS !== '1') console.log(`Screenshots: ${output}`);
