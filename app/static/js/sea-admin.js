(() => {
  'use strict';

  const $ = id => document.getElementById(id);
  const root = '/api/admin/sea/';
  const modules = {
    imports: '数据导入',
    spots: '海钓钓点',
    areas: '海域',
    regions: '地区与海岛',
    species: '鱼种',
    operators: '船长',
    boats: '船舶',
    services: '船钓服务',
    sources: '资料来源',
    reviews: '钓点审核'
  };
  const statusNames = {
    preview: '已预览',
    invalid: '校验失败',
    applied: '已入库',
    rolled_back: '已回退',
    draft: '未公开',
    outdated: '待复核',
    pending_review: '待审核',
    verified: '已核验',
    published: '已公开',
    archived: '已归档'
  };
  const roleNames = {
    region: '地理区域',
    island: '海岛',
    port: '渔港',
    marine_ranch: '海洋牧场',
    aquaculture: '养殖区',
    fishing_spot: '作钓点',
    boarding_site: '登船位置'
  };
  const kinds = {
    official: '官方',
    operator: '经营者',
    community: '钓友记录',
    unverified: '未核实线索',
    open_data: '开放数据'
  };
  const subjects = {
    identity: '地点身份',
    access: '准入',
    position: '坐标',
    environment: '水体环境',
    boarding: '登船'
  };
  const labels = {
    approved:'通过公开审核', evidence:'核验或授权依据（仅后台）', expires_at:'核验截止时间', photo_key:'已审核图片编号',
    channel:'联系方式', value:'业务号码或微信', grantor:'授权人或主体', service_id:'授权服务（留空仅在船长详情展示）',
    starts_at:'授权开始时间', ends_at:'授权截止时间', comment_id:'社区评论编号', reviewed_content:'核对的评论原文',
    amount:'金额',currency:'币种',unit:'计价单位',starts_on:'开始日期',ends_on:'截止日期',
    name: '名称',
    code: '代码',
    kind: '类型',
    parent_id: '上级地区',
    region_id: '所属地区',
    province: '省份',
    city: '城市',
    district: '区县',
    area_ids: '关联海域',
    area_id: '所属海域',
    island_id: '所属海岛',
    operator_id: '船长或经营主体',
    boat_id: '关联船舶',
    spot_ids: '关联钓点',
    spot_id: '关联钓点',
    species_id: '标准鱼种',
    source_id: '资料来源',
    role: '地点角色',
    description: '介绍',
    introduction: '从业介绍',
    operating_status: '经营状态',
    verification_status: '核验状态',
    boat_type: '船舶类型',
    passenger_capacity: '核载人数',
    horsepower: '主机马力',
    length_m: '船长（米）',
    width_m: '船宽（米）',
    registration_notes: '登记资料（内部）',
    safety_equipment: '救生设备',
    communications: '通信设备',
    fish_finder: '鱼探设备',
    other_equipment: '其他设备',
    active: '启用',
    passengers: '出海人数',
    duration_minutes: '时长（分钟）',
    included: '包含项目',
    excluded: '不含项目',
    booking_notes: '预约说明',
    category: '分类',
    common_methods: '常见钓法',
    common_baits: '常见饵料',
    image_url: '图片地址',
    region_scope: '地区代码或 global',
    source: '资料依据',
    url: '来源链接',
    title: '来源名称',
    published_on: '来源日期',
    notes: '说明',
    subject: '核验项',
    result: '核验结论',
    status: '审核决定',
    reason: '审核或修订依据',
    rights_reviewed: '已复核公开授权和展示内容',
    terrain: '地形',
    depth_min_m: '最低水深（米）',
    depth_max_m: '最高水深（米）',
    techniques: '推荐钓法',
    equipment: '推荐装备',
    seabed: '底质',
    current_notes: '水流',
    tide_conditions: '潮汐',
    precautions: '注意事项',
    history_notes: '历史记录',
    water_environment: '水体环境',
    months: '月份（逗号分隔）',
    species_ids: '标准鱼种（逗号分隔）',
    methods: '作钓方式',
    types: '钓点类型'
  };
  const options = {
    role: roleNames,
    water_environment: {
      freshwater: '淡水',
      saltwater: '海水',
      brackish: '咸淡水'
    },
    operating_status: {
      unknown: '未知',
      active: '营业',
      closed: '关闭'
    },
    verification_status: {
      pending: '待审',
      unverified: '未核实',
      historical: '历史'
    },
    subject: subjects,
    result: {
      pending: '待审',
      verified: '已核验',
      unverified: '未核实',
      historical: '历史',
      restricted: '限制',
      closed: '关闭'
    },
    status: {
      pending_review: '退回待审',
      verified: '核验通过',
      published: '公开展示',
      archived: '归档'
    },
    methods: {
      boat: '船钓',
      shore: '岸钓',
      rock: '矶钓',
      raft: '筏钓',
      lure: '路亚',
      jigging: '铁板',
      bottom: '船底钓'
    },
    types: {
      nearshore_reef: '近海礁石',
      deep_reef: '深水礁石',
      wreck: '沉船',
      artificial_reef: '人工鱼礁',
      aquaculture: '养殖区',
      trench: '海沟',
      breakwater: '防波堤',
      estuary: '河口',
      island_coast: '海岛岸线',
      sand: '沙底'
    }
  };
  const catalog = {
    areas: 'name code parent_id',
    regions: 'name code kind parent_id province city district area_ids',
    species: 'name category description common_methods common_baits image_url',
    operators: 'name region_id introduction operating_status verification_status',
    boats: 'name operator_id boat_type length_m width_m horsepower passenger_capacity registration_notes safety_equipment communications fish_finder other_equipment active',
    services: 'name boat_id region_id duration_minutes passengers included excluded booking_notes active spot_ids',
    sources: 'spot_id kind title url published_on notes'
  };
  const spotFields = 'name province city district role area_id region_id island_id water_environment methods types months species_ids depth_min_m depth_max_m terrain seabed current_notes tide_conditions techniques equipment precautions history_notes';
  const numLists = new Set(['spot_ids', 'species_ids', 'area_ids', 'months']);
  let module = 'imports',
    offset = 0,
    batchOffset = 0,
    chosen = null,
    columns = null,
    busy = false;
  function node(tag, txt, cls) {
    const n = document.createElement(tag);
    if (txt !== undefined) n.textContent = txt;
    if (cls) n.className = cls;
    return n;
  }
  function notice(msg, error = false) {
    $('notice').textContent = msg;
    $('notice').setAttribute('role', error ? 'alert' : 'status');
    if (error) $('notice').focus();
  }
  async function act(fn) {
    if (busy) return;
    busy = true;
    $('workspace').inert = true;
    try {
      await fn();
    } catch (e) {
      notice(e.message, true);
    } finally {
      busy = false;
      $('workspace').inert = false;
    }
  }
  function button(txt, fn, primary = false) {
    const b = node('button', txt, 'btn ' + (primary ? 'btn-primary' : 'btn-secondary'));
    b.type = 'button';
    b.onclick = () => act(fn);
    return b;
  }
  function row(parent, txt, ...actions) {
    const r = node('div', undefined, 'sea-row');
    r.append(node('span', txt), ...actions);
    parent.append(r);
  }
  function select(values, empty = true) {
    const s = node('select', undefined, 'form-select');
    if (empty) s.add(new Option('请选择', ''));
    for (const [k, v] of Object.entries(values)) s.add(new Option(v, k));
    return s;
  }
  function req(path, method = 'GET', data) {
    return apiFetch(path.startsWith('/') ? path : root + path, {
      method,
      ...(data ? {
        headers: {
          'Content-Type': 'application/json'
        },
        body: JSON.stringify(data)
      } : {})
    });
  }
  function upload(path, file, map) {
    const body = new FormData();
    body.set('file', file);
    if (map) body.set('mapping', JSON.stringify(map));
    return apiFetch(root + 'imports/' + path, {
      method: 'POST',
      body
    });
  }
  function clearPreview() {
    chosen = null;
    $('apply').disabled = true;
    $('result').replaceChildren();
  }
  function show(batch) {
    chosen = batch;
    $('apply').disabled = batch.status !== 'preview';
    const out = $('result');
    out.replaceChildren(node('h3', '预览结果'), node('p', batch.total + ' 行 · 可入库 ' + batch.ready + ' · 错误 ' + batch.invalid + ' · 已入库 ' + batch.applied));
    if (batch.errors.length) {
      out.append(button('下载失败行', async () => {
        const r = await fetch(root + 'imports/' + batch.id + '/errors.csv', {
          headers: {
            Authorization: 'Bearer ' + localStorage.getItem('token')
          },
          cache: 'no-store'
        });
        if (!r.ok) throw Error('错误文件下载失败');
        const url = URL.createObjectURL(await r.blob());
        const a = node('a');
        a.href = url;
        a.download = '海钓导入失败行.csv';
        a.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      }));
      batch.errors.forEach(e => row(out, '第 ' + e.line + ' 行 · ' + e.name + ' · ' + e.error));
      notice('请按行号修正文件，重新上传。', true);
    }
    const d = node('details');
    d.append(node('summary', '查看逐行预览'));
    batch.rows.forEach(v => row(d, '第 ' + v.line + ' 行 · ' + v.name + ' · ' + roleNames[v.role] + ' · ' + {
      unverified: '无坐标',
      point: '私有精确点',
      area_reference: '区域参考'
    }[v.accuracy]));
    out.append(d);
  }
  async function history() {
    const items = await req('imports?offset=' + batchOffset);
    $('history').replaceChildren();
    if (!items.length) $('history').append(node('p', '暂无批次'));
    for (const b of items) {
      const actions = [button('查看', async () => show(await req('imports/' + b.id)))];
      if (b.status === 'applied') actions.push(button('检查回退', async () => {
        const path = 'imports/' + b.id + '/rollback';
        const check = await req(path, 'POST');
        if (check.conflicts.length) {
          notice('整批保留，已编辑或被引用的地点编号 ' + check.conflicts.join('、'), true);
          return;
        }
        if (await AnglrConfirm({
          title: '归档本批候选',
          body: '本批 ' + check.count + ' 个地点将归档。',
          okText: '确认归档',
          danger: true
        })) {
          await req(path + '?dry_run=false', 'POST');
          clearPreview();
          await history();
          notice('批次已回退');
        }
      }));
      row($('history'), b.filename + ' · ' + statusNames[b.status] + ' · ' + b.total + ' 行', ...actions);
    }
    $('history-prev').disabled = batchOffset === 0;
    $('history-next').disabled = items.length < 30;
  }
  $('history-prev').onclick = () => act(async () => {
    batchOffset -= 30;
    await history();
  });
  $('history-next').onclick = () => act(async () => {
    batchOffset += 30;
    await history();
  });
  $('sheet').onchange = () => act(async () => {
    clearPreview();
    $('mapping-box').hidden = true;
    $('preview').disabled = true;
    const f = $('sheet').files[0];
    if (!f) return;
    columns = await upload('columns', f);
    $('mapping').replaceChildren();
    for (const h of columns.headers) {
      const l = node('label', h),
        s = select(columns.fields);
      s.options[0].text = '忽略此列';
      s.value = columns.mapping[h] || '';
      s.dataset.header = h;
      s.onchange = clearPreview;
      l.append(s);
      $('mapping').append(l);
    }
    $('mapping-box').hidden = false;
    $('preview').disabled = false;
    notice('已读取 ' + columns.count + ' 行，可以预览');
  });
  $('preview').onclick = () => act(async () => {
    clearPreview();
    const pairs = [...$('mapping').querySelectorAll('select')].filter(s => s.value).map(s => [s.dataset.header, s.value]);
    show(await upload('preview', $('sheet').files[0], Object.fromEntries(pairs)));
    await history();
  });
  $('apply').onclick = () => act(async () => {
    const b = await req('imports/' + chosen.id + '/apply', 'POST', {
      preview_hash: chosen.preview_hash
    });
    show(b);
    await history();
    notice(b.applied + ' 行已进入审核队列');
  });
  function relationControl(input, key, label) {
    const kinds={area_id:'areas',area_ids:'areas',region_id:'regions',parent_id:'regions',island_id:'islands',operator_id:'operators',boat_id:'boats',service_id:'services',spot_id:'spots',spot_ids:'spots',species_id:'species',species_ids:'species',source_id:'sources'};
    const kind=kinds[key];if(!kind)return;
    const multiple=key.endsWith('_ids'),picked=new Map(String(input.value||'').split(',').filter(Boolean).map(v=>[v,'编号 '+v]));
    input.type='hidden';input.required=false;
    const search=node('input',undefined,'form-control'),choices=node('div'),summary=node('div');search.type='search';search.placeholder='按名称搜索';search.setAttribute('aria-label',labels[key]||key);
    let seq=0,timer;const sync=()=>{input.value=[...picked.keys()].join(',');summary.replaceChildren(...[...picked].map(([id,name])=>button(name+' ×',async()=>{picked.delete(id);sync();})));};
    search.oninput=()=>{clearTimeout(timer);const own=++seq;timer=setTimeout(async()=>{try{const rows=await req('/api/admin/review/options?'+new URLSearchParams({kind,q:search.value}));if(own!==seq)return;choices.replaceChildren(...rows.map(r=>button(r.name,async()=>{if(!multiple)picked.clear();picked.set(String(r.id),r.name);sync();choices.replaceChildren();search.value='';})));if(!rows.length)choices.append(node('p','没有匹配资料'));}catch(e){choices.textContent=e.message;}},250);};
    search.onfocus=()=>{if(!search.value)search.oninput();};label.append(summary,search,choices);sync();
    if(picked.size)req('/api/admin/review/options?'+new URLSearchParams({kind,ids:[...picked.keys()].join(',')})).then(rows=>{for(const row of rows)picked.set(String(row.id),row.name);sync();}).catch(()=>{});
  }
  function form(title, keys, initial, required, submit, choices = {}) {
    const f = node('form');
    f.append(node('h3', title));
    const grid = node('div', undefined, 'sea-fields'),
      controls = {};
    f.append(grid);
    for (const k of keys.split(' ')) {
      const vals = choices[k] || options[k];
      let input;
      if (vals) {
        input = select(vals);
        if (k === 'methods' || k === 'types') {
          input.multiple = true;
          input.remove(0);
          for (const opt of input.options) opt.selected = (initial[k] || []).includes(opt.value);
        } else input.value = initial[k] || '';
      } else {
        input = node('input', undefined, 'form-control');
        input.type = ['active', 'approved','rights_reviewed'].includes(k) ? 'checkbox' : k === 'url' ? 'url' : ['expires_at','starts_at','ends_at'].includes(k) ? 'datetime-local' : ['published_on','starts_on','ends_on'].includes(k) ? 'date' : /_id$|^passengers$|passenger_capacity|_minutes|_m$|horsepower/.test(k) ? 'number' : 'text';
        if (input.type === 'checkbox') input.checked = !!initial[k];else {
          input.value = initial[k] ?? '';
          if (input.type === 'number') {
            input.min = '0';
            input.step = 'any';
          }
        }
      }
      const label = node('label', labels[k] || k);
      input.name = k;
      input.required = required.includes(k);
      label.append(input);
      grid.append(label);
      relationControl(input,k,label);
      controls[k] = input;
    }
    const save = node('button', '保存', 'btn btn-primary');
    save.type = 'submit';
    f.append(save);
    f.onsubmit = e => {
      e.preventDefault();
      act(async () => {
        const data = {};
        for (const [k, i] of Object.entries(controls)) {
          if (i.multiple) data[k] = [...i.selectedOptions].map(opt => opt.value);else if (i.type === 'checkbox') data[k] = i.checked;else if (numLists.has(k)) data[k] = i.value.trim() ? i.value.split(/[,，、]/).map(v => Number(v.trim())) : [];else if (/_id$/.test(k) && i.value !== '') data[k] = Number(i.value);else if (i.value !== '') data[k] = i.type === 'datetime-local' ? new Date(i.value).toISOString() : i.type === 'number' ? Number(i.value) : i.value.trim();
        }
        for(const key of required)if(data[key]===undefined||data[key]===''||(Array.isArray(data[key])&&!data[key].length))throw Error('请填写'+(labels[key]||key));
        await submit(data);
      });
    };
    return f;
  }
  function editPanel(...children) {
    $('editor').replaceChildren(...children);
    $('editor').scrollIntoView({
      block: 'start'
    });
  }
  function resourcePath() {
    return module === 'species' ? '/api/species' : module;
  }
  function editResource(initial = {}) {
    const id = initial.id;
    const choice = module === 'regions' ? {
      kind: {
        administrative: '行政地区',
        coastal: '沿岸片区',
        island: '海岛'
      }
    } : module === 'sources' ? {
      kind: kinds
    } : {};
    const required = {
      areas: ['name', 'code'],
      regions: ['name', 'code', 'kind'],
      boats: ['name', 'operator_id'],
      services: ['name', 'boat_id'],
      sources: ['spot_id', 'kind', 'title', 'url']
    }[module] || ['name'];
    editPanel(form((id ? '修改' : '新增') + modules[module], catalog[module], initial, required, async data => {
      let path = resourcePath() + (id ? '/' + id : '');
      if (module === 'sources') {
        path = 'spots/' + data.spot_id + '/sources';
        delete data.spot_id;
      }
      await req(path, id ? 'PUT' : 'POST', data);
      await load();
      notice('已保存');
    }, choice));
  }
  function spotForm(d) {
    const init = d ? {
      ...d,
      ...d.profile
    } : {};
    const keys = spotFields + (d ? ' description reason' : '');
    return form(d ? '修改地点' : '新增候选地点', keys, init, d ? ['name', 'role', 'reason'] : ['name', 'role'], async data => {
      const profile = {};
      for (const key of spotFields.split(' ').slice(4)) {
        if (data[key] !== undefined) {
          profile[key] = data[key];
          delete data[key];
        }
      }
      if (d) data.version = d.version;
      data.profile = profile;
      const out = await req(d ? 'spots/' + d.id + '/dossier' : 'spots', d ? 'PUT' : 'POST', data);
      await load();
      await openSpot(d ? d.id : out.spot_id);
      notice('已保存至待审核队列');
    });
  }
  async function publication(kind,id) {
    const path='fleet/'+kind+'/'+id+'/review';
    const state=await req(path);
    const facts=node('dl');
    for(const [key,value] of Object.entries(state.resource)) {
      if(value!==null && value!=='') facts.append(node('dt',labels[key]||key),node('dd',String(value)));
    }
    const review=state.review;
    const status=review?'上次决定 · '+(review.approved?'通过':'撤回')+' · 有效至 '+review.expires_at:'尚未核验';
    const keys='approved evidence expires_at'+(kind==='operators'?' photo_key':'');
    const panel=form('公开审核',keys,{},['evidence','expires_at'],async data=>{
      data.version=state.version;
      await req(path,'POST',data);await load();notice('已保存审核决定');
    });
    const sections=[node('h3',state.resource.name||'报价资料'),facts,node('p',status),panel];
    if(kind==='operators'){
      const input=node('input');input.type='file';input.accept='image/jpeg,image/png,image/webp';
      const media=node('div');
      media.append(node('h4','船长介绍图片'),input,button('登记已获授权的图片',async()=>{
        if(!input.files.length)throw Error('请选择图片');
        const file=new FormData();file.set('image',input.files[0]);file.set('consent','true');
        const result=await apiFetch(root+'fleet/photo',{method:'POST',body:file});
        const key=result.url.split('/').pop();
        const preview=node('img');preview.alt='待审核介绍图';preview.style.maxWidth='16rem';
        const response=await fetch(result.url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});
        if(!response.ok)throw Error('无法预览待审核图片');
        const blob=URL.createObjectURL(await response.blob());
        preview.onload=()=>URL.revokeObjectURL(blob);preview.src=blob;
        media.append(preview,button('核准该图片',async()=>{
          await req('/api/media/'+key+'/review?approved=true','PUT');
          panel.elements.namedItem('photo_key').value=key;notice('图片已核准，保存主体审核后展示');
        }));
      }));
      sections.push(media);
      const path='fleet/operators/'+id+'/contacts';
      const list=node('ul');
      for(const c of await req(path)){
        row(list,(c.channel==='phone'?'电话':'微信')+' · '+c.value+' · '+(c.service_id?'服务 #'+c.service_id:'主体详情')+' · '+(c.revoked_at?'已撤回':c.ends_at),
          ...(c.revoked_at?[]:[button('撤回授权',async()=>{await req('fleet/contacts/'+c.id,'DELETE');await publication(kind,id);})]));
      }
      sections.push(list,form('登记联系方式授权','channel value grantor evidence service_id starts_at ends_at',{},
        ['channel','value','grantor','evidence','starts_at','ends_at'],async data=>{
          await req(path,'POST',data);await publication(kind,id);
        },{channel:{phone:'业务电话',wechat:'业务微信'}}));
      sections.push(form('关联社区反馈','comment_id reviewed_content active',{},['comment_id','reviewed_content'],async data=>{
        await req('fleet/operators/'+id+'/feedback','POST',data);await publication(kind,id);
      }));
    }
    if(kind==='services'){
      const list=node('ul');
      for(const r of await req('services/'+id+'/rates'))row(list,(r.kind==='shared'?'拼船':'包船')+' · '+r.amount+' '+r.currency+' · '+r.starts_on+' 至 '+r.ends_on,button('审核报价',()=>publication('rates',r.id)));
      sections.push(list,form('新增报价','kind amount currency unit starts_on ends_on source',{currency:'CNY'},
        ['kind','amount','currency','unit','starts_on','ends_on','source'],async data=>{
          await req('services/'+id+'/rates','POST',data);await publication(kind,id);
        },{kind:{shared:'拼船',whole_boat:'包船'},unit:{person:'每人',boat:'每船',person_day:'每人每天',boat_day:'每船每天'}}));
    }
    editPanel(...sections);
  }

  async function openSpot(id) {
    const d = await req('spots/' + id + '/dossier'),
      head = node('h3', d.name + ' · ' + statusNames[d.status]);
    const evidence = node('div');
    for (const s of d.sources) row(evidence, '来源 #' + s.id + ' · ' + s.title + ' · ' + s.url);
    for (const v of d.verifications) row(evidence, subjects[v.subject] + ' · ' + options.result[v.result] + ' · ' + v.notes);
    if (d.area_reference) row(evidence, '区域参考 · ' + d.area_reference.evidence);
    const addSource = button('添加来源', async () => editPanel(form('添加来源', 'kind title url published_on notes', {}, ['kind', 'title', 'url'], async payload => {
      await req('spots/' + id + '/sources', 'POST', payload);
      await openSpot(id);
    }, {
      kind: kinds
    })));
    const verify = form('记录核验', 'source_id subject result notes', {}, ['source_id', 'subject', 'result', 'notes'], async payload => {
      await req('spots/' + id + '/verifications', 'POST', payload);
      await openSpot(id);
      notice('核验已记录');
    });
    const link=node('a','前往此钓点审核 →');link.href='/admin/review?spot='+id;
    const advanced=node('details');advanced.append(node('summary','来源与专项核验'),evidence,addSource,verify);
    editPanel(head, link, ...(d.status === 'archived' ? [evidence] : [button('编辑地点', async () => editPanel(spotForm(d))), advanced]));
  }
  let filter = '';
  async function load() {
    $('import-panel').hidden = module !== 'imports';
    $('resource-panel').hidden = module === 'imports';
    if (module === 'imports') {
      await history();
      return;
    }
    const isSpot = module === 'spots' || module === 'reviews';
    const endpoint = isSpot ? 'spots' : resourcePath();
    $('resource-title').textContent = modules[module];
    $('tools').replaceChildren();
    $('list').replaceChildren();
    $('editor').replaceChildren();
    $('pages').replaceChildren();
    if (isSpot) {
      const l = node('label', '资料状态'),
        s = select({
          draft: '未公开',
          pending_review: '待审核',
          verified: '已核验',
          published: '已公开',
          outdated: '待复核',
          archived: '已归档'
        });
      s.options[0].text = '全部';
      s.value = filter;
      s.onchange = () => act(async () => {
        filter = s.value;
        offset = 0;
        await load();
      });
      l.append(s);
      $('tools').append(l);
    }
    if (module !== 'reviews') $('tools').append(button('新增' + modules[module], async () => isSpot ? editPanel(spotForm()) : editResource(), true));
    if (module === 'species') $('tools').append(button('添加地区别名', async () => editPanel(form('鱼种别名', 'species_id name region_scope source', {
      region_scope: 'global'
    }, ['species_id', 'name', 'region_scope', 'source'], async data => {
      await req('species-aliases', 'POST', data);
      await load();
      notice('别名已保存');
    }))));
    const data = await req(endpoint + '?offset=' + offset + (isSpot && filter ? '&status=' + filter : ''));
    const size = module === 'species' ? data.length : 50;
    for (const item of data) {
      const actions = [];
      if (isSpot) {
        actions.push(button('查看与审核', () => openSpot(item.id)));
        if (item.status !== 'archived') {
          const del = button('删除', async () => {
            if (await AnglrConfirm({
              title: '删除钓点',
              body: `确认删除“${item.name}”？删除后将归档并从公开列表及海况列表移除，已有记录会保留。`,
              okText: '确认删除',
              danger: true
            })) {
              await req('/api/spots/' + item.id, 'DELETE');
              await load();
              notice('钓点已删除');
            }
          });
          del.classList.add('text-danger');
          actions.push(del);
        }
      } else if (module !== 'sources') {
        actions.push(button('编辑', async () => {
          let record = item;
          if (module === 'services') record = await req('services/' + item.id);
          if (module === 'regions') record = {
            ...item,
            area_ids: await req('regions/' + item.id + '/areas')
          };
          editResource(record);
        }));
        if (['operators','boats','services'].includes(module)) actions.push(button('审核与公开',()=>publication(module,item.id)));
        if (['operators', 'boats', 'services'].includes(module)) actions.push(button('停用', async () => {
          if (await AnglrConfirm({
            title: '停用' + modules[module],
            body: item.name,
            okText: '停用'
          })) {
            await req(module + '/' + item.id, 'DELETE');
            await load();
            notice('已停用');
          }
        }));
      }
      row($('list'), '#' + item.id + ' ' + (item.name || item.title) + (item.status ? ' · ' + statusNames[item.status] : '') + (item.spot_id ? ' · 钓点 #' + item.spot_id : '') + (item.url ? ' · ' + item.url : ''), ...actions);
    }
    if (!data.length) $('list').append(node('p', '暂无记录'));
    if (module !== 'species') {
      const prev = button('上一页', async () => {
          offset -= size;
          await load();
        }),
        next = button('下一页', async () => {
          offset += size;
          await load();
        });
      prev.disabled = offset === 0;
      next.disabled = data.length < size;
      $('pages').append(prev, next);
    }
  }
  for (const [k, v] of Object.entries(modules)) $('modules').append(button(v, async () => {
    if(k==='reviews'){location.href='/admin/review';return;}
    module = k;
    offset = 0;
    filter = k === 'reviews' ? 'pending_review' : '';
    [...$('modules').children].forEach(b => b.setAttribute('aria-current', b.textContent === v ? 'page' : 'false'));
    await load();
    notice(v);
  }));
  act(async () => {
    await history();
    $('workspace').hidden = false;
    const spotId = new URLSearchParams(location.search).get('spot');
    if (spotId && /^\d+$/.test(spotId)) {
      module='spots';offset=0;filter='';
      await load();
      await openSpot(Number(spotId));
      return;
    }
    $('modules').firstChild.setAttribute('aria-current', 'page');
    notice('请选择文件或管理模块');
  });
})();
