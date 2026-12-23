/* Shared feedback; no polling or whole-document observers. */
(() => {
    'use strict';
    const labels = new WeakMap();
    window.AnglrForm = {
        busy(button, busy, label = '正在保存…') {
            if (!button) return;
            if (busy) {
                if (!labels.has(button)) labels.set(button, button.innerHTML);
                button.textContent = label;
            } else if (labels.has(button)) {
                button.innerHTML = labels.get(button);
                labels.delete(button);
            }
            button.disabled = busy;
            button.setAttribute('aria-busy', String(busy));
        },
        message(form, text = '', kind = 'error') {
            const box = form?.querySelector('.form-feedback');
            if (!box) return;
            box.textContent = text;
            box.hidden = !text;
            box.dataset.kind = kind;
            if (text && kind === 'error') box.focus();
        }
    };
    const previews = new Map();
    window.AnglrMedia = {
        previewURLs(files, key = 'photos') {
            (previews.get(key) || []).forEach(URL.revokeObjectURL);
            const urls = files.map(file => URL.createObjectURL(file));
            previews.set(key, urls);
            return urls;
        }
    };
    addEventListener('pagehide', () => {
        previews.forEach(urls => urls.forEach(URL.revokeObjectURL));
        previews.clear();
    });
    function missingImage(img) {
        if (!(img instanceof HTMLImageElement) || !img.closest('main') || img.closest('.leaflet-container') || img.dataset.failed) return;
        img.dataset.failed = 'true';
        const fallback = document.createElement('span');
        fallback.className = 'image-unavailable';
        fallback.textContent = img.alt ? `${img.alt}暂不可用` : '图片暂不可用';
        img.hidden = true;
        img.insertAdjacentElement('afterend', fallback);
    }
    document.addEventListener('error', event => missingImage(event.target), true);
    document.addEventListener('DOMContentLoaded', () => {
        document.querySelectorAll('main img[src]').forEach(img => {
            if (img.complete && !img.naturalWidth) missingImage(img);
        });
    });
})();
