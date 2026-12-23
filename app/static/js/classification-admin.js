document.addEventListener('DOMContentLoaded', async () => {
    const node = id => document.getElementById(id);
    const say = text => { node('taxonomyAdminStatus').textContent = text; };
    const endpoint = '/api/classifications/admin';
    const write = (path, body) => apiFetch(path, {method:'PUT', headers:{'Content-Type':'application/json'}, body:JSON.stringify(body)});
    let data;
    let spotEditor;
    let loadedSpot;
    const form = node('taxonomyAdminForm');
    const types = node('taxonomyDimension');
    const reset = term => {
        form.reset();
        node('taxonomyKey').value = term?.key || (types.value ? types.value + ':' : '');
        node('taxonomyKey').readOnly = Boolean(term);
        node('taxonomyLabel').value = term?.label || '';
        node('taxonomyEnglish').value = term?.english || '';
        node('taxonomyDescription').value = term?.description || '';
        node('taxonomyParent').value = term?.parent_key || '';
        node('taxonomyAliases').value = (term?.aliases || []).join('\n');
        node('taxonomyIcon').value = term?.icon || '';
        node('taxonomyCover').value = term?.cover || '';
        node('taxonomyBiology').value = term?.biological_group || '';
        node('taxonomyOrder').value = term?.sort_order ?? 10;
        node('taxonomyActive').checked = term?.active ?? true;
        for (const option of node('taxonomyChannels').options) option.selected = term?.channels.includes(option.value) || false;
    };
    const render = () => {
        node('taxonomyAdminList').replaceChildren(
            ...data.terms.filter(term => !types.value || term.dimension === types.value).map(term => {
                const button = document.createElement('button');
                const count = Object.values(data.counts[term.key] || {}).reduce((sum, value) => sum + value, 0);
                button.className = 'btn btn-secondary';
                button.textContent = [term.label, term.key, term.active ? '启用' : '停用', count + ' 条关联'].join(' · ');
                button.type = 'button';
                button.disabled = term.dimension === 'channel';
                button.addEventListener('click', () => reset(term));
                return button;
            })
        );
        const legacy = Object.entries(data.unclassified_legacy_post_tags);
        node('legacyReview').textContent = legacy.length ? '待确认的历史帖子标签 ' +
            legacy.map(([tag, count]) => (tag || '空值') + ' ' + count).join(' · ') : '当前没有待确认的历史帖子标签';
    };
    try {
        data = await apiFetch(endpoint);
        types.append(new Option('全部维度', ''), ...Object.entries(data.dimensions).map(([key,label]) => new Option(label,key)));
        node('taxonomyChannels').append(...data.terms.filter(term => term.dimension === 'channel')
            .map(term => new Option(term.label, term.key.split(':')[1])));
        types.addEventListener('change', render);
        node('taxonomyNew').addEventListener('click', () => reset());
        render();
        node('taxonomyAdmin').hidden = false;
        say('');
    } catch (error) {
        say(error.message);
        return;
    }
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const key = node('taxonomyKey').value.trim();
        const value = id => node(id).value.trim() || null;
        try {
            await write(endpoint + '/' + encodeURIComponent(key), {
                label:value('taxonomyLabel'), english:value('taxonomyEnglish'), description:value('taxonomyDescription'),
                parent_key:value('taxonomyParent'), icon:value('taxonomyIcon'), cover:value('taxonomyCover'),
                biological_group:value('taxonomyBiology'),
                sort_order:Number(node('taxonomyOrder').value), aliases:node('taxonomyAliases').value.split('\n').map(a => a.trim()).filter(Boolean),
                channels:[...node('taxonomyChannels').selectedOptions].map(option => option.value),
                active:node('taxonomyActive').checked
            });
            AnglrTaxonomy.invalidate();
            data = await apiFetch(endpoint);
            render();
            say('分类已保存');
        } catch (error) { say(error.message); }
    });
    node('taxonomySpotLoad').addEventListener('click', async () => {
        const id = Number(node('taxonomySpotId').value);
        const save = node('taxonomySpotSave');
        save.disabled = true;
        try {
            if (!id) throw new Error('请输入钓点编号');
            const spot = await apiFetch('/api/spots/' + id + '/edit');
            spotEditor = await AnglrTaxonomy.mount(node('taxonomySpotFields'),
                ['channel','topic','method','water_type','scene','venue_type','structure','target_species'], {primary:true, initial:spot.classification});
            loadedSpot = id;
            say(spot.name || '钓点已加载');
            save.disabled = false;
        } catch (error) { say(error.message); }
    });
    node('taxonomySpotSave').addEventListener('click', async () => {
        try {
            if (Number(node('taxonomySpotId').value) !== loadedSpot) throw new Error('请先加载当前钓点');
            await write(endpoint + '/spots/' + loadedSpot, spotEditor.read());
            say('钓点分类已保存');
        } catch (error) { say(error.message); }
    });
    node('taxIceEvidence').addEventListener('submit', async event => {
        event.preventDefault();
        try {
            if (Number(node('taxonomySpotId').value) !== loadedSpot) throw new Error('请先加载当前钓点');
            await write(endpoint + '/spots/' + loadedSpot + '/ice', {status:node('taxIceStatus').value,
                source_url:node('taxIceSource').value, verified_on:new Date(node('taxIceVerified').value).toISOString()});
            say('冰钓资料已保存');
        } catch (error) { say(error.message); }
    });
});
