(() => {
  const detail = document.getElementById('sea-location');
  const canvas = document.getElementById('sea-map');
  const status = document.getElementById('sea-map-status');
  if (!window.AnglrMap || !window.L) {
    if (status) status.textContent = '地图暂不可用，可切换到地点列表。';
    return;
  }
  if (detail) {
    const exact = detail.dataset.precision === 'point';
    const center = [Number(detail.dataset.lat), Number(detail.dataset.lng)];
    const map = AnglrMap.createMap(detail.id, {center, zoom: exact ? 13 : 10, scrollWheelZoom: false});
    if (exact) L.marker(center, {title:'已核验点位'}).addTo(map);
    else L.circleMarker(center, {radius:16, dashArray:'4 5', fillOpacity:0.1}).addTo(map);
    return;
  }
  if (!canvas) return;
  const page = new URL(location.href);
  const saved = ['lat','lng','z'].every(key => page.searchParams.has(key));
  const map = AnglrMap.createMap(canvas.id, {
    center: saved ? [Number(page.searchParams.get('lat')),Number(page.searchParams.get('lng'))] : [33,119],
    zoom: saved ? Number(page.searchParams.get('z')) : 4
  });
  const layers = L.layerGroup().addTo(map);
  const list = document.getElementById('sea-map-results');
  const retry = document.getElementById('sea-retry');
  const categories = {shore:['岸钓','fa-umbrella-beach'],boat:['船钓','fa-ship'],reef:['礁石','fa-mountain'],
                      wreck:['沉船','fa-anchor'],farm:['养殖区','fa-fish'],other:['其他资源','fa-location-dot']};
  const typeNames = {nearshore_reef:'近海礁石区',deep_reef:'深水礁石区',artificial_reef:'人工鱼礁',wreck:'沉船区',
    aquaculture:'养殖区',trench:'海沟',breakwater:'防波堤',estuary:'河口',island_coast:'海岛岸线',sand:'近海沙底'};
  let request, timer;
  const wrap = value => ((value + 180) % 360 + 360) % 360 - 180;

  function setViewState() {
    const center = map.getCenter();
    page.searchParams.set('lat',center.lat.toFixed(4));
    page.searchParams.set('lng',wrap(center.lng).toFixed(4));
    page.searchParams.set('z',map.getZoom());
    history.replaceState(history.state,'',page);
    for (const link of document.querySelectorAll('[data-sea-return-list]')) {
      const target = new URL(link.href);
      for (const key of ['lat','lng','z']) target.searchParams.set(key,page.searchParams.get(key));
      link.href = target;
    }
  }
  function placeLink(point) {
    const url = new URL('/sea/spots/'+point.id,location.origin);
    url.search = page.search;
    url.searchParams.set('origin','map');
    const link = document.createElement('a');
    link.href = url;
    link.textContent = point.name;
    return link;
  }
  function addPoint(point) {
    const ref = point.accuracy === 'area_reference';
    const [label,glyph] = categories[point.kind] || categories.other;
    const extra = point.types.map(key=>typeNames[key]).filter(Boolean);
    extra.push(...(point.classification || []).slice(0,2).map(term => term.label));
    const description = [label,...extra,ref?'区域参考':'已核验点位'].join(' · ');
    const icon = L.divIcon({className:'sea-marker'+(ref?' sea-marker--ref':''),
      html:'<i aria-hidden="true" class="fas '+glyph+'"></i>',iconSize:[32,32],iconAnchor:[16,16]});
    const popup = document.createElement('div');
    popup.append(placeLink(point),document.createElement('br'),description);
    L.marker([point.lat,point.lng],{icon,title:point.name+' · '+description,alt:point.name}).addTo(layers).bindPopup(popup);
    const item = document.createElement('li');
    item.append(placeLink(point),' '+description);
    list.append(item);
  }
  function addCluster(group) {
    const label = group.count+' 个公开位置';
    const zoomIn = () => map.setView([group.lat,group.lng],Math.max(9,map.getZoom()+2));
    const icon = L.divIcon({className:'sea-cluster',html:String(group.count),iconSize:[38,38]});
    L.marker([group.lat,group.lng],{icon,title:label,alt:label}).addTo(layers).on('click',zoomIn);
    const item=document.createElement('li'), button=document.createElement('button');
    button.type='button'; button.className='btn btn-secondary'; button.textContent=label+' · 放大';
    button.addEventListener('click',zoomIn); item.append(button); list.append(item);
  }
  async function load() {
    request?.abort();
    const own = new AbortController(); request=own;
    setViewState();
    const bounds = map.getBounds(), url = new URL(canvas.dataset.source,location.origin);
    const world = bounds.getEast()-bounds.getWest() >= 360;
    for (const [key,value] of Object.entries({west:world?-180:wrap(bounds.getWest()),east:world?180:wrap(bounds.getEast()),
      south:Math.max(-90,bounds.getSouth()),north:Math.min(90,bounds.getNorth()),zoom:map.getZoom()})) url.searchParams.set(key,value);
    layers.clearLayers(); list.replaceChildren(); retry.hidden=true; status.textContent='正在查询当前视野…';
    try {
      const response = await fetch(url,{signal:own.signal,cache:'no-store'});
      if (!response.ok) throw Error();
      const data = await response.json();
      if (own.signal.aborted) return;
      data.items.forEach(data.mode==='points'?addPoint:addCluster);
      status.textContent = !data.items.length?'当前视野暂无获准公开的位置':
        data.truncated?'当前视野结果较多，请放大地图或继续筛选。':
        data.mode==='clusters'?'选择区域可放大查看地点':'当前视野共 '+data.items.length+' 个公开位置';
    } catch (err) {
      if (own.signal.aborted) return;
      status.textContent='地图位置暂时无法加载'; retry.hidden=false;
    }
  }
  map.on('movestart',()=>{request?.abort();clearTimeout(timer);});
  map.on('moveend',()=>{clearTimeout(timer);timer=setTimeout(load,160);});
  retry.addEventListener('click',load);
  window.addEventListener('pagehide',()=>{clearTimeout(timer);request?.abort();});
  void load();
})();
