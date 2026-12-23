document.addEventListener('DOMContentLoaded', async () => {
    const form = document.getElementById('classificationSuggestionForm');
    if (!form) return;
    const status = form.querySelector('[role=status]');
    try {
        const {dimensions} = await AnglrTaxonomy.dictionary();
        form.elements.dimension.append(...Object.entries(dimensions)
            .filter(([key]) => key !== 'channel').map(([key, label]) => new Option(label, key)));
    } catch {
        status.textContent = '暂时无法载入分类维度';
        form.querySelector('button').disabled = true;
        return;
    }
    async function recentSuggestions() {
        const items = document.getElementById('myClassificationSuggestions');
        const states = {pending:'待审核', accepted:'已通过', rejected:'已退回'};
        try {
            const rows = await apiFetch('/api/classifications/suggestions/mine');
            items.replaceChildren(...rows.map(item => {
                const row = document.createElement('li');
                row.textContent = [item.label, states[item.status], item.review_note].filter(Boolean).join(' · ');
                return row;
            }));
        } catch (error) { status.textContent = error.message; }
    }
    document.getElementById('classificationSuggestion').addEventListener('toggle', event => {
        if (event.target.open) void recentSuggestions();
    });
    form.addEventListener('submit', async event => {
        event.preventDefault();
        const button = form.querySelector('button');
        button.disabled = true;
        try {
            await apiFetch('/api/classifications/suggestions', {
                method:'POST', headers:{'Content-Type':'application/json'},
                body:JSON.stringify(Object.fromEntries(new FormData(form))),
            });
            status.textContent = '建议已提交，待管理员审核。';
            form.reset();
            await recentSuggestions();
        } catch (error) {
            status.textContent = error.message;
        } finally {
            button.disabled = false;
        }
    });
});
