/* One preference for CSS and imperative motion; content stays visible without JS. */
(function () {
    'use strict';
    const root = document.documentElement;
    const preference = matchMedia('(prefers-reduced-motion: reduce)');
    const active = new Set();

    function enabled() {
        return !preference.matches && !document.hidden;
    }

    function sync() {
        root.classList.toggle('motion-off', preference.matches);
        root.classList.toggle('motion-hidden', document.hidden);
        if (!enabled()) {
            active.forEach(a => {
                try { a.finish(); } catch { a.cancel(); }
            });
        }
    }

    window.AnglrMotion = {
        enabled,
        arrive(element) {
            if (!enabled() || !element?.animate) return;
            element.getAnimations().forEach(a => a.cancel());
            const a = element.animate(
                [{ opacity: .52, transform: 'translate3d(0, 4px, 0)' }, { opacity: 1, transform: 'translate3d(0, 0, 0)' }],
                { duration: 240, easing: 'cubic-bezier(.22, 1, .36, 1)' }
            );
            active.add(a);
            a.finished.then(() => active.delete(a), () => active.delete(a));
        }
    };

    preference.addEventListener('change', sync);
    document.addEventListener('visibilitychange', sync);
    sync();

    document.addEventListener('DOMContentLoaded', () => {
        if (!('IntersectionObserver' in window)) return;

        // 1. Pause continuous ambient animations whenever offscreen (0% idle GPU drain).
        const viewportWatcher = new IntersectionObserver(entries => {
            entries.forEach(entry => {
                const visible = entry.isIntersecting;
                if (entry.target.classList.contains('brand-scene')) {
                    entry.target.classList.toggle('is-visible', visible);
                } else {
                    entry.target.classList.toggle('is-offscreen', !visible);
                }
            });
        }, { threshold: 0.05 });

        document.querySelectorAll('.home-hero__stage, .home-environment, .brand-scene').forEach(el => {
            viewportWatcher.observe(el);
        });

        // 2. Smooth scroll-triggered arrival ONLY for elements starting below the initial fold
        //    so above-the-fold content never flashes on initial paint.
        if (!enabled()) return;
        const foldLimit = (window.innerHeight || 800) * 0.9;
        const entrance = new IntersectionObserver((entries, observer) => {
            let batchIndex = 0;
            entries.forEach(entry => {
                if (!entry.isIntersecting) return;
                if (enabled()) {
                    if (batchIndex > 0) {
                        entry.target.style.setProperty('--stagger-delay', Math.min(batchIndex * 45, 180) + 'ms');
                    }
                    entry.target.classList.add('is-arriving');
                    batchIndex += 1;
                }
                observer.unobserve(entry.target);
            });
        }, { threshold: 0.1, rootMargin: '0px 0px -24px 0px' });

        const targets = document.querySelectorAll(
            '.home-environment, .home-community, .home-explore, .home-methods, .home-journal, ' +
            '.sea-home-overview > section, .sea-home-discovery, .sea-home-catalog > section, .sea-home-empty, ' +
            '.technique-card, .discovery-card, .publish-option'
        );
        targets.forEach(el => {
            if (el.getBoundingClientRect().top > foldLimit) {
                entrance.observe(el);
            }
        });
    });
})();
