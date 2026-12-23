(() => {
    let request;
    const fetchDictionary = () => request ??= fetch('/api/classifications')
        .then(response => {
            if (!response.ok) throw new Error('分类加载失败');
            return response.json();
        }).catch(error => {
            request = null;
            throw error;
        });

    async function mount(root, dimensions, {primary = false, multiple = primary, initial = [], changed, channel = ''} = {}) {
        const panel = document.createElement('div');
        panel.className = 'taxonomy-fields';
        const values = new Map();
        const source = await fetchDictionary();
        const selected = new Set(initial.map(term => typeof term === 'string' ? (source.redirects?.[term] || term) : term.key));
        const main = initial.find(term => term.primary)?.key || channel;
        const options = source.terms.concat(initial.filter(term =>
            typeof term !== 'string' && !source.terms.some(item => item.key === term.key)));
        const add = (dimension, label, field) => {
            const control = document.createElement('label');
            control.textContent = label;
            const select = document.createElement('select');
            select.className = 'form-select';
            select.multiple = multiple && field !== 'primary';
            if (!select.multiple) select.append(new Option('未选择', ''));
            for (const term of options.filter(item => item.dimension === dimension)) {
                const existing = selected.has(term.key);
                const title = term.label + (!term.active ? '（已停用）' : '');
                const option = new Option(title, term.key, false, field === 'primary' ? main === term.key : existing && term.key !== main);
                option.dataset.label = title;
                option.dataset.channels = (term.channels || []).join(' ');
                select.append(option);
            }
            if (field !== 'primary' && !select.multiple) select.value = options.find(item =>
                item.dimension === dimension && selected.has(item.key) && item.key !== main)?.key || '';
            select.addEventListener('change', () => changed?.());
            control.append(select);
            panel.append(control);
            values.set(field, select);
        };
        if (primary) add('channel', '主频道', 'primary');
        for (const key of dimensions) add(key, key === 'channel' && primary ? '关联频道' : source.dimensions[key], key);
        const extra = new Set(initial.filter(term => typeof term === 'object' && !term.primary).map(term => term.key));
        for (const field of values.keys()) for (const term of options) {
            if (term.dimension === field) extra.delete(term.key);
        }
        const recommend = key => {
            const preferred = key?.split(':')[1];
            for (const [field, select] of values) {
                if (field === 'primary' || field === 'channel') continue;
                for (const option of select.options) {
                    if (option.dataset.label) {
                        const channels = option.dataset.channels.split(' ');
                        option.textContent = option.dataset.label + (preferred && channels.includes(preferred) ? ' · 频道常用' : '');
                    }
                }
            }
        };
        values.get('primary')?.addEventListener('change', event => recommend(event.target.value));
        recommend(main || channel);
        root.replaceChildren(panel);
        return {
            recommend,
            clear() {
                for (const select of values.values()) select.value = '';
                extra.clear();
            },
            read() {
                const terms = [...values].filter(([name, field]) => name !== 'primary' && field.value)
                    .flatMap(([, field]) => [...field.selectedOptions].map(option => option.value));
                return {primary_channel: values.get('primary')?.value || null, terms: [...new Set([...terms, ...extra])]};
            },
        };
    }

    function badges(entries, base = '/forum', limit = 3) {
        const priority = {channel:0, topic:1, content_type:2, method:3, target_species:4, scene:5, water_type:6};
        return [...(entries || [])].sort((a,b) => (Number(Boolean(b.primary)) - Number(Boolean(a.primary))) ||
            (priority[a.dimension] ?? 7) - (priority[b.dimension] ?? 7)).slice(0, limit).map(term => {
            const path = new URL(base, location.origin);
            path.searchParams.set('term', term.key);
            const link = document.createElement('a');
            link.className = 'badge badge-info';
            link.href = path.pathname + path.search;
            link.textContent = term.label;
            if (!term.active) {
                link.removeAttribute('href');
                link.classList.add('taxonomy-retired');
            }
            return link.outerHTML;
        }).join(' ');
    }

    function subsection(root, channel, {guide = false, topic = ''} = {}) {
        const path = guide ? '/guides' : '/forum';
        return fetchDictionary().then(data => {
            const topics = data.terms.filter(term => term.dimension === 'topic' &&
                ((channel && term.channels.includes(channel.split(':')[1]) && !term.parent_key) || term.parent_key === topic));
            root.replaceChildren(...topics.slice(0, 12).map(term => {
                const link = document.createElement('a');
                const url = new URL(path, location.origin);
                if (channel) url.searchParams.set('term', channel);
                url.searchParams.append('term', term.key);
                link.href = url.pathname + url.search;
                link.className = 'chip';
                if (term.cover) {
                    const preview = document.createElement('img');
                    preview.src = term.cover;
                    preview.alt = '';
                    preview.width = preview.height = 24;
                    preview.loading = 'lazy';
                    link.append(preview, ' ');
                }
                link.append(term.label);
                return link;
            }));
            root.hidden = !topics.length;
        });
    }
    function spotPicker(root, preselected) {
        const search = document.createElement('input');
        search.className = 'form-control';
        search.type = 'search';
        search.maxLength = 100;
        search.placeholder = '查找公开钓点';
        search.setAttribute('aria-label', '查找公开钓点');
        const select = document.createElement('select');
        select.className = 'form-select';
        select.setAttribute('aria-label', '关联公开钓点');
        const status = document.createElement('small');
        status.setAttribute('role', 'status');
        let revision = 0;
        const refresh = async () => {
            const own = ++revision;
            try {
                const url = '/api/spots?' + new URLSearchParams({keyword:search.value, limit:15});
                const response = await fetch(url);
                if (!response.ok) throw new Error();
                const items = await response.json();
                if (own !== revision) return;
                const value = select.value;
                const options = items.map(item => new Option(item.name, item.id));
                if (value && !options.some(option => option.value === value)) {
                    options.unshift(new Option(select.selectedOptions[0].textContent, value));
                }
                select.replaceChildren(new Option('无关联钓点', ''), ...options);
                select.value = value;
                status.textContent = '';
            } catch { if (own === revision) status.textContent = '暂时无法查找钓点'; }
        };
        select.append(new Option('无关联钓点', ''));
        if (preselected) select.append(new Option('已关联公开钓点', preselected, true, true));
        let timer;
        let touched = false;
        select.addEventListener('change', () => { touched = true; });
        search.addEventListener('input', () => {
            clearTimeout(timer);
            timer = setTimeout(refresh, 250);
        });
        search.addEventListener('focus', refresh, {once:true});
        select.addEventListener('focus', refresh, {once:true});
        root.replaceChildren(search, select, status);
        return () => touched ? Number(select.value) || null : undefined;
    }

    window.AnglrTaxonomy = {dictionary: fetchDictionary, invalidate() { request = null; }, mount, badges, subsection, spotPicker};
})();
