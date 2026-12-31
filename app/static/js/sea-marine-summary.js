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
    let coastalSpots = [];
    let marineRegions = [];

    async function getJSON(url, controller = new AbortController(), withAuth = false) {
        const timer = setTimeout(() => controller.abort(), 20000);
        try {
            const headers = {};
            if (withAuth) {
                try {
                    const token = localStorage.getItem('token');
                    if (token) headers.Authorization = 'Bearer ' + token;
                } catch {}
            }
            const response = await fetch(url, {signal: controller.signal, headers});
            if (!response.ok) throw new Error('Marine request failed');
            return await response.json();
        } finally {
            clearTimeout(timer);
        }
    }

    function spotCoords(spot) {
        if (!spot) return null;
        if (spot.coordinate_crs === 'WGS84' && spot.coordinates_verified === true && Number.isFinite(spot.latitude) && Number.isFinite(spot.longitude)) {
            return {latitude: spot.latitude, longitude: spot.longitude};
        }
        if (spot.location_accuracy === 'area_reference' && spot.area_reference && Number.isFinite(spot.area_reference.latitude) && Number.isFinite(spot.area_reference.longitude)) {
            return {latitude: spot.area_reference.latitude, longitude: spot.area_reference.longitude};
        }
        return null;
    }

    async function loadForecast() {
        forecastRequest?.abort();
        const controller = new AbortController();
        forecastRequest = controller;

        const chosen = region.value;
        const spot = chosen.startsWith('spot:') ? coastalSpots.find(item => 'spot:' + item.id === chosen) : null;
        const coords = spot ? spotCoords(spot) : null;
        const targetRegion = spot ? spot.fallback_region_id : chosen;

        const linkQuery = new URLSearchParams(spot ? {spot: spot.id} : {region: chosen});
        for (const link of links) link.href = `/marine?${linkQuery}${link.hash}`;
        wind.textContent = wave.textContent = '—';
        if (spot && !coords && !targetRegion) {
            status.textContent = '该钓点暂缺海况位置，可前往海况页选择附近海域。';
            return;
        }
        status.textContent = '正在读取所选地点的风浪预报…';

        try {
            const url = coords
                ? `/api/weather/marine/position?${new URLSearchParams({latitude: coords.latitude, longitude: coords.longitude, days: '1'})}`
                : `/api/weather/marine/forecast?${new URLSearchParams({region: targetRegion, days: '1'})}`;
            const forecast = await getJSON(url, controller);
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
            const sourceNote = spot && !coords && spot.fallback_region_name ? ` · 参考 ${spot.fallback_region_name}` : '';
            status.textContent = Number.isFinite(windSpeed) || Number.isFinite(waveHeight)
                ? `${AnglrEnvironmentView.at(closest.time, 'Asia/Shanghai')} 时段 · 区域模型预报${sourceNote}`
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

    function buildSelect() {
        region.replaceChildren();
        const readySpots = coastalSpots.filter(item => spotCoords(item) || item.fallback_region_id);
        if (readySpots.length) {
            const group = document.createElement('optgroup');
            group.label = `海钓钓点 · 已同步 ${readySpots.length} 个`;
            for (const spot of readySpots) {
                const city = spot.city && !spot.name.includes(spot.city.replace(/市$/, '')) ? ` · ${spot.city}` : '';
                group.append(new Option(`${spot.name}${city}`, 'spot:' + spot.id));
            }
            region.append(group);
        }
        const bySea = new Map();
        for (const item of marineRegions) {
            const seaName = item.sea || '沿海海域';
            if (!bySea.has(seaName)) bySea.set(seaName, []);
            bySea.get(seaName).push(item);
        }
        for (const [seaName, list] of bySea) {
            const group = document.createElement('optgroup');
            group.label = `沿海城市参考 · ${seaName}`;
            for (const item of list) {
                const label = item.province && !item.name.startsWith(item.province) ? `${item.province} · ${item.name}` : item.name;
                group.append(new Option(label, item.id));
            }
            region.append(group);
        }
    }

    async function start() {
        status.textContent = '正在读取海域与钓点…';
        try {
            const [directory, spotsPayload] = await Promise.all([
                getJSON('/api/weather/marine/regions'),
                getJSON('/api/weather/marine/spots', new AbortController(), true).catch(() => ({spots: []})),
            ]);
            marineRegions = (directory.regions || []).filter(item => item.id && item.name);
            coastalSpots = Array.isArray(spotsPayload?.spots) ? spotsPayload.spots : [];
            if (!marineRegions.length && !coastalSpots.length) throw new Error('No marine regions');
            buildSelect();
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
