(() => {
    const summary = document.querySelector('[data-sea-marine-summary]');
    if (!summary) return;

    const region = summary.querySelector('select');
    const status = summary.querySelector('[role="status"]');
    const wind = summary.querySelector('[data-marine-wind]');
    const wave = summary.querySelector('[data-marine-wave]');
    const links = document.querySelectorAll('[data-sea-marine-link]');
    const regionKey = 'anglr.marine.region';
    let forecastRequest;

    async function getJSON(url, controller = new AbortController()) {
        const timer = setTimeout(() => controller.abort(), 20000);
        try {
            const response = await fetch(url, {signal: controller.signal});
            if (!response.ok) throw new Error('Marine request failed');
            return await response.json();
        } finally {
            clearTimeout(timer);
        }
    }

    async function loadForecast() {
        forecastRequest?.abort();
        const controller = new AbortController();
        forecastRequest = controller;

        const query = new URLSearchParams({region: region.value});
        for (const link of links) link.href = `/marine?${query}${link.hash}`;
        wind.textContent = wave.textContent = '—';
        status.textContent = '正在读取所选海域的风浪预报…';
        query.set('days', '1');

        try {
            const forecast = await getJSON(`/api/weather/marine/forecast?${query}`, controller);
            if (forecastRequest !== controller) return;

            const now = Date.now() / 1000;
            let closest;
            for (const row of forecast.hourly || []) {
                if (!Number.isFinite(row.time) || row.time < now - 3600 || row.time > now + 10800) continue;
                if (!closest || Math.abs(row.time - now) < Math.abs(closest.time - now)) closest = row;
            }
            const windSpeed = closest?.wind_speed_10m;
            const hasMarineCoverage = forecast.marine_available === true && forecast.marine_coverage === 'available';
            const waveHeight = hasMarineCoverage ? closest?.wave_height : null;
            wind.textContent = AnglrEnvironmentView.fmt(windSpeed, ' m/s', 1);
            wave.textContent = AnglrEnvironmentView.fmt(waveHeight, ' m', 1);
            status.textContent = Number.isFinite(windSpeed) || Number.isFinite(waveHeight)
                ? `${AnglrEnvironmentView.at(closest.time, 'Asia/Shanghai')} 时段 · 区域模型预报`
                : '所选海域暂缺当前时段风浪预报，可查看完整海况。';
        } catch {
            if (forecastRequest === controller) status.textContent = '海况暂时无法获取，可前往海况页重试。';
        }
    }

    function restoreRegion(fallback) {
        let stored;
        try { stored = localStorage.getItem(regionKey); } catch {}
        const available = Array.from(region.options, option => option.value);
        const preferred = [stored, fallback].find(value => value && available.includes(value));
        region.value = preferred || available[0];
        void loadForecast();
    }

    async function start() {
        status.textContent = '正在读取海域…';
        try {
            const directory = await getJSON('/api/weather/marine/regions');
            const items = (directory.regions || []).filter(item => item.id && item.name);
            if (!items.length) throw new Error('No marine regions');
            region.replaceChildren(...items.map(item => new Option(item.name, item.id)));
            region.closest('label').hidden = false;
            region.addEventListener('change', () => {
                try { localStorage.setItem(regionKey, region.value); } catch {}
                void loadForecast();
            });
            window.addEventListener('pageshow', event => {
                if (event.persisted) restoreRegion(region.value);
            });
            restoreRegion('qinhuangdao');
        } catch {
            status.textContent = '海域列表暂时无法获取，可前往海况页重试。';
        }
    }

    void start();
})();
