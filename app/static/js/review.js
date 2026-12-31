(() => {
    'use strict';
    const $ = id => document.getElementById(id);
    const root = '/api/admin/review';
    const names = {draft:'未公开',pending_review:'待审核',verified:'已核实，待公开',published:'已公开',outdated:'待复核',archived:'已归档',
        unknown:'待核实',location_only:'仅地点资料',confirmed_fishing:'可作钓',conditional_fishing:'有条件开放',restricted:'限制开放',prohibited:'禁止作钓'};
    const kinds = {official:'官方',operator:'经营者',open_data:'公开数据'};
    const waterNames = {river:'河流',lake:'湖泊',reservoir:'水库',pond:'池塘',pay_pond:'黑坑',sea:'海水',brackish:'河口咸淡水',other:'其他'};
    const coordinateNames = {manual_wgs84:'用户提供',browser_wgs84:'设备定位',tianditu_search:'天地图检索',tianditu_map:'地图选点',legacy_unverified:'历史坐标待核实'};
    let offset = 0, mediaOffset = 0, activeId = null, busy = false;
    const node = (tag, text) => {
        const element = document.createElement(tag);
        if (text !== undefined) element.textContent = text;
        return element;
    };
    const status = text => $('reviewStatus').textContent = text;
    async function run(action) {
        if (busy) return;
        busy = true;
        $('reviewWorkspace').setAttribute('aria-busy','true');
        try { await action(); }
        catch (error) { status(error.message); $('reviewStatus').focus(); }
        finally { busy = false; $('reviewWorkspace').removeAttribute('aria-busy'); }
    }
    const button = (text, action, style = 'secondary') => {
        const b = node('button',text);
        b.type = 'button';
        b.className = 'btn btn-'+style;
        b.onclick = () => run(async () => {
            b.disabled = true;
            try { await action(); } finally { b.disabled = false; }
        });
        return b;
    };
    const req = (path, method='GET', body) => apiFetch(root+path,{method,...(body?{
        headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{})});
    function field(parent, name, label, options = {}) {
        const wrapper = node('label',label);
        const input = node(options.choices?'select':options.type==='textarea'?'textarea':'input');
        input.className = options.type==='checkbox'?'form-check-input':options.choices?'form-select':'form-control';
        input.name = name;
        if (options.choices) {
            for (const [value,text] of options.choices) input.append(new Option(text,value));
        } else if (options.type !== 'textarea') input.type = options.type || 'text';
        if (options.type==='checkbox') input.checked = !!options.value;
        else input.value = options.value ?? '';
        if (options.type==='number') input.step = 'any';
        if (options.maxLength) input.maxLength = options.maxLength;
        wrapper.append(input);
        parent.append(wrapper);
        return input;
    }
    function summary(data, showName=false) {
        const list = node('dl');
        list.className = 'review-facts';
        const location=[...new Set([data.province,data.city,data.district].filter(Boolean))].join(' ');
        const position=data.latitude!=null&&data.longitude!=null?data.latitude+', '+data.longitude+' ('+data.coordinate_crs+')':'';
        const facts = [
            ['钓点名称',showName?data.name:null],['所在地区',location],['水域类型',waterNames[data.water_type]||data.water_type],
            ['提交坐标',position],['坐标来源',coordinateNames[data.coordinate_source]||data.coordinate_source],
            ['目标鱼种',data.target_species],['适钓季节',data.best_season],['标签',data.tags],['地点介绍',data.description]
        ];
        for (const [label,value] of facts) {
            if (value === null || value === undefined || value === '') continue;
            const item = node('div');
            if (label==='地点介绍') item.className='review-description';
            item.append(node('dt',label),node('dd',String(value)));
            list.append(item);
        }
        return list;
    }
    function link(text, href) {
        const a = node('a',text);
        a.href = href;
        return a;
    }
    async function spots(autoOpen = true) {
        const {q,status:filter} = $('reviewSearch').elements;
        const data = await req('/spots?'+new URLSearchParams({q:q.value.trim(),status:filter.value,offset}));
        $('reviewResultsSummary').textContent = '待处理 '+data.pending_count+' 个钓点';
        $('reviewSpots').replaceChildren(...data.items.map(s => {
            const b = button(s.name,()=>edit(s.id));
            b.classList.add('review-queue-item');
            b.dataset.spot = s.id;
            b.append(node('small',[s.region,names[s.status]||s.status,s.feedback?s.feedback+' 条反馈':''].filter(Boolean).join(' · ')));
            b.setAttribute('aria-pressed',String(s.id===activeId));
            return b;
        }));
        $('reviewPrev').disabled = !offset;
        $('reviewNext').disabled = !data.has_more;
        if (!data.items.length) {
            $('reviewSpots').append(node('p','当前没有符合条件的钓点。'));
            if (autoOpen) $('positionEditor').replaceChildren();
        } else if (autoOpen) await edit(data.items.some(s=>s.id===activeId)?activeId:data.items[0].id);
    }
    function localDate(value) {
        const date = value?new Date(value):new Date(Date.now()+90*86400000);
        return new Date(date.getTime()-date.getTimezoneOffset()*60000).toISOString().slice(0,16);
    }
    async function edit(id) {
        activeId = Number(id);
        const d = await req('/spots/'+id);
        const box = $('positionEditor');
        document.querySelectorAll('[data-spot]').forEach(b=>b.setAttribute('aria-pressed',String(Number(b.dataset.spot)===activeId)));
        box.replaceChildren(node('h2',d.name));
        const permit = d.public_position;
        const activePermit = permit && new Date(permit.expires_at)>new Date();
        box.append(node('p',[
            names[d.publish_status]||d.publish_status,names[d.fishing_status]||d.fishing_status,
            activePermit?(permit.accuracy==='point'?'实际钓位已授权':'区域位置已授权'):'地图位置未公开'
        ].join(' · ')),summary(d));
        const images = (d.image_url||'').split(',').filter(url=>/^\/media\/spots\/[a-f0-9]{32}$/.test(url));
        if (images.length) {
            const gallery = node('div');
            gallery.className='review-gallery';
            for (const url of images) {
                const img=node('img');
                img.src=url; img.alt='钓点提交图片'; img.loading='lazy';
                gallery.append(img);
            }
            box.append(gallery);
        }
        if (d.feedback.length) {
            const section = node('section');
            section.className = 'card card-body';
            section.append(node('h3','待处理反馈与修改'));
            for (const r of d.feedback) {
                const row = node('article');
                row.append(node('p',r.reason));
                if (r.proposal) row.append(summary(r.proposal,true),node('p','接受修改后，地图位置需要重新核对。'));
                for (const accepted of [true,false]) {
                    row.append(button(accepted?(r.proposal?'接受修改':'标记已核查'):'不采纳',async()=>{
                        await apiFetch('/api/spot-catalog/corrections/'+r.id+'?accepted='+accepted,{method:'POST'});
                        status('反馈已处理');
                        await spots(false); await edit(id);
                    }));
                }
                section.append(row);
            }
            box.append(section);
        }
        if (d.publish_status==='archived') {
            box.append(node('p','该钓点已经归档。'));
            return;
        }
        const form = node('form');
        form.noValidate = true;
        form.className='card card-body review-decision';
        const quick = $('reviewWorkspace').dataset.quickPublish === '1';
        const isCatalog = d.catalog_key && !d.is_sea;
        const catalog = d.catalog_data || {};
        form.append(node('h3','审核决定'));
        if (d.publication_errors.length) form.append(node('p','需要核对：'+d.publication_errors.join('；')));
        if (d.is_sea || isCatalog) {
            field(form,'rights','确认已核对资料公开授权',{type:'checkbox',value:isCatalog&&catalog.rights_cleared});
        }
        if (isCatalog) {
            field(form,'rights_notes','使用授权说明',{type:'textarea',value:catalog.rights_notes,maxLength:2000});
            field(form,'access_evidence','开放/进入条件依据',{type:'textarea',value:catalog.access_evidence,maxLength:2000});
        }
        const identity = d.verifications.filter(v=>v.subject==='identity').at(-1);
        const identityNeeded = d.is_sea && identity?.result!=='verified';
        const mode = field(form,'map_mode','地图展示方式',{choices:[
            ['hidden','仅公开钓点资料（地图不显示坐标）'],...(activePermit&&d.publish_status==='published'?[['keep','保留已有地图授权']]:[]),
            ['area_reference','公开区域参考位置'],['point','公开实际作钓点（可导航）']
        ],value:activePermit&&d.publish_status==='published'?'keep':'hidden'});
        const position = node('div');
        position.className='sea-fields';
        const areaReference = catalog.intake_area_reference;
        const coords = permit || d.private_position || areaReference || d;
        const trustedCoords = !!(permit || d.private_position || areaReference || d.coordinate_crs==='WGS84');
        const latitude=field(position,'latitude','纬度（WGS84）',{type:'number',value:trustedCoords?coords.latitude:''});
        const longitude=field(position,'longitude','经度（WGS84）',{type:'number',value:trustedCoords?coords.longitude:''});
        const isAreaReference=coords.accuracy==='area_reference'||coords===areaReference||
            (coords===d&&catalog.coordinate_accuracy==='area_reference');
        field(position,'expires_at',quick?'授权截止时间（留空默认十年）':'授权截止时间',{type:'datetime-local',value:quick&&!activePermit?'':localDate(activePermit?permit.expires_at:null)});
        const access = field(position,'fishing_status','实际作钓点准入',{choices:[
            ['','请选择已核实的准入结论'],['confirmed_fishing','可作钓'],['conditional_fishing','有条件开放']
        ],value:['confirmed_fishing','conditional_fishing'].includes(d.fishing_status)?d.fishing_status:''});
        if (quick && !permit && trustedCoords && latitude.value && longitude.value && !['restricted','prohibited'].includes(d.fishing_status)) {
            mode.value = isAreaReference ? 'area_reference' : 'point';
        }
        form.append(position);
        const evidence = node('section');
        evidence.className='review-evidence';
        evidence.append(node('p','使用可靠来源确认地点身份、公开坐标或作钓准入。'));
        const validSources = d.sources.filter(s=>Object.hasOwn(kinds,s.kind));
        const catalogSources = (catalog.sources||[]).filter(s=>Object.hasOwn(kinds,s.source_type));
        const source = field(evidence,'source_id','核验来源',{choices:[
            ['',quick?'管理员审核确认（自动记录）':'请选择来源'],...validSources.map(s=>[s.id,s.title+' · '+kinds[s.kind]]),
            ...catalogSources.map((s,i)=>['catalog:'+i,s.title+' · 已导入来源']),['new','添加来源']
        ],value:validSources.some(s=>s.id===coords.source_id)?coords.source_id:validSources.length?validSources[0].id:catalogSources.length?'catalog:0':quick?'':'new'});
        const sourceLink=node('a','查看来源网页');
        sourceLink.target='_blank';
        sourceLink.rel='noopener noreferrer';
        evidence.append(sourceLink);
        const newSource = node('div');
        newSource.className='sea-fields';
        field(newSource,'kind','来源类别',{choices:Object.entries(kinds),value:'official'});
        field(newSource,'title','来源名称',{maxLength:100});
        field(newSource,'url','公开来源网址',{type:'url'});
        evidence.append(newSource);
        form.append(evidence);
        const reason = field(form,'reason','审核说明（退回时必填）',{type:'textarea',maxLength:500});
        function sync() {
            const grant = ['point','area_reference'].includes(mode.value);
            position.hidden = !grant;
            access.parentElement.hidden = mode.value!=='point';
            evidence.hidden = !grant && !identityNeeded;
            newSource.hidden = source.value!=='new';
            const selected=source.value.startsWith('catalog:')?catalogSources[Number(source.value.split(':')[1])]:validSources.find(s=>String(s.id)===source.value);
            sourceLink.hidden=true;
            try {
                const url=new URL(selected?.url);
                if (['http:','https:'].includes(url.protocol)&&!url.username&&!url.password){
                    sourceLink.href=url.href;sourceLink.hidden=false;
                }
            } catch (_) {}
        }
        mode.onchange = ()=>{
            if (mode.value==='point'&&isAreaReference&&Number(latitude.value)===Number(coords.latitude)&&Number(longitude.value)===Number(coords.longitude)) {
                latitude.value='';longitude.value='';
            }
            sync();
        };
        source.onchange = sync;
        sync();
        const actions = node('div');
        actions.className='catalog-actions review-actions';
        const approve = node('button',d.publish_status==='published'?'保存公开设置':quick?'快速审核并公开':'通过并公开');
        approve.className='btn btn-primary';
        approve.disabled=!!d.feedback.length;
        actions.append(approve,button(d.publish_status==='published'?'撤下公开':'退回修改',async()=>{
            if (!reason.value.trim()) { reason.focus(); throw Error('请填写退回原因'); }
            if (d.publish_status==='published'&&!confirm('确认撤下此钓点的公开展示？')) return;
            const result=await req('/spots/'+id+'/decision','PUT',{version:d.version,action:'return',reason:reason.value.trim()});
            await afterDecision(result);
        }));
        form.append(actions);
        form.onsubmit = event => {
            event.preventDefault();
            run(async()=>{
                const value = name=>form.elements[name].value.trim();
                const payload = {version:d.version,action:'publish',reason:value('reason'),rights_reviewed:!!form.elements.rights?.checked,
                    map_mode:position.hidden?mode.value:'grant'};
                if (isCatalog) Object.assign(payload,{rights_notes:value('rights_notes'),access_evidence:value('access_evidence')});
                if (!evidence.hidden) {
                    if (!quick && !source.value) throw Error('请选择可靠的核验来源');
                    if (source.value==='new') payload.source={kind:value('kind'),title:value('title'),url:value('url')};
                    else if (source.value.startsWith('catalog:')) {
                        const selected=catalogSources[Number(source.value.split(':')[1])];
                        payload.source={kind:selected.source_type,title:selected.title.slice(0,100),url:selected.url};
                    }
                    else if (source.value) payload.source_id=Number(source.value);
                }
                if (!position.hidden) {
                    if (!value('latitude')||!value('longitude')||(!quick&&!value('expires_at'))) throw Error('请填写公开坐标及授权截止时间');
                    payload.position={accuracy:mode.value,latitude:value('latitude'),longitude:value('longitude')};
                    if (value('expires_at')) payload.position.expires_at = new Date(value('expires_at')).toISOString();
                    if (mode.value==='point') {
                        if (!access.value) throw Error('请选择已核实的作钓准入结论');
                        payload.fishing_status=access.value;
                    }
                }
                approve.disabled=true;
                try { await afterDecision(await req('/spots/'+id+'/decision','PUT',payload)); }
                finally { approve.disabled=!!d.feedback.length; }
            });
        };
        box.append(form);
        const advanced = node('details');
        advanced.append(node('summary','来源记录与资料修订'));
        for (const s of d.sources) {
            const p = node('p',s.title+' · '+s.kind+' · '+s.url);
            advanced.append(p);
        }
        for (const s of catalogSources) {
            const p=node('p',s.title+' · '+s.organization+' · '+s.url);
            advanced.append(p);
        }
        for (const v of d.verifications) advanced.append(node('p',v.subject+' · '+v.result+' · '+v.notes));
        if (d.catalog_key&&!d.is_sea) advanced.append(link('修订导入资料 →','/admin/spot-catalog?spot='+id));
        if (d.is_sea) advanced.append(link('编辑海钓档案 →','/admin/sea?spot='+id));
        advanced.append(button('归档钓点',async()=>{
            if (!reason.value.trim()) { reason.focus(); throw Error('请在审核说明中填写归档原因'); }
            if (!confirm('确认归档此钓点并撤下公开展示？')) return;
            await afterDecision(await req('/spots/'+id+'/decision','PUT',{version:d.version,action:'archive',reason:reason.value.trim()}));
        }));
        box.append(advanced);
    }
    async function afterDecision(result) {
        status(result.message);
        activeId=null;
        offset=0;
        await spots();
    }
    async function media() {
        const kind=$('mediaKind').value,data=await req('/media?'+new URLSearchParams({kind,offset:mediaOffset}));
        $('reviewMedia').replaceChildren(...data.items.map(item=>{
            const card=node('article'),img=node('img');
            img.src=item.url;img.alt='待审核图片';img.style.cssText='max-width:180px;max-height:140px;object-fit:contain';
            card.append(img,node('p',item.approved?'已审核':'待审核'),button(item.approved?'撤下图片':'核准图片',async()=>{
                await apiFetch('/api/media/'+item.key+'/review?approved='+(!item.approved),{method:'PUT'});await media();
            }));
            return card;
        }));
        if(!data.items.length)$('reviewMedia').append(node('p','暂无已授权图片'));
        $('mediaPrev').disabled=!mediaOffset;$('mediaNext').disabled=!data.has_more;
    }
    $('reviewSearch').onsubmit=e=>{e.preventDefault();run(async()=>{offset=0;activeId=null;await spots();});};
    $('reviewSearch').elements.status.onchange=()=>run(async()=>{offset=0;activeId=null;await spots();});
    $('reviewPrev').onclick=()=>run(async()=>{offset=Math.max(0,offset-24);await spots();});
    $('reviewNext').onclick=()=>run(async()=>{offset+=24;await spots();});
    $('mediaLoad').onclick=()=>run(async()=>{mediaOffset=0;await media();});
    $('mediaPrev').onclick=()=>run(async()=>{mediaOffset=Math.max(0,mediaOffset-24);await media();});
    $('mediaNext').onclick=()=>run(async()=>{mediaOffset+=24;await media();});
    $('mediaKind').onchange=()=>run(async()=>{mediaOffset=0;await media();});
    run(async()=>{
        const me=await apiFetch('/api/auth/me');
        if(!me.is_admin)throw Error('需要管理员权限');
        $('reviewWorkspace').hidden=false;status('请选择钓点，核对资料后直接提交审核决定。');
        const id=new URLSearchParams(location.search).get('spot');
        if(id&&/^\d+$/.test(id)){await spots(false);await edit(id);}else await spots();
        const metrics=await req('/weather');
        $('weatherHealth').textContent=metrics.sample_count?'最近 '+metrics.sample_count+' 次请求，95% 请求在 '+metrics.p95_seconds+' 秒内返回。':'服务重启后尚无天气请求。';
    });
})();
