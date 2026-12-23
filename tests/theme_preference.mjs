import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { runInNewContext } from 'node:vm';

const template = readFileSync(new URL('../app/templates/_theme_preference.html', import.meta.url), 'utf8');
const script = template.match(/<script>([\s\S]+)<\/script>/)[1];
const key = 'anglrlog.theme';

function openPage(initial, { blocked = false, readOnly = false } = {}) {
    const storage = {
        value: initial,
        writes: 0,
        getItem(name) {
            assert.equal(name, key);
            if (blocked) throw Error('Storage unavailable');
            return this.value;
        },
        setItem(name, value) {
            assert.equal(name, key);
            if (blocked || readOnly) throw Error('Cannot save');
            this.value = value;
            this.writes++;
        },
    };
    const events = {};
    const window = { addEventListener(name, callback) { events[name] = callback; } };
    const meta = {};
    const root = {
        'data-bs-theme': 'dark',
        setAttribute(name, value) { this[name] = value; },
        getAttribute(name) { return this[name]; },
    };
    const toggles = [];
    const document = {
        documentElement: root,
        querySelector: () => meta,
        querySelectorAll: () => toggles,
        addEventListener: window.addEventListener,
    };
    runInNewContext(script, { document, window, localStorage: storage });
    const firstPaint = root['data-bs-theme'];
    for (let i = 0; i < 2; i++) {
        toggles.push({
            setAttribute: root.setAttribute,
            addEventListener(name, callback) { this[name] = callback; },
        });
    }
    events.DOMContentLoaded();
    function check(theme) {
        const light = theme === 'light';
        assert.equal(root['data-bs-theme'], theme);
        assert.equal(meta.content, light ? '#F8FCFF' : '#0C2033');
        for (const toggle of toggles) {
            assert.equal(toggle['aria-pressed'], String(light));
            assert.equal(toggle.title, light ? '切换至蔚蓝深海' : '切换至晴日海岸');
        }
    }
    return { storage, firstPaint, check, toggles, events };
}

const { storage, firstPaint, check, toggles, events } = openPage(null);
assert.equal(firstPaint, 'dark');
check('dark');
toggles[0].click();
check('light');
assert.equal(openPage(storage.value).firstPaint, 'light');
toggles[1].click();
check('dark');
assert.equal(storage.value, 'dark');
assert.equal(openPage('invalid').firstPaint, 'dark');

storage.value = 'light';
events.storage({ key: 'other', storageArea: storage });
events.storage({ key, storageArea: {} });
events.pageshow({ persisted: false });
check('dark');
events.storage({ key, storageArea: storage, newValue: 'light' });
check('light');
storage.value = null;
events.storage({ key: null, storageArea: storage, newValue: null });
check('dark');
storage.value = 'light';
events.pageshow({ persisted: true });
check('light');
storage.value = 'invalid';
events.storage({ key, storageArea: storage, newValue: 'invalid' });
check('dark');
assert.equal(storage.writes, 2);

for (const mode of [{ blocked: true }, { readOnly: true }]) {
    const page = openPage(mode.blocked ? 'light' : 'dark', mode);
    assert.equal(page.firstPaint, 'dark');
    page.toggles[1].click();
    page.check('light');
    page.events.pageshow({ persisted: true });
    page.check('light');
}
console.log('Theme preference: initial paint, controls, reload, storage sync, history and storage failures passed');
