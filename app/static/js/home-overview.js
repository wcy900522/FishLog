(() => {
    const overview = document.querySelector('.home .home-environment--overview');
    const buttons = overview.querySelectorAll('.forecast-switch button');
    const key = 'anglr.home.forecast';
    function choose(id) {
        overview.dataset.forecast = id;
        for (const button of buttons) {
            button.setAttribute('aria-pressed', String(button.getAttribute('aria-controls') === id));
        }
    }
    let preferred;
    try { preferred = localStorage.getItem(key); } catch { /* Storage is optional. */ }
    choose(preferred === 'environmentMarine' ? preferred : 'environmentWeather');
    for (const button of buttons) {
        const id = button.getAttribute('aria-controls');
        button.addEventListener('click', () => {
            choose(id);
            try { localStorage.setItem(key, id); } catch { /* Private browsing. */ }
        });
        // Keep warnings from the inactive forecast visible on small screens.
        const panel = document.getElementById(id);
        const notice = button.querySelector('small');
        function updateNotice() {
            const risk = panel.querySelector('[data-assessment]')?.dataset.assessment;
            const hazards = panel.querySelector('#environmentHazards:not([hidden])');
            notice.textContent = risk === 'avoid' ? '不宜出钓' : risk === 'caution' || hazards ? '注意风险' :
                ['error', 'empty', 'stale'].includes(panel.dataset.state) ? '数据异常' : '';
        }
        new MutationObserver(updateNotice).observe(panel, {
            subtree: true, attributeFilter: ['hidden', 'data-state', 'data-assessment']
        });
        updateNotice();
    }

    const list = document.getElementById('home-guide-list');
    async function loadGuides() {
        list.setAttribute('aria-busy', 'true');
        try {
            const response = await fetch('/api/forum/posts?section=guide&limit=3&sort=latest');
            if (!response.ok) throw new Error('Guides unavailable');
            const guides = await response.json();
            const links = guides.filter(post => post.section === 'guide' && Number.isSafeInteger(post.id)).map(post => {
                const link = document.createElement('a');
                link.href = `/forum/posts/${post.id}`;
                const category = document.createElement('span');
                category.textContent = post.classification?.find(t => t.dimension === 'channel' && t.active !== false)?.label || post.tag || '攻略';
                const title = document.createElement('strong');
                title.textContent = post.title?.trim() || `${post.user_nickname || '钓友'}的攻略`;
                title.className = 'clamp-2';
                link.append(category, title);
                return link;
            });
            list.replaceChildren(...links);
            if (!links.length) {
                const channels = document.createElement('a');
                channels.href = '#methodsTitle';
                channels.textContent = '暂无攻略，浏览垂钓频道';
                list.append(channels);
            }
        } catch {
            const retry = document.createElement('button');
            retry.type = 'button';
            retry.className = 'text-link';
            retry.textContent = '攻略加载失败，重新加载';
            retry.onclick = loadGuides;
            list.replaceChildren(retry);
        } finally {
            list.setAttribute('aria-busy', 'false');
        }
    }
    loadGuides();
})();
