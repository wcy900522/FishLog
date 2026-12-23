(function (global) {
    'use strict';
    const types = {shore:['岸钓区域','fa-fish'],port:['渔港码头','fa-anchor'],island:['海岛','fa-mountain-sun'],marine_ranch:['海洋牧场','fa-water'],boat_area:['船钓海域','fa-ship'],fishing_service:['海钓服务','fa-compass']};
    const statuses = {confirmed_fishing:'可垂钓',conditional_fishing:'需许可或购票',prohibited:'禁钓',unknown:'待核实',restricted:'待核实',location_only:'待核实'};
    const publish = {draft:'未公开',pending_review:'待审核',verified:'资料已核实',published:'已公开',outdated:'资料待更新',archived:'已归档'};
    const sea = {bohai:'环渤海',northern_yellow_sea:'黄海北部'};
    const esc = value => String(value ?? '').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    function matches(spot, {region='',type='',province='',city='',district='',confirmed=false,status=''}={}) {
        if (sea[region] && spot.sea_area !== region) return false;
        const provinces = {liaoning:'辽宁省',hebei:'河北省',tianjin:'天津市'};
        if (provinces[region] && spot.province !== provinces[region]) return false;
        return (!type || spot.location_type===type) && (!province || spot.province===province) && (!city || spot.city===city) && (!district || spot.district===district)
            && (!confirmed || ['confirmed_fishing','conditional_fishing'].includes(spot.fishing_status))
            && (!status || (spot.fishing_status || 'unknown') === status);
    }
    function summary(spot) {
        const accuracy=spot.catalog_data?.coordinate_accuracy;
        const status=['confirmed_fishing','conditional_fishing','prohibited'].includes(spot.fishing_status)?spot.fishing_status:'unknown';
        return `<p class="catalog-state">${esc(types[spot.location_type]?.[0] || '')}${spot.location_type?' · ':''}<span data-status-badge="${esc(status)}">${esc(statuses[status])}</span>${accuracy==='area_reference'?' · 区域参考坐标':''}${spot.publish_status && spot.publish_status!=='published'?' · '+esc(publish[spot.publish_status]):''}</p>`;
    }
    function detail(spot, element) {
        const data=spot.catalog_data || {};
        const facts=[['所属海域',sea[spot.sea_area]],['区县 / 海岸片区',[spot.district,spot.coastal_area].filter(Boolean).join(' / ')],['核实等级',spot.catalog_key?spot.verification_level:null],['坐标说明',data.coordinate_evidence],['适用钓法',data.fishing_methods?.join('、')],['钓法场景',{shore:'岸钓',boat:'船钓',mixed:'岸钓 / 船钓'}[data.fishing_mode]],['时间资料',data.best_time],['进入方式',data.access_method],['交通及开放条件',data.access_description],['垂钓限制',data.fishing_restrictions],['季节限制',data.fishing_season],['出海码头',data.departure_port],['运营单位',data.operator_name],['经营状态',{operating:'资料标明营业中',seasonal:'季节性开放',closed:'已关闭'}[data.operating_status]],['预约',data.booking_required==null?null:(data.booking_required?'需要预约':'资料标明无需预约')],['公开联系',data.public_contact],['费用',data.price_range],['船舶资料',data.vessel_information],['状态依据',spot.fishing_status!=='unknown'?spot.fishing_status_source:null],['核实日期',spot.fishing_status!=='unknown'&&spot.fishing_status_source?spot.last_verified_at?.slice(0,10):null],['下次复核',data.next_review_at]];
        const sources=(data.sources || []).map(source=>{
            let safe=false; try {const url=new URL(source.url);safe=['https:','http:'].includes(url.protocol)&&!url.username&&!url.password;}catch(_){}
            return `<li>${safe?`<a href="${esc(source.url)}" target="_blank" rel="noopener noreferrer">${esc(source.title)}</a>`:esc(source.title)}<small>${esc(source.organization)} · 核实 ${esc(source.verified_at)} · ${esc(source.license)}</small></li>`;
        }).join('');
        element.innerHTML=summary(spot)+`<dl class="spot-facts">${facts.filter(([,v])=>v).map(([k,v])=>`<div><dt>${esc(k)}</dt><dd>${esc(v)}</dd></div>`).join('')}</dl>`+(sources?`<h3 class="catalog-subtitle">资料来源</h3><ul class="catalog-sources">${sources}</ul>`:'');
    }
    // Screen-space grouping reuses Leaflet markers and does not query the map provider.
    class Clusters {
        constructor(map) {this.map=map;this.markers=[];this.groups=[];this.refresh=()=>this.render();map.on('zoomend',this.refresh);}
        set(markers) {this.clear();this.markers=markers;this.render();}
        clear() {for(const m of [...this.markers,...this.groups])m.remove();this.groups=[];}
        render() {
            this.clear();const cells=new Map();
            for(const marker of this.markers){const p=this.map.project(marker.getLatLng(),this.map.getZoom());const key=`${Math.floor(p.x/56)}:${Math.floor(p.y/56)}`;if(!cells.has(key))cells.set(key,[]);cells.get(key).push(marker);}
            for(const members of cells.values()){
                if(members.length===1){members[0].addTo(this.map);continue;}
                const bounds=L.latLngBounds(members.map(m=>m.getLatLng()));
                const cluster=L.marker(bounds.getCenter(),{title:`${members.length} 个地点，点击展开`,keyboard:true,icon:L.divIcon({className:'catalog-cluster',html:`<span>${members.length}</span>`,iconSize:[44,44]})}).addTo(this.map);
                cluster.on('click',()=>{
                    if(this.map.getZoom()<17 && !bounds.getSouthWest().equals(bounds.getNorthEast()))this.map.fitBounds(bounds,{padding:[40,40],maxZoom:Math.min(17,this.map.getZoom()+3)});
                    else cluster.bindPopup(members.map(m=>`<a href="/spots/${Number(m.options.spotId)}">${esc(m.options.title)}</a>`).join('<br>')).openPopup();
                });this.groups.push(cluster);
            }
        }
        destroy(){this.clear();this.map.off('zoomend',this.refresh);this.markers=[];}
    }
    const waterIcons = new Set(['river','lake','reservoir','pond','pay_pond','sea','brackish']);
    const coastIcons = new Map(Object.entries({shore:'shore',port:'harbor',island:'island',marine_ranch:'raft',boat_area:'boat',fishing_service:'service'}));
    function artName(spot) {
        const water = String(spot.water_type || '').trim().toLowerCase();
        const name = coastIcons.get(spot.location_type) || (waterIcons.has(water) ? water : 'other');
        return `place-${name}`;
    }
    function art(spot, size='terrain') {
        return global.AnglrIcon.html(artName(spot), size);
    }
    function visual(spot, photo) {
        if (!photo) return art(spot);
        return `<img class="spot-result__photo" src="${esc(photo)}" alt="${esc(spot.name)}钓点照片" width="64" height="64" loading="lazy" decoding="async" data-water-icon="${artName(spot)}">`;
    }
    function mapIcon(spot) {
        const name = artName(spot);
        const glyph = global.AnglrIcon.html(name === 'place-other' ? 'spot-marker' : name, 'marker-art');
        return L.divIcon({
            className: 'spot-pin spot-pin--terrain',
            html: `<span class="spot-pin__dot" aria-hidden="true">${glyph}</span>`,
            iconSize: [36, 36],
            iconAnchor: [18, 18],
        });
    }
    if (typeof document !== 'undefined') document.addEventListener('error', event => {
        const img = event.target;
        if (!img.matches?.('img[data-water-icon]')) return;
        img.insertAdjacentHTML('afterend', global.AnglrIcon.html(img.dataset.waterIcon, 'terrain'));
        img.remove();
    }, true);
    global.SpotCatalog={types,statuses,publish,sea,esc,matches,summary,detail,Clusters,visual,art,mapIcon};
})(typeof window==='undefined'?globalThis:window);
