/* Leaflet uses EPSG:3857 tiles and geographic lat/lng; no GCJ offset. */
window.AnglrMap=(()=>{
 const PI=Math.PI;let configPromise;
 function config(){
  return configPromise??=fetch('/api/weather/map-config').then(r=>{if(!r.ok)throw Error();return r.json();}).catch(()=>({status:'unavailable',message:'底图配置暂不可用'}));
 }
 const escape=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 function tile(layer,cfg){return L.tileLayer('https://t{s}.tianditu.gov.cn/'+layer+'_w/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0&LAYER='+layer+'&STYLE=default&TILEMATRIXSET=w&FORMAT=tiles&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&tk='+encodeURIComponent(cfg.browser_key),{subdomains:'01234567',maxZoom:18,minZoom:1,attribution:'<a href="https://www.tianditu.gov.cn/" target="_blank" rel="noopener">© 天地图</a>'+ (cfg.review_number?' · '+escape(cfg.review_number):'')});}
 function createMap(containerId,options={}){
  const map=L.map(containerId,{zoomControl:options.zoomControl!==false,scrollWheelZoom:options.scrollWheelZoom!==false,minZoom:1,maxZoom:18}).setView(options.center||[31.2304,121.4737],options.zoom||12);
  const container=map.getContainer();
  const status=L.control({position:'bottomleft'});
  let label,message,retry,control,active,layers={},timer,revision=0,removed=false;
  status.onAdd=()=>{
   label=L.DomUtil.create('div','anglr-map-status');label.setAttribute('role','status');
   message=L.DomUtil.create('span','anglr-map-message',label);
   retry=L.DomUtil.create('button','btn btn-secondary btn-sm',label);retry.type='button';retry.textContent='重试';
   L.DomEvent.disableClickPropagation(label);L.DomEvent.disableScrollPropagation(label);
   retry.addEventListener('click',()=>load(true));return label;
  };status.addTo(map);
  function show(state,text){
   container.dataset.mapState=state;label.hidden=state==='ready';label.dataset.state=state;
   message.textContent=text;retry.hidden=state!=='error';
  }
  function failure(text){clearTimeout(timer);show('error',text||'天地图底图加载失败，请重试或核对网络与域名授权。');}
  function watch(group,parts){
   const complete=new Map();let failed=false;
   const loading=()=>{if(active!==group)return;failed=false;complete.clear();show('loading','正在加载天地图…');clearTimeout(timer);timer=setTimeout(()=>failure('天地图加载超时，请重试。'),12000);};
   group.on('add',()=>{active=group;loading();});
   for(const part of parts){
    part.on('loading',()=>{if(active===group&&container.dataset.mapState==='ready')loading();});
    part.on('tileerror',()=>{if(active===group){failed=true;failure();}});
    part.on('load',()=>{if(active!==group)return;complete.set(part,true);if(!failed&&complete.size===parts.length){clearTimeout(timer);show('ready','');}});
   }
  }
  async function load(force=false){
   const own=++revision;clearTimeout(timer);if(force)configPromise=null;
   show('loading','正在加载天地图…');timer=setTimeout(()=>failure('天地图配置加载超时，请重试。'),12000);
   if(control){control.remove();control=null;}
   if(active){map.removeLayer(active);active=null;}
   layers={};
   const cfg=await config();if(removed||own!==revision)return;
   if(cfg.status!=='ok'||!cfg.browser_key){failure(cfg.message||'天地图 Key 未配置，请重试或联系管理员。');return;}
   for(const [name,base,annotation] of [['矢量地图','vec','cva'],['卫星影像','img','cia']]){
    const parts=[tile(base,cfg),tile(annotation,cfg)];const group=L.layerGroup(parts);layers[name]=group;watch(group,parts);
   }
   active=layers['矢量地图'];active.addTo(map);control=L.control.layers(layers,{}, {position:'topright',collapsed:true}).addTo(map);
  }
  map.on('baselayerchange',event=>{active=event.layer;show('loading','正在加载天地图…');clearTimeout(timer);timer=setTimeout(()=>failure('天地图加载超时，请重试。'),12000);});
  map.on('unload',()=>{removed=true;clearTimeout(timer);});
  load();return map;
 }
 function coordinatesVerified(spot){return spot?.coordinate_crs==='WGS84'&&spot?.coordinates_verified===true;}
 function mapMarkerUrl(lat,lng,name){return '/spots?'+new URLSearchParams({latitude:lat,longitude:lng,name:name||'所选位置'});}
            function formatDistance(meters) {
                if (!Number.isFinite(meters)) return '未知距离';
                if (meters < 1000) return `${Math.round(meters)} m`;
                return `${(meters / 1000).toFixed(meters < 10000 ? 1 : 0)} km`;
            }

            function distanceMeters(lat1, lng1, lat2, lng2) {
                const toRad = value => value * PI / 180;
                const radius = 6371008.8;
                const dLat = toRad(Number(lat2) - Number(lat1));
                const dLng = toRad(Number(lng2) - Number(lng1));
                const a = Math.sin(dLat / 2) * Math.sin(dLat / 2)
                    + Math.cos(toRad(Number(lat1))) * Math.cos(toRad(Number(lat2)))
                    * Math.sin(dLng / 2) * Math.sin(dLng / 2);
                return 2 * radius * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));
            }

            function canPromptForLocation() {
                const host = window.location.hostname;
                return window.isSecureContext || host === 'localhost' || host === '127.0.0.1' || host === '::1';
            }

            function getLocationPermissionState() {
                if (!navigator.permissions || !navigator.permissions.query) {
                    return Promise.resolve('unknown');
                }

                return navigator.permissions.query({ name: 'geolocation' })
                    .then(result => result.state)
                    .catch(() => 'unknown');
            }

 return {createMap,coordinatesVerified,mapMarkerUrl,formatDistance,distanceMeters,canPromptForLocation,getLocationPermissionState};
})();
