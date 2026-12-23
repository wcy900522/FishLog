/* ==========================================================================
   AnglrLog 动效工具（P4 数据与成就）
   - AnglrCount / AnglrCountScan：数字滚动，[data-count] 显式扫描后进入视口触发
   - AnglrSparkline：48×16 迷你折线，stroke-dasharray 入场描画
   - AnglrCelebrate：记录保存成功的一次水纹反馈
   无依赖；只动 opacity / transform / stroke-dashoffset；reduced-motion 时直接落终态。
   ========================================================================== */
(function () {
    'use strict';

    function motionPaused() { return document.hidden || document.documentElement.classList.contains('motion-off') || (window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches); }

    /* ---------------- 数字滚动 ---------------- */

    /**
     * 从 0 滚到目标值。
     * @param {HTMLElement} el
     * @param {number|string} target
     * @param {{duration?:number, decimals?:number, suffix?:string, prefix?:string, separator?:boolean}} [opts]
     */
    function AnglrCount(el, target, opts) {
        if (!el) return;
        var o = opts || {};
        var duration = o.duration == null ? 400 : o.duration;
        if (el.closest('#weather-info, .hero-weather')) duration = 0;
        var decimals = o.decimals || 0;
        var suffix = o.suffix || '';
        var prefix = o.prefix || '';
        var separator = !!o.separator;
        var value = Number(target);
        if (!Number.isFinite(value)) { el.textContent = prefix + String(target == null ? '' : target) + suffix; return; }

        function format(n) {
            var s = n.toFixed(decimals);
            if (separator) {
                var parts = s.split('.');
                parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',');
                s = parts.join('.');
            }
            return prefix + s + suffix;
        }

        if (motionPaused() || duration <= 0 || value === 0) {
            el.textContent = format(value);
            return;
        }

        el.setAttribute('aria-label', format(value));
        var start = null;
        function step(ts) {
            if (motionPaused()) { el.textContent = format(value); return; }
            if (start === null) start = ts;
            var p = Math.min((ts - start) / duration, 1);
            var eased = 1 - Math.pow(1 - p, 3);
            el.textContent = format(value * eased);
            if (p < 1) requestAnimationFrame(step);
            else el.textContent = format(value);
        }
        requestAnimationFrame(step);
    }

    var countIO = null;
    function countObserver() {
        if (countIO) return countIO;
        countIO = new IntersectionObserver(function (entries, obs) {
            entries.forEach(function (entry) {
                if (!entry.isIntersecting) return;
                runCount(entry.target);
                obs.unobserve(entry.target);
            });
        }, { threshold: 0.4 });
        return countIO;
    }

    function runCount(el) {
        if (el.classList.contains('is-counted')) return;
        el.classList.add('is-counted');
        AnglrCount(el, el.getAttribute('data-count'), {
            decimals: Number(el.getAttribute('data-count-decimals') || 0),
            suffix: el.getAttribute('data-count-suffix') || '',
            prefix: el.getAttribute('data-count-prefix') || '',
            separator: el.hasAttribute('data-count-sep'),
            duration: el.hasAttribute('data-count-duration') ? Number(el.getAttribute('data-count-duration')) : 400
        });
    }

    /**
     * 扫描 [data-count] 元素，进入视口时滚动。可重复调用（已处理的跳过）。
     * 可选属性：data-count-decimals / data-count-suffix / data-count-prefix / data-count-sep / data-count-duration
     */
    function AnglrCountScan(root) {
        var scope = root || document;
        var targets = scope.querySelectorAll('[data-count]:not(.is-counted):not(.is-count-queued)');
        if (!targets.length) return;
        if (!('IntersectionObserver' in window) || motionPaused()) {
            targets.forEach(runCount);
            return;
        }
        var io = countObserver();
        targets.forEach(function (el) {
            el.textContent = Number(el.getAttribute('data-count')).toLocaleString('zh-CN', {maximumFractionDigits:Number(el.getAttribute('data-count-decimals') || 0)});
            el.classList.add('is-count-queued');
            io.observe(el);
        });
    }

    /* ---------------- 迷你趋势线 ---------------- */

    /**
     * 生成 SVG 折线（默认 48×16）。入场时 stroke-dasharray 描画。
     * @param {number[]} values  至少 3 个点，不足返回 ''
     * @param {{width?:number, height?:number, stroke?:string, className?:string, title?:string}} [opts]
     * @returns {string} svg HTML
     */
    function AnglrSparkline(values, opts) {
        var o = opts || {};
        var data = (values || []).map(Number).filter(Number.isFinite);
        if (data.length < 3) return '';
        var w = o.width || 48;
        var h = o.height || 16;
        var pad = 1.5;
        var min = Math.min.apply(null, data);
        var max = Math.max.apply(null, data);
        var range = max - min || 1;
        var stepX = (w - pad * 2) / (data.length - 1);
        var pts = data.map(function (v, i) {
            var x = pad + i * stepX;
            var y = h - pad - ((v - min) / range) * (h - pad * 2);
            return [x.toFixed(2), y.toFixed(2)];
        });
        var d = pts.map(function (p, i) { return (i ? 'L' : 'M') + p[0] + ' ' + p[1]; }).join(' ');
        var last = pts[pts.length - 1];
        var trend = data[data.length - 1] >= data[0] ? 'up' : 'down';
        var cls = 'sparkline sparkline--' + trend + (o.className ? ' ' + o.className : '');
        var title = o.title ? '<title>' + String(o.title).replace(/[<>&]/g, '') + '</title>' : '';
        return '<svg class="' + cls + '" viewBox="0 0 ' + w + ' ' + h + '" width="' + w + '" height="' + h + '" aria-hidden="' + (o.title ? 'false' : 'true') + '" role="img">' +
            title +
            '<path class="sparkline__line" d="' + d + '" pathLength="100"/>' +
            '<circle class="sparkline__dot" cx="' + last[0] + '" cy="' + last[1] + '" r="1.8"/>' +
            '</svg>';
    }

    /* One completion gesture for every saved trip, including zero catch. */
    function AnglrCelebrate() {
        var stack = document.getElementById('toastStack') || document.body;
        var wrap = document.createElement('div');
        wrap.className = 'celebrate';
        wrap.setAttribute('aria-hidden', 'true');
        wrap.innerHTML = '<svg viewBox="0 0 24 24"><path d="m5 12 4 4L19 6"/></svg>';
        stack.appendChild(wrap);
        setTimeout(function () { wrap.remove(); }, 900);
        return wrap;
    }

    /* ---------------- 自动挂载 ---------------- */

    function settleCounts() {
        if (!motionPaused()) return;
        document.querySelectorAll('[data-count]').forEach(function (el) {
            el.classList.remove('is-counted');
            runCount(el);
            if (countIO) countIO.unobserve(el);
        });
    }
    window.matchMedia('(prefers-reduced-motion: reduce)').addEventListener('change', settleCounts);
    document.addEventListener('visibilitychange', settleCounts);
    document.addEventListener('DOMContentLoaded', function () { AnglrCountScan(document); });

    window.AnglrCount = AnglrCount;
    window.AnglrCountScan = AnglrCountScan;
    window.AnglrSparkline = AnglrSparkline;
    window.AnglrCelebrate = AnglrCelebrate;
})();
