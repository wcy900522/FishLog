(() => {
    'use strict';
    const layout = document.getElementById('readingLayout');
    const topics = document.getElementById('readingTopics');
    const rail = document.getElementById('readingRail');
    const continuation = document.getElementById('readingNext');
    const more = document.getElementById('readingMore');
    const topicLinks = [...topics.querySelectorAll('[data-topic]')];
    const publish = document.getElementById('readingPublish');
    const guest = document.getElementById('readingGuest');
    let key, request, revision = 0;

    function topicLink(tag) {
        return topicLinks.find(a => a.dataset.topic === tag);
    }

    function setNavigation(post, guide) {
        const base = guide ? '/guides' : '/forum';
        const channels = post.classification?.filter(term => term.dimension === 'channel' && term.active !== false) ?? [];
        const channel = channels.find(term => term.primary) ?? channels[0];
        const active = topicLinks.find(a => channel && a.dataset.channel === channel.key) ?? topicLink(post.tag) ?? topicLinks[0];
        const allLabel = guide ? '全部攻略' : '全部帖子';
        document.getElementById('readingAllLabel').textContent = allLabel;
        topics.setAttribute('aria-label', guide ? '攻略分类' : '社区分类');
        rail.setAttribute('aria-label', guide ? '攻略推荐' : '社区推荐');
        for (const link of topicLinks) {
            const term = link.dataset.channel;
            link.href = term ? `${base}?term=${encodeURIComponent(term)}${guide ? '#guideResults' : ''}` : base;
            if (link === active) link.setAttribute('aria-current', 'page');
            else link.removeAttribute('aria-current');
        }
        more.href = active.getAttribute('href');
        more.textContent = active.dataset.topic ? `更多${active.dataset.topic}${guide ? '攻略' : ''}` : allLabel;
        publish.href = `${base}/create`;
        publish.querySelector('span').textContent = guide ? '写攻略' : '发布帖子';
        guest.href = `/login?next=${encodeURIComponent(publish.getAttribute('href'))}`;
        guest.textContent = guide ? '登录后写攻略' : '登录后发帖';
    }

    function thumbnail(url) {
        const source = new URL(url, location.origin);
        const local = source.pathname.match(/^\/static\/uploads\/forum\/(\d+_[a-f0-9]{32}\.(?:jpg|png|webp))$/);
        return source.origin === location.origin && local ? `/api/forum/thumbnails/${local[1]}` : url;
    }

    function row(item) {
        const cover = item.cover && AnglrPostImages.safe(item.cover);
        const meta = [item.tag, item.created_at?.slice(0, 10)].filter(Boolean).join(' · ');
        return `<a class="reading-row" href="/forum/posts/${item.id}">
            ${cover ? `<img loading="lazy" decoding="async" width="60" height="60" alt="" src="${escapeHTML(thumbnail(cover))}">` : ''}
            <span><strong>${escapeHTML(item.title)}</strong><small>${escapeHTML(meta)}</small></span>
        </a>`;
    }

    function section(title, items) {
        return items.length ? `<section><h2>${title}</h2>${items.map(row).join('')}</section>` : '';
    }

    function adjacent(label, item, icon) {
        return item ? `<a href="/forum/posts/${item.id}"><small><i class="fas fa-arrow-${icon}" aria-hidden="true"></i>${label}</small>
            <strong>${escapeHTML(item.title)}</strong></a>` : '';
    }

    function render(guide, {related = [], latest = [], previous, next} = {}) {
        rail.innerHTML = section('相关推荐', related) + section(guide ? '最新攻略' : '最新讨论', latest);
        if (guide && !rail.childElementCount) {
            rail.innerHTML = '<section class="reading-empty"><h2>攻略推荐</h2><a class="reading-browse" href="/guides">浏览全部攻略</a></section>';
        }
        rail.hidden = !rail.childElementCount;
        const links = adjacent('上一篇', previous, 'left') + adjacent('下一篇', next, 'right');
        const others = guide ? [] : related.filter(p => p.id !== previous?.id && p.id !== next?.id).slice(0, 3);
        continuation.innerHTML = (links ? `<div class="reading-adjacent">${links}</div>` : '') +
            (others.length ? `<div class="reading-extra">${others.map(row).join('')}</div>` : '');
    }

    async function show(post) {
        const current = ++revision;
        const guide = post?.section === 'guide';
        layout.classList.toggle('post-reading', Boolean(post));
        layout.classList.toggle('community-reading', post?.section === 'community');
        topics.hidden = !post;
        document.getElementById('readingContinue').hidden = !post;
        if (!post) {
            request = null;
            render(false);
            return;
        }
        setNavigation(post, guide);
        const terms = post.classification?.map(term => `${term.key}:${Boolean(term.primary)}`).join(',');
        const identity = `${post.id}:${post.section}:${post.tag}:${terms}`;
        if (!request || key !== identity) {
            key = identity;
            render(guide);
            request = apiFetch(`/api/forum/posts/${post.id}/reading`);
        }
        try {
            const data = await request;
            if (current === revision) render(guide, data);
        } catch {
            if (current === revision) {
                request = null;
                render(guide);
            }
        }
    }

    document.addEventListener('error', event => {
        const img = event.target;
        if (!(img instanceof HTMLImageElement)) return;
        if (img.closest('.reading-row')) {
            img.remove();
            return;
        }
        if (!layout.classList.contains('community-reading')) return;
        if (img.closest('.post-gallery')) {
            const link = img.parentElement;
            if (img.src !== link.href) {
                img.src = link.href;
                return;
            }
            link.setAttribute('aria-label', '图片加载失败，点击重试');
            link.textContent = '图片加载失败';
        }
        if (img.closest('.post-image-viewer')) img.alt = '图片加载失败';
    }, true);
    window.AnglrReading = {show, topicLink, thumbnail};
})();
