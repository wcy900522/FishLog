document.addEventListener('DOMContentLoaded', () => {
    for (const form of document.querySelectorAll('[data-sea-classification-form]')) {
        const root = form.querySelector('[data-sea-classification-fields]');
        const initial = [...form.querySelectorAll('input[name="term"]')].map(input => input.value);
        AnglrTaxonomy.mount(root, ['channel','topic','method','water_type','scene','venue_type','structure','target_species'], {initial, multiple:true})
            .then(selectors => form.addEventListener('formdata', event => {
                event.formData.delete('term');
                for (const term of selectors.read().terms) event.formData.append('term', term);
            }))
            .catch(() => { root.textContent = '暂时无法载入分类，已选条件仍然有效。'; });
    }
});
