window.SeaCatchForm=(()=>{
  const $=id=>document.getElementById(id);
  let revision=0, pending=Promise.resolve(), current='', enabled=false, dictionary=null, error=null;
  let requestKey=null, lastPayload=null;
  async function select(spot,logId) {
    const key=String(spot||'')+'-'+(logId||'');
    if(current===key && !error) return pending;
    current=key; const seq=++revision;
    enabled=false; error=null; $('sea-observation').hidden=true; if($('speciesPicker'))$('speciesPicker').hidden=false;
    $('catch-editor-status').textContent='';
    pending=(async()=>{
      if(!spot) return;
      try {
        const info=await apiFetch('/api/sea/catch-editor/'+spot+(logId?'?log_id='+logId:''));
        if(seq!==revision || !info.eligible) return;
        if(!dictionary) dictionary=await apiFetch('/api/species');
        if(seq!==revision) return;
        const p=info.profile||{};
        $('catch-method').value=p.method||''; $('catch-depth').value=p.depth_m??'';
        $('catch-lure').value=p.lure||''; $('catch-rig').value=p.rig||''; $('catch-tide-source').value=p.tide_source||'';
        const ids=new Set((p.species||[]).map(f=>f.id));
        $('catch-species').replaceChildren(...dictionary.map(f=>new Option(f.name,f.id,false,ids.has(f.id))));
        $('sea-observation').hidden=false; enabled=true;
        if($('speciesPicker'))$('speciesPicker').hidden=true;
        const text=$('species'), choices=$('catch-species');
        const aliases=info.aliases||[], names=new Set([...dictionary.map(f=>f.name),...aliases.map(f=>f.name)]);
        const identity=name=>{const exact=dictionary.find(f=>f.name===name);if(exact)return exact.id;const ids=new Set(aliases.filter(f=>f.name===name).map(f=>f.species_id));return ids.size===1?[...ids][0]:null;};
        const currentNames=()=>text.value.split(/[,，、]/).map(v=>v.trim()).filter(Boolean);
        for(const option of choices.options)if(ids.has(Number(option.value))&&!currentNames().includes(option.text))text.value=[...currentNames(),option.text].join('、');
        choices.onchange=()=>{text.value=[...currentNames().filter(n=>!names.has(n)),...[...choices.selectedOptions].map(o=>o.text)].join('、');text.dispatchEvent(new Event('input',{bubbles:true}));};
        text.oninput=()=>{const selected=new Set(currentNames().map(identity).filter(Boolean));for(const o of choices.options)o.selected=selected.has(Number(o.value));};
        text.oninput();
      } catch(e) {
        if(seq===revision) {error=e; $('catch-editor-status').textContent='海钓资料加载失败，保存时会重试。';}
      }
    })();
    return pending;
  }
  async function fields(spot,logId) {
    await select(spot,logId);
    if(error) throw error;
    if(!enabled) return {};
    return {sea_profile:{method:$('catch-method').value||null,depth_m:$('catch-depth').value||null,
      lure:$('catch-lure').value.trim()||null,rig:$('catch-rig').value.trim()||null,
      tide_source:$('catch-tide-source').value||null,species_ids:[...$('catch-species').selectedOptions].map(o=>Number(o.value))}};
  }
  function keyFor(payload) {
    const signature=JSON.stringify(payload);
    if(signature!==lastPayload){requestKey=crypto.randomUUID();lastPayload=signature;}
    return requestKey;
  }
  return {select,fields,keyFor};
})();
