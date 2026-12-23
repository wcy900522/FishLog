document.addEventListener('DOMContentLoaded', () => {
    const suggestionPanel = document.getElementById('taxonomySuggestions');
    const mergePanel = document.getElementById('taxonomyMerges');
    const status = document.getElementById('taxonomyAdminStatus');
    const form = document.getElementById('taxonomyMergeForm');
    const confirm = document.getElementById('taxonomyMergeApply');
    const preview = document.getElementById('taxonomyMergePreview');
    const api = '/api/classifications/admin';
    const write = (resource, method, data) => apiFetch(api + resource, {
        method, headers:{'Content-Type':'application/json'}, body:JSON.stringify(data),
    });
    let confirmed;
    let mergeBusy = false;

    const text = (tag, value) => {
        const node = document.createElement(tag);
        node.textContent = value;
        return node;
    };
    const input = (value, label) => {
        const node = document.createElement('input');
        node.className = 'form-control';
        node.placeholder = label;
        node.setAttribute('aria-label', label);
        node.value = value || '';
        return node;
    };
    const button = (name, run) => {
        const node = text('button', name);
        node.type = 'button';
        node.className = 'btn btn-secondary';
        node.addEventListener('click', run);
        return node;
    };
    async function proposals() {
        const queue = document.getElementById('taxonomySuggestionQueue');
        try {
            const items = await apiFetch(api + '/suggestions');
            queue.replaceChildren(...items.map(item => {
                const row = document.createElement('div');
                row.className = 'taxonomy-panel';
                const key = input('', '对应已启用分类编码');
                const note = input('', '审核说明');
                note.maxLength = 600;
                let busy = false;
                const review = state => async () => {
                    if (busy) return;
                    busy = true;
                    try {
                        await write('/suggestions/' + item.id, 'PUT',
                            {status:state,term_key:key.value.trim() || null,note:note.value.trim()});
                        await proposals();
                        status.textContent = '分类建议已审核';
                    } catch (error) { status.textContent = error.message; }
                    finally { busy = false; }
                };
                row.append(text('strong', item.label), text('p', item.note), key, note,
                    button('通过并关联', review('accepted')), button('退回', review('rejected')));
                return row;
            }));
            if (!items.length) queue.textContent = '暂无待审核建议。';
        } catch (error) { queue.textContent = error.message; }
    }
    async function history() {
        const list = document.getElementById('taxonomyMergeEvents');
        try {
            const events = await apiFetch(api + '/merges');
            list.replaceChildren(...events.map(event => {
                const row = document.createElement('div');
                row.className = 'taxonomy-panel';
                row.append(text('p', event.source + ' → ' + event.target));
                if (event.reverted_at) row.append(text('span', '已回退'));
                else row.append(button('回退此条合并', async () => {
                    if (!window.confirm('恢复原分类及其未改动的历史关联？')) return;
                    try {
                        await write('/merges/' + event.id + '/revert', 'PUT', {});
                        AnglrTaxonomy.invalidate();
                        await history();
                        status.textContent = '已回退合并，刷新页面可重新加载分类列表。';
                    } catch (error) { status.textContent = error.message; }
                }));
                return row;
            }));
            if (!events.length) list.textContent = '暂无合并记录。';
        } catch (error) { list.textContent = error.message; }
    }

    suggestionPanel.addEventListener('toggle', () => { if (suggestionPanel.open) void proposals(); });
    mergePanel.addEventListener('toggle', () => { if (mergePanel.open) void history(); });
    form.addEventListener('input', () => { confirmed = null; confirm.hidden = true; preview.value = ''; });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        confirmed = null;
        confirm.hidden = true;
        const request = Object.fromEntries(new FormData(form));
        try {
            const result = await write('/merges/preview', 'POST', request);
            const current = new FormData(form);
            if (current.get('source') !== request.source || current.get('target') !== request.target) return;
            const ownerNames = {posts:'帖子',fishing_spots:'钓点',catch_logs:'出钓记录',equipment:'装备',baits:'饵料',fish_species:'鱼种'};
            const counts = Object.entries(result.counts).filter(([, count]) => count)
                .map(([owner,count]) => (ownerNames[owner] || owner) + ' ' + count);
            preview.value = result.source.label + ' → ' + result.target.label + '。历史关联范围 ' + (counts.join('、') || '无') + '。';
            confirmed = request;
            confirm.hidden = false;
        } catch (error) { preview.value = error.message; }
    });
    confirm.addEventListener('click', async () => {
        if (!confirmed || mergeBusy) return;
        mergeBusy = true;
        try {
            await write('/merges', 'POST', confirmed);
            AnglrTaxonomy.invalidate();
            confirmed = null;
            confirm.hidden = true;
            preview.value = '已保存合并记录。';
            await history();
        } catch (error) { preview.value = error.message; }
        finally { mergeBusy = false; }
    });
});
