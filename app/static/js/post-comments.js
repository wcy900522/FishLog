(() => {
    'use strict';
    const drafts = new Map();
    const PREVIEW = 3;
    const hint = '说说你的看法，分享你的垂钓经验……';
    const avatar = (name, src) => {
        const url = src && AnglrPostImages.safe(src);
        return `<span class="avatar" aria-hidden="true">${initialOf(name)}${url ?
            `<img loading="lazy" src="${escapeHTML(url)}" alt="">` : ''}</span>`;
    };

    function mount(post, me) {
        const section = document.getElementById('comments');
        const container = section.parentElement;
        const endpoint = '/api/forum/posts/' + post.id + '/comments';
        const mobile = matchMedia('(max-width: 767.98px)');
        const token = localStorage.getItem('token');
        const locked = me && (!me.can_post || me.is_disabled);
        const loginKey = 'comment-return:' + post.id;
        const lifecycle = new AbortController();
        const {signal} = lifecycle;
        const threads = new Map(), comments = new Map();
        let order = 'oldest', more, offset = 0, pageRequest, version = 0;
        let target = null, editing = false, composing = false, sending = false;
        let noticeTimer, viewportFrame, shift = 0, shiftedTo;
        const action = locked ? '该帖子已关闭评论' : me ? '发表评论' : '登录后参与讨论';
        section.innerHTML = `
            <header class="discussion-head">
                <h2 id="commentsTitle"><i class="far fa-comments" aria-hidden="true"></i>评论 <span data-comment-count></span></h2>
                <button data-sort="latest">最新<span>评论</span></button>
                <button data-sort="oldest">最早<span>评论</span></button>
                ${locked ? '' : '<button class="btn btn-secondary" data-action="write"><i class="fas fa-pen"></i>发表评论</button>'}
            </header>
            <button class="discussion-page" data-action="previous" hidden>加载上方评论</button>
            <div class="comment-list"></div>
            <p class="discussion-empty" hidden>还没有评论，来分享你的看法吧。</p>
            <button class="discussion-page" data-action="more" hidden>加载更多评论</button>
            <div class="comment-dock">
                <div class="dock-summary">
                    ${me ? avatar(me.nickname, me.avatar) : ''}
                    <button class="dock-prompt" data-action="resume" ${locked ? 'disabled' : ''}></button>
                    ${me && !locked ? '<button class="btn btn-primary" data-action="resume">发表评论</button>' : ''}
                    <a class="dock-mobile" href="#comments" aria-label="查看评论"><i class="far fa-comment"></i><span data-comment-count></span></a>
                    <button class="dock-mobile" data-like-post aria-label="点赞帖子" aria-pressed="${!!post.liked}"
                        ${post.liked || post.user_id === me?.id ? 'disabled' : ''}><i class="fas fa-heart"></i>${post.like_count || 0}</button>
                </div>
                <div class="dock-editor" hidden>
                    <div class="dock-quote" hidden>
                        <button data-action="detach" aria-label="关闭引用"><i class="fas fa-xmark"></i></button>
                        <strong></strong><span></span>
                    </div>
                    <textarea id="newComment" rows="2" aria-label="评论内容"></textarea>
                    <div class="dock-controls">
                        <output for="newComment"></output>
                        <button data-action="cancel"></button>
                        <button data-action="collapse" aria-label="收起编辑器"><i class="fas fa-chevron-down"></i></button>
                        <button class="btn btn-primary" id="submitCommentBtn" data-action="send"></button>
                    </div>
                </div>
            </div>`;
        const find = selector => section.querySelector(selector);
        const list = find('.comment-list'), next = find('[data-action=more]'), prev = find('[data-action=previous]');
        const dock = find('.comment-dock');
        const summary = dock.querySelector('.dock-summary'), editor = dock.querySelector('.dock-editor');
        const input = dock.querySelector('textarea'), quote = dock.querySelector('.dock-quote');
        const send = dock.querySelector('#submitCommentBtn'), cancel = dock.querySelector('[data-action=cancel]');
        const prompt = dock.querySelector('.dock-prompt');
        const notice = document.createElement('div');
        notice.className = 'comment-notice';
        notice.setAttribute('role', 'status');
        notice.hidden = true;
        document.body.append(notice);
        document.body.classList.add('reading-discussion');

        function count(value) {
            post.comment_count = value;
            container.querySelectorAll('[data-comment-count]').forEach(el => el.textContent = value);
        }
        function render(c) {
            if (c.deleted) return `<p class="removed-comment" id="comment-${c.id}">该评论已删除</p>`;
            const manage = me && (me.id === c.user_id || me.is_admin);
            const recipient = c.root_id ? `<span>回复 <b>${escapeHTML(c.reply_to_nickname || '已删除的评论')}</b></span>` : '';
            const long = c.content.length > 240 || c.content.split('\n').length > 6;
            return `<article class="comment" id="comment-${c.id}" data-id="${c.id}">
                ${avatar(c.user_nickname, c.user_avatar)}
                <div class="comment__main">
                    <div class="comment__head">
                        <strong>${escapeHTML(c.user_nickname || '未知用户')}</strong>
                        ${levelChip(c.user_level, c.user_title)}${recipient}
                        <time datetime="${escapeHTML(c.created_at)}">${formatDate(c.created_at)}</time>
                    </div>
                    <div class="comment__content${long && !c.full ? ' clipped' : ''}" id="comment-content-${c.id}">${escapeHTML(c.content)}</div>
                    ${long ? `<button data-action="read">${c.full ? '收起全文' : '展开全文'}</button>` : ''}
                    <div class="comment__actions">
                        <button data-action="like" aria-label="点赞评论" aria-pressed="${!!c.liked}"
                            ${c.liked || c.user_id === me?.id ? 'disabled' : ''}><i class="fas fa-heart"></i>${c.like_count || 0}</button>
                        ${locked ? '' : '<button data-action="reply"><i class="fas fa-reply"></i>回复</button>'}
                        ${manage && !locked ? '<button data-action="edit"><i class="fas fa-pen"></i>编辑</button>' : ''}
                        ${manage ? '<button data-action="delete"><i class="fas fa-trash"></i>删除</button>' : ''}
                    </div>
                </div>
            </article>`;
        }

        function draw(thread) {
            const {root, replies, expanded, recent} = thread;
            const shown = expanded ? replies : replies.filter((item, i) => i < PREVIEW || recent.has(item.id));
            const remaining = Math.max(0, root.reply_count - shown.length);
            thread.node.innerHTML = render(root) + (root.reply_count ? `
                <div class="thread-replies">
                    ${shown.map(render).join('')}
                    <div class="thread-options">
                        ${remaining ? `<button data-action="expand">展开剩余${remaining}条回复</button>` : ''}
                        ${shown.length > PREVIEW ? '<button data-action="fold">收起回复</button>' : ''}
                    </div>
                </div>` : '');
        }

        function addThread(root, before = null) {
            if (threads.has(root.id)) return;
            const node = document.createElement('div');
            node.className = 'comment-thread';
            node.dataset.root = root.id;
            const replies = root.replies || [];
            const thread = {node, root, replies, recent:new Set(replies.slice(PREVIEW).map(r => r.id)),
                after:replies[PREVIEW - 1]?.id};
            comments.set(root.id, root);
            replies.forEach(r => comments.set(r.id, r));
            threads.set(root.id, thread);
            draw(thread);
            list.insertBefore(node, before);
        }

        function syncPage() {
            prev.hidden = !offset;
            next.hidden = !more;
            find('.discussion-empty').hidden = threads.size > 0;
            section.querySelectorAll('[data-sort]').forEach(el => el.setAttribute('aria-pressed', el.dataset.sort === order));
        }

        function setPage(data) {
            threads.clear();
            comments.clear();
            list.replaceChildren();
            offset = data.offset || 0;
            more = data.comments_more;
            (data.comments || []).forEach(c => addThread(c));
            count(data.comment_count ?? threads.size);
            syncPage();
        }

        async function load(mode, sort = order, focus) {
            if (pageRequest && mode !== 'replace') return;
            pageRequest?.abort();
            const controller = pageRequest = new AbortController();
            const params = new URLSearchParams({sort});
            if (focus) params.set('focus', focus);
            if (mode === 'more') {
                params.set('offset', offset + threads.size);
                if (list.lastChild) params.set('after', list.lastChild.dataset.root);
            } else if (mode === 'previous') {
                params.set('offset', Math.max(0, offset - 30));
                params.set('limit', Math.min(30, offset));
            }
            try {
                const data = await apiFetch(endpoint + '?' + params, {signal:controller.signal});
                if (controller !== pageRequest || signal.aborted) return;
                if (mode === 'replace') {
                    order = sort;
                    version++;
                    setPage(data);
                } else {
                    const before = mode === 'previous' ? list.firstChild : null;
                    data.comments.forEach(c => addThread(c, before));
                    if (before) offset = data.offset;
                    else more = data.comments_more;
                    count(data.comment_count);
                    syncPage();
                }
                return true;
            } catch (e) {
                if (!controller.signal.aborted) AnglrToast.error(e.message + '，请重试');
            } finally {
                if (pageRequest === controller) pageRequest = null;
            }
        }

        async function expand(thread) {
            if (thread.busy) return;
            thread.busy = true;
            const epoch = version;
            try {
                if (thread.replies.length < thread.root.reply_count) {
                    const params = new URLSearchParams({root_id:thread.root.id, limit:10,
                        offset:thread.replies.filter(c => !thread.recent.has(c.id)).length});
                    if (thread.after) params.set('after', thread.after);
                    const data = await apiFetch(endpoint + '?' + params, {signal});
                    if (epoch !== version || !thread.node.isConnected) return;
                    for (const item of data.comments) {
                        if (!comments.has(item.id)) {
                            comments.set(item.id, item);
                            thread.replies.push(item);
                        }
                        thread.recent.delete(item.id);
                        thread.after = item.id;
                    }
                    thread.replies.sort((a,b) => a.created_at.localeCompare(b.created_at) || a.id-b.id);
                    if (!data.comments_more) thread.root.reply_count = thread.replies.length;
                    count(data.comment_count);
                }
                thread.expanded = true;
                draw(thread);
            } finally { thread.busy = false; }
        }

        // The same dock is bounded by the discussion on desktop and the whole post on phones.
        function positionDock() {
            if (mobile.matches || !editor.hidden) {
                if (dock.parentElement !== container) container.append(dock);
            } else if (dock.parentElement !== section) section.append(dock);
            viewport();
            refreshPrompt();
        }
        function viewport() {
            dock.classList.toggle('short', section.offsetHeight < innerHeight - 64);
            const vv = window.visualViewport;
            const height = vv?.height || innerHeight;
            const inset = editor.hidden ? 0 : Math.max(0, innerHeight - height - (vv?.offsetTop || 0));
            dock.style.setProperty('--keyboard', inset + 'px');
            dock.style.setProperty('--editor-limit', Math.min(300, Math.max(136, height * .61)) + 'px');
            dock.classList.toggle('keyboard-open', inset > 40);
            dock.classList.toggle('compact', height < 345);
            if (!editor.hidden) {
                document.body.style.setProperty('--comment-visible-top', (vv?.offsetTop || 0) + 'px');
            }
            if (!editor.hidden && target && document.activeElement === input) {
                const row = document.getElementById('comment-' + target.id);
                if (!row) return;
                const rect = row.getBoundingClientRect();
                const delta = Math.ceil(rect.bottom - dock.getBoundingClientRect().top + 6);
                if (delta > 0 && rect.top < innerHeight && rect.bottom > 0) {
                    const before = scrollY;
                    window.scrollBy({top:delta, behavior:'instant'});
                    shift += scrollY - before;
                    shiftedTo = scrollY;
                }
            }
        }
        function scheduleViewport() {
            cancelAnimationFrame(viewportFrame);
            viewportFrame = requestAnimationFrame(viewport);
        }

        function key() {
            return [me?.id, post.id, editing ? 'edit' : 'reply', target?.id || 0].join('/');
        }
        function refreshPrompt() {
            const text = drafts.get(key())?.text;
            const label = editing ? '编辑评论' : target ? '回复 @' + target.user_nickname : '';
            prompt.textContent = !me || locked ? action :
                (label || text ? (label || '草稿') + (text ? ' · ' + text : '……') : mobile.matches ? '说点什么……' : hint);
            const button = summary.querySelector('.btn');
            if (button) button.textContent = editing ? '继续编辑' : target ? '继续回复' : action;
        }
        function sizeInput() {
            const length = [...input.value].length;
            editor.querySelector('output').textContent = length + ' / 2000';
            input.style.height = 'auto';
            input.style.height = input.scrollHeight + 2 + 'px';
            send.disabled = sending || !input.value.trim() || length > 2000;
        }
        function remember() {
            const saved = drafts.get(key());
            if (saved?.text !== input.value) drafts.set(key(), {text:input.value});
            sizeInput();
        }
        function signIn(item) {
            try {
                sessionStorage.setItem(loginKey, JSON.stringify({id:item?.id, y:scrollY, order, at:Date.now()}));
            } catch {}
            redirectToLogin('登录后参与讨论');
        }
        function open(item = null, edit = false) {
            if (sending) return;
            if (!me || !localStorage.getItem('token')) return signIn(item);
            if (locked) return AnglrToast.warning(action);
            if (token !== localStorage.getItem('token')) return location.reload();
            notice.hidden = true;
            document.body.classList.add('comment-writing');
            if (target && target.id !== item?.id && drafts.get(key())?.text) AnglrToast.info('草稿已保留，返回原评论可继续输入');
            target = item;
            editing = edit;
            quote.hidden = !item;
            if (item) {
                quote.querySelector('strong').textContent = edit ? '编辑评论' : '正在回复 @' + item.user_nickname;
                quote.querySelector('span').textContent = item.content;
            }
            input.placeholder = edit ? '修改评论内容' : item ? '回复 @' + item.user_nickname + '……' : hint;
            input.value = drafts.get(key())?.text ?? (edit ? item.content : '');
            cancel.textContent = edit ? '取消编辑' : item ? '取消回复' : '取消';
            send.textContent = edit ? '保存修改' : item ? '发送回复' : action;
            summary.hidden = true;
            editor.hidden = false;
            dock.classList.add('open');
            positionDock();
            sizeInput();
            input.focus({preventScroll:true});
            scheduleViewport();
        }
        function collapse(clear = false) {
            if (sending) return;
            input.blur();
            composing = false;
            document.body.classList.remove('comment-writing');
            document.body.style.removeProperty('--comment-visible-top');
            if (clear) { target = null; editing = false; input.value = ''; }
            summary.hidden = false;
            editor.hidden = true;
            dock.classList.remove('open');
            positionDock();
            if (shift && Math.abs(scrollY - shiftedTo) < 3) window.scrollBy({top:-shift, behavior:'instant'});
            shift = 0;
        }

        async function locate(id) {
            let row = document.getElementById('comment-' + id);
            if (!row) {
                if (!await load('replace', order, id)) return;
                row = document.getElementById('comment-' + id);
            }
            row?.scrollIntoView({block:'center', behavior:'instant'});
            highlight(row);
        }
        function highlight(row) {
            if (!row) return;
            row.classList.remove('just-sent');
            requestAnimationFrame(() => row.classList.add('just-sent'));
        }
        function success(item) {
            const row = document.getElementById('comment-' + item.id);
            const rect = row?.getBoundingClientRect();
            highlight(row);
            if (rect && rect.top >= 68 && rect.bottom <= Math.min(innerHeight, dock.getBoundingClientRect().top)) {
                return AnglrToast.success(item.root_id ? '回复已发送' : '评论已发表');
            }
            notice.innerHTML = '评论成功，<button>查看我的评论</button>';
            notice.hidden = false;
            notice.querySelector('button').onclick = () => { notice.hidden = true; locate(item.id); };
            clearTimeout(noticeTimer);
            noticeTimer = setTimeout(() => notice.hidden = true, 8000);
        }
        function updateThread(item, edit) {
            const thread = threads.get(item.root_id || item.id);
            if (edit) {
                Object.assign(comments.get(item.id) || {}, {content:item.content});
                const el = document.getElementById('comment-content-' + item.id);
                if (el && thread) draw(thread);
                return;
            }
            count(item.comment_count);
            if (item.root_id && thread) {
                thread.root.reply_count = item.thread_count;
                if (!comments.has(item.id)) {
                    comments.set(item.id, item);
                    thread.replies.push(item);
                }
                thread.recent.add(item.id);
                draw(thread);
            } else if (!item.root_id) {
                if (order === 'latest' && !offset) addThread(item, list.firstChild);
                else if (order === 'oldest' && !more) addThread(item);
            }
            syncPage();
        }

        async function submit() {
            if (sending || composing || locked || !me) return;
            if (token !== localStorage.getItem('token')) return location.reload();
            remember();
            if (send.disabled) return input.focus({preventScroll:true});
            const draft = drafts.get(key());
            const edit = editing;
            const payload = {content:draft.text.trim()};
            if (!edit) {
                draft.requestKey ||= crypto.randomUUID?.() || 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, c => {
                    const value = crypto.getRandomValues(new Uint8Array(1))[0] & 15;
                    return (c === 'x' ? value : (value & 3) | 8).toString(16);
                });
                payload.request_key = draft.requestKey;
                if (target) payload.parent_id = target.id;
            }
            const label = send.textContent;
            sending = true;
            input.readOnly = send.disabled = true;
            send.textContent = '发送中…';
            const controller = new AbortController();
            const timeout = setTimeout(() => controller.abort(), 20000);
            let item;
            try {
                item = await apiFetch(edit ? '/api/forum/comments/' + target.id : endpoint, {
                    method:edit ? 'PUT' : 'POST', headers:{'Content-Type':'application/json'},
                    body:JSON.stringify(payload), signal:controller.signal
                });
            } catch (e) {
                AnglrToast.error(controller.signal.aborted ? '请求超时，草稿已保留，请重试' :
                    e instanceof TypeError ? '网络异常，草稿已保留，请重试' : e.message);
            } finally {
                clearTimeout(timeout);
                sending = input.readOnly = send.disabled = false;
                send.textContent = label;
            }
            if (!item || signal.aborted) return;
            drafts.delete(key());
            collapse(true);
            if (item.status === 'pending') return AnglrToast.info('评论已提交，等待审核');
            // Cancel stale reads so they cannot roll back counts or inserted rows.
            pageRequest?.abort();
            pageRequest = null;
            version++;
            const anchor = document.elementFromPoint(innerWidth / 2, innerHeight / 3)?.closest('.comment');
            const top = anchor?.getBoundingClientRect().top;
            updateThread(item, edit);
            if (anchor?.isConnected) window.scrollBy({top:anchor.getBoundingClientRect().top - top, behavior:'instant'});
            if (edit) AnglrToast.success('评论已更新');
            else success(item);
        }

        async function remove(item, thread) {
            if (!await AnglrConfirm({title:'删除评论', body:'删除后不可恢复，确认删除这条评论？', danger:true, okText:'删除'})) return;
            const data = await apiFetch('/api/forum/comments/' + item.id, {method:'DELETE'});
            pageRequest?.abort();
            version++;
            count(data.comment_count);
            comments.delete(item.id);
            if (item.root_id) thread.replies = thread.replies.filter(r => r.id !== item.id);
            else Object.assign(thread.root, {deleted:true, content:''});
            for (const reply of thread.replies) {
                if (reply.parent_id === item.id) reply.reply_to_nickname = null;
            }
            if (target?.id === item.id) {
                quote.querySelector('span').textContent = '该评论已删除';
                target.content = '';
            }
            thread.root.reply_count = data.thread_count;
            if (thread.root.deleted && !data.thread_count) {
                threads.delete(thread.root.id);
                thread.node.remove();
            } else draw(thread);
            syncPage();
            AnglrToast.success('评论已删除');
        }
        async function handleClick(event) {
            const button = event.target.closest('button');
            if (!button || button.disabled) return;
            const {action, sort} = button.dataset;
            const item = comments.get(Number(button.closest('.comment')?.dataset.id));
            const thread = threads.get(Number(button.closest('.comment-thread')?.dataset.root));
            try {
                if (sort) {
                    if (sort !== order || pageRequest) await load('replace', sort);
                    return;
                }
                if (button.hasAttribute('data-like-post')) return likePost(event);
                switch (action) {
                    case 'write': return open();
                    case 'resume': return open(target, editing);
                    case 'reply': return open(item);
                    case 'edit': return open(item, true);
                    case 'cancel':
                        if (!target) return collapse();
                        return open();
                    case 'detach': return open();
                    case 'collapse': return collapse();
                    case 'send': return await submit();
                    case 'more': case 'previous': return await load(action);
                    case 'expand': return await expand(thread);
                    case 'fold':
                        thread.expanded = false;
                        thread.recent.clear();
                        return draw(thread);
                    case 'read':
                        item.full = !item.full;
                        button.previousElementSibling.classList.toggle('clipped', !item.full);
                        button.textContent = item.full ? '收起全文' : '展开全文';
                        break;
                    case 'delete': if (!sending) return await remove(item, thread); break;
                    case 'like': {
                        if (!requireLogin('登录后即可点赞')) return;
                        button.disabled = true;
                        const result = await apiFetch('/api/forum/comments/' + item.id + '/likes', {method:'POST'});
                        item.liked = true;
                        if (result.message !== '已点赞') item.like_count++;
                        button.setAttribute('aria-pressed','true');
                        button.innerHTML = '<i class="fas fa-heart"></i>' + item.like_count;
                    }
                }
            } catch (e) {
                button.disabled = false;
                if (!signal.aborted) AnglrToast.error(e.message + '，请重试');
            }
        }
        container.addEventListener('click', event => {
            if (section.contains(event.target) || dock.contains(event.target)) handleClick(event);
        }, {signal});
        container.addEventListener('error', event => {
            if (event.target.matches('.avatar img')) event.target.remove();
        }, {capture:true, signal});
        input.addEventListener('input', remember);
        input.addEventListener('compositionstart', () => composing = true);
        input.addEventListener('compositionend', () => composing = false);
        editor.addEventListener('keydown', event => {
            if (composing || event.isComposing || event.keyCode === 229) return;
            if (event.key === 'Escape') { event.preventDefault(); collapse(); prompt.focus({preventScroll:true}); }
            if (event.key === 'Enter' && (event.ctrlKey || event.metaKey)) {
                event.preventDefault();
                if (!event.repeat) submit();
            }
        });

        setPage(post);
        positionDock();
        const resize = new ResizeObserver(scheduleViewport);
        resize.observe(list);
        resize.observe(dock);
        const intersection = new IntersectionObserver(([entry]) => {
            dock.classList.toggle('in-range', entry.isIntersecting);
        }, {rootMargin:'0px 0px -120px'});
        intersection.observe(section);
        window.addEventListener('resize', scheduleViewport, {signal});
        mobile.addEventListener('change', positionDock, {signal});
        for (const type of ['resize','scroll']) window.visualViewport?.addEventListener(type, scheduleViewport, {signal});
        function checkAccount() {
            if (token !== localStorage.getItem('token')) {
                drafts.clear();
                location.reload();
            }
        }
        window.addEventListener('storage', checkAccount, {signal});
        window.addEventListener('pageshow', checkAccount, {signal});
        async function restore() {
            let saved;
            try {
                saved = JSON.parse(sessionStorage.getItem(loginKey));
                sessionStorage.removeItem(loginKey);
            } catch {}
            if (!saved || Date.now() - saved.at > 900000) return;
            if (saved.id || saved.order !== order) {
                if (!await load('replace', saved.order, saved.id)) return;
            }
            if (saved.id) await locate(saved.id);
            else scrollTo({top:saved.y, behavior:'instant'});
            if (!saved.id || comments.has(saved.id)) open(comments.get(saved.id));
        }
        if (me) restore();

        return {open, destroy() {
            lifecycle.abort();
            resize.disconnect();
            intersection.disconnect();
            pageRequest?.abort();
            cancelAnimationFrame(viewportFrame);
            clearTimeout(noticeTimer);
            notice.remove();
            dock.remove();
            document.body.classList.remove('reading-discussion', 'comment-writing');
            document.body.style.removeProperty('--comment-visible-top');
        }};
    }

    window.AnglrComments = {mount};
})();
