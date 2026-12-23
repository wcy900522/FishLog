(function(){
    'use strict';
    let preview=null,file=null,offset=0,busy=false;
    const el=id=>document.getElementById(id),esc=SpotCatalog.esc;
    const status=text=>el('catalogAdminStatus').textContent=text;
    async function run(action){if(busy)return;busy=true;try{await action();}catch(e){status(e.message);}finally{busy=false;}}
    async function upload(dry){
        const selected=el('catalogFile').files[0];if(!selected)throw new Error('请先选择文件');
        if(!dry && (!preview || file!==selected))throw new Error('请重新预览文件');
        const form=new FormData();form.append('file',selected);
        const data=await apiFetch(`/api/spot-catalog/import?dry_run=${dry}${!dry?'&preview_hash='+encodeURIComponent(preview.preview_hash):''}`,{method:'POST',body:form});
        el('catalogImportResult').textContent=JSON.stringify(data,null,2);preview=dry?data:null;file=selected;
        el('catalogApply').disabled=!dry||!data.valid;
        if(!dry){status(data.valid?'已导入待审核，尚未公开':'校验失败，未导入');await load();}
    }
    function candidateEditor(s){
        const fields=['catalog_key','name','province','city','district','sea_area','coastal_area','parent_id','location_type','latitude','longitude','coordinate_crs','coordinate_source','water_type','description','target_species','best_season','fishing_status','publish_status','verification_level','last_verified_at','catalog_data'];
        const data=Object.fromEntries(Object.entries(s).filter(([k])=>fields.includes(k)));
        const plain=(group,key,label)=>`<label>${label}<input class="form-control" data-field="${group}.${key}" value="${esc((group==='base'?data:data.catalog_data)?.[key]||'')}"></label>`;
        const base=[['name','地点名称'],['province','省份'],['city','城市'],['district','区县'],['description','地点介绍'],['target_species','目标鱼种'],['best_season','适钓季节']];
        const meta=[['address','地址'],['location_description','区域描述'],['fishing_restrictions','限制条件'],['access_description','进入方式'],['fishing_evidence','作钓许可依据'],['access_evidence','准入依据'],['verification_notes','核验备注'],['rights_notes','使用授权说明']];
        return `<input type="hidden" data-candidate value="${esc(JSON.stringify(data))}"><div class="sea-fields">${base.map(v=>plain('base',...v)).join('')}${meta.map(v=>plain('meta',...v)).join('')}</div><label><input type="checkbox" data-field="meta.rights_cleared" ${data.catalog_data?.rights_cleared?'checked':''}>已核对资料使用授权</label><details><summary>原始来源与坐标资料</summary><pre>${esc(JSON.stringify({sources:data.catalog_data?.sources,latitude:data.latitude,longitude:data.longitude,coordinate_accuracy:data.catalog_data?.coordinate_accuracy},null,2))}</pre><p>变更来源或层级时使用导入预览校验；公开坐标使用地图审核。</p></details>`;
    }
    async function load(){
        const rows=await apiFetch('/api/spot-catalog/queue?status='+encodeURIComponent(el('catalogStatusFilter').value)+'&offset='+offset);
        el('catalogQueue').innerHTML=rows.length?rows.map((s,i)=>`<details data-row="${i}"><summary>${esc(s.name)} · ${esc(SpotCatalog.publish[s.publish_status])}</summary>${SpotCatalog.summary(s)}<p>${esc(s.publication_errors.join('；')||'基础校验通过，仍需人工核对证据')}</p><p>审核版本：${esc(s.review_hash.slice(0,12))}</p>${s.catalog_key?candidateEditor(s):`<p>用户提交坐标：${esc(s.latitude)}, ${esc(s.longitude)}；来源 ${esc(s.coordinate_source)}</p>`}<a href="/admin/review?spot=${s.id}">管理地图公开位置与核验 →</a><label>审核依据<textarea class="form-control" data-reason maxlength="2000"></textarea></label><div class="catalog-actions"><select class="form-select" data-state><option value="pending_review">保留待审核</option><option value="verified">核实资料</option><option value="published">公开展示</option><option value="outdated">待更新</option><option value="archived">归档</option></select><button class="btn btn-primary" data-save>保存审核结果</button></div></details>`).join(''):'<p>当前没有此状态的地点资料。</p>';
        el('catalogNext').disabled=rows.length<100;
        el('catalogPrev').disabled=offset===0;
        el('catalogQueue').querySelectorAll('[data-save]').forEach(btn=>btn.addEventListener('click',()=>run(async()=>{
            const row=btn.closest('[data-row]'),s=rows[Number(row.dataset.row)],candidate=row.querySelector('[data-candidate]');
            if(candidate){const data=JSON.parse(candidate.value);row.querySelectorAll('[data-field]').forEach(input=>{const [group,key]=input.dataset.field.split('.');const target=group==='base'?data:data.catalog_data;target[key]=input.type==='checkbox'?input.checked:input.value.trim()||null;});candidate.value=JSON.stringify(data);}
            await apiFetch(`/api/spot-catalog/${s.id}/review`,{method:'PUT',headers:{'Content-Type':'application/json'},body:JSON.stringify({expected_hash:s.review_hash,reason:row.querySelector('[data-reason]').value,publish_status:row.querySelector('[data-state]').value,candidate:candidate?JSON.parse(candidate.value):null})});status('审核已保存');await load();
        })));
        const reviews=await apiFetch('/api/spot-catalog/corrections');
        el('catalogCorrections').innerHTML=reviews.map(r=>`<details><summary>地点 #${r.spot_id} · 反馈 #${r.id}</summary><p>${esc(r.reason)}</p>${r.proposal?`<pre>${esc(JSON.stringify(r.proposal,null,2))}</pre>`:''}<button class="btn btn-secondary" data-review="${r.id}" data-accept="true">${r.proposal?'接受修改':'标记已核查'}</button> <button class="btn btn-ghost" data-review="${r.id}" data-accept="false">不采纳</button></details>`).join('')||'<p>暂无待审核反馈。</p>';
        el('catalogCorrections').querySelectorAll('[data-review]').forEach(b=>b.onclick=()=>run(async()=>{await apiFetch(`/api/spot-catalog/corrections/${b.dataset.review}?accepted=${b.dataset.accept}`,{method:'POST'});await load();}));
        const batches=await apiFetch('/api/spot-catalog/batches');
        el('catalogBatches').innerHTML=batches.map(b=>`<details><summary>${esc(b.created_at)} · ${esc(b.status)}</summary><p>${esc(b.id)}</p><pre>${esc(JSON.stringify(b.summary))}</pre>${b.status==='applied'?`<button class="btn btn-secondary" data-rollback="${esc(b.id)}">检查回滚</button><pre role="status"></pre>`:''}</details>`).join('')||'<p>暂无导入批次。</p>';
        el('catalogBatches').querySelectorAll('[data-rollback]').forEach(b=>b.onclick=()=>run(async()=>{
            const base=`/api/spot-catalog/batches/${b.dataset.rollback}/rollback`,result=await apiFetch(base,{method:'POST'});b.nextElementSibling.textContent=JSON.stringify(result,null,2);
            if(result.valid){const apply=document.createElement('button');apply.className='btn btn-secondary';apply.textContent='确认回滚此批次';b.replaceWith(apply);apply.onclick=()=>run(async()=>{const applied=await apiFetch(base+'?dry_run=false',{method:'POST'});status(applied.valid?'批次已回滚':'存在冲突，未回滚');await load();});}
        }));
    }
    document.addEventListener('DOMContentLoaded',()=>run(async()=>{
        await apiFetch('/api/spot-catalog/batches');
        ['catalogImport','catalogReviewPanel','catalogCorrectionsPanel','catalogBatchesPanel'].forEach(id=>el(id).hidden=false);
        el('catalogPreview').onclick=()=>run(()=>upload(true));el('catalogApply').onclick=()=>run(()=>upload(false));
        el('catalogFile').onchange=()=>{preview=null;el('catalogApply').disabled=true;};
        el('catalogStatusFilter').onchange=()=>run(async()=>{offset=0;await load();});el('catalogNext').onclick=()=>run(async()=>{offset+=100;await load();});el('catalogPrev').onclick=()=>run(async()=>{offset=Math.max(0,offset-100);await load();});
        status('管理权限已验证');await load();
    }));
})();
