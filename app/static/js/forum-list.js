// Shared by the community, guide indexes and the compact home feed.
const ForumList = (() => {
    const container = document.querySelector('#postsContainer, #latest-posts');
    const compact = container.id === 'latest-posts';
    const galleries = new WeakMap();
    const escape = value => String(value ?? '').replace(/[&<>"']/g, c =>
        ({'&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'}[c]));

    function timeLabel(value) {
        if (!value) return '—';
        const iso = /(Z|[+-]\d\d:\d\d)$/.test(value) ? value : value + 'Z';
        const date = new Date(iso);
        if (!Number.isFinite(+date)) return '—';
        const minutes = Math.floor((Date.now() - date) / 60000);
        const label = minutes < 1 ? '刚刚' : minutes < 60 ? `${minutes} 分钟前` :
            minutes < 1440 ? `${Math.floor(minutes / 60)} 小时前` : minutes < 10080 ? `${Math.floor(minutes / 1440)} 天前` :
            `${date.getFullYear() === new Date().getFullYear() ? '' : date.getFullYear() + '/'}${date.getMonth()+1}/${date.getDate()}`;
        const full = date.toLocaleString('zh-CN', {hour12:false});
        return `<time datetime="${escape(iso)}" title="${full}" aria-label="最后活跃 ${full}">${label}</time>`;
    }

    function number(value, icon, name) {
        const n = Number.isFinite(value) ? value : '—';
        const text = n >= 100000000 ? (n / 100000000).toFixed(1) + '亿' : n >= 10000 ? (n / 10000).toFixed(1) + '万' : n;
        return `<span class="topic-stat" title="${name} ${n}" aria-label="${name} ${n}"><i aria-hidden="true" class="fas fa-${icon}"></i>${text}</span>`;
    }

    function avatar({nickname, avatar}) {
        const name = nickname || '未知用户';
        const src = avatar && AnglrPostImages.safe(avatar);
        return `<span class="topic-avatar" role="img" aria-label="${escape(name)}" title="${escape(name)}">${escape([...name][0])}
            ${src ? `<img loading="lazy" src="${escape(src)}" alt="" referrerpolicy="no-referrer">` : ''}</span>`;
    }

    function categories(post) {
        const terms = (post.classification || []).filter(t => t.key && t.label && t.active !== false);
        const primary = terms.find(t => t.dimension === (post.section === 'guide' ? 'channel' : 'content_type'))
            || terms.find(t => t.primary) || {label:post.tag};
        if (compact) {
            if (post.section === 'guide') return '<a class="home-guide-tag" href="/guides">攻略分享</a>';
            const value = primary.key || primary.label;
            if (!value) return '';
            const query = new URLSearchParams(primary.key ? {term:value} : {tag:value});
            return `<a href="/forum?${query}">${escape(primary.label)}</a>`;
        }
        const labels = new Set();
        return [primary, ...terms].filter(t => t.label && !labels.has(t.label) && labels.add(t.label))
            .slice(0,4).map((t,i) => {
                const chip = [...document.querySelectorAll('#tagFilter [data-channel]')].find(b => b.dataset.channel === t.key);
                const icon = !i && chip ? chip.firstElementChild?.outerHTML || '' : '';
                return `<button type="button" ${t.key ? `data-term="${escape(t.key)}"` : `data-tag="${escape(t.label)}"`}
                    title="${escape(t.label)}">${icon}${escape(t.label)}</button>`;
            }).join('');
    }

    function cover(button, gallery) {
        const index = gallery.queue.shift();
        if (index === undefined) {
            button.remove();
            return;
        }
        gallery.index = index;
        button.querySelector('img').src = '/api/forum/thumbnails/' + new URL(gallery.urls[index]).pathname.split('/').pop();
    }

    function row(post) {
        const el = document.createElement('article');
        el.className = compact ? 'home-post' : 'post-row';
        const urls = AnglrPostImages.gallery(post.image_urls);
        const preferred = urls.indexOf(AnglrPostImages.gallery([post.cover_url])[0]);
        const queue = urls.map((_,i) => i).filter(i => new URL(urls[i]).origin === location.origin);
        if (queue.includes(preferred)) queue.unshift(...queue.splice(queue.indexOf(preferred), 1));
        const author = {nickname:post.user_nickname || '未知用户', avatar:post.user_avatar};
        const title = post.title?.trim() || author.nickname + (urls.length ? '的图片分享' : '的帖子');
        const link = `/forum/posts/${Number(post.id)}`;
        el.innerHTML = `
            <div class="topic-main">
                <div class="topic-copy">
                    <h3 class="post-preview-title clamp-2"><a href="${link}" title="${escape(title)}">${post.is_pinned ? '<span class="post-row__pin"><i class="fas fa-thumbtack"></i>置顶</span>' : ''}${post.is_featured ? '<span class="post-row__featured">精华</span>' : ''}${escape(title)}</a></h3>
                    <div class="topic-meta">${categories(post)}${compact ? '' : `<span>${escape(author.nickname)}</span>`}</div>
                </div>
                ${urls.length ? `<button type="button" class="post-row__cover" aria-label="预览帖子图片，共 ${urls.length} 张">
                    ${queue.length ? '<img width="88" height="60" loading="lazy" decoding="async" alt="">' : '<i class="fas fa-image" aria-hidden="true"></i> 看图'}${urls.length>1 ? `<span>${urls.length} 图</span>` : ''}</button>` : ''}
            </div>
            <div class="topic-people">${avatar(author)}${compact ? '' : (post.participants || []).slice(0,4).map(avatar).join('')}<span class="topic-name">${escape(author.nickname)}</span></div>
            ${number(post.comment_count,'comment','回复')}${number(post.view_count,'eye','浏览')}${timeLabel(post.activity_at || post.created_at)}`;
        const button = el.querySelector('.post-row__cover');
        if (button) {
            // Legacy external images have no local derivative. Fetch only on demand.
            const gallery = {urls,queue,link,index:Math.max(0,preferred)};
            galleries.set(button,gallery);
            if (queue.length) cover(button,gallery);
        }
        return el;
    }

    container.addEventListener('error', event => {
        const button = event.target.closest('.post-row__cover');
        if (button) cover(button,galleries.get(button));
        else if (event.target.closest('.topic-avatar')) event.target.remove();
    }, true);
    function openPost(event) {
        const row = event.target.closest('article');
        if (!row || event.defaultPrevented || event.target.closest('a, button, input, select, textarea, [role="button"]')) return;
        const selection = window.getSelection();
        if (selection && !selection.isCollapsed && selection.containsNode(row, true)) return;

        // Keep the real title link as the single keyboard target, without an overlay over the text.
        const link = row.querySelector('h3 a');
        if (!link) return;
        if (event.button === 1 || event.ctrlKey || event.metaKey || event.shiftKey) {
            window.open(link.href, '_blank', 'noopener');
        } else if (event.button === 0) {
            link.click();
        }
    }
    container.addEventListener('auxclick', event => {
        if (event.button === 1) openPost(event);
    });
    container.addEventListener('click', event => {
        const button = event.target.closest('.post-row__cover');
        if (!button) return openPost(event);
        const {urls,index,link} = galleries.get(button);
        button.focus({preventScroll:true});
        AnglrPostImages.view(urls,index,link);
    });
    return {row};
})();
