/* Presentation only. API descriptions and numeric data remain authoritative. */
(() => {
 'use strict';
 const names=new Set(['pin','compass','waves','journal','community','fish','float','lure','sea-fishing','traditional','pay_pond','wild','pond','river','catch','profile','trophy','tools','unknown','sun','moon','cloudy','night-cloudy','overcast','rain-light','rain','rain-heavy','thunder','snow','fog','neutral','wind',
  'nav-home','nav-sea','nav-guides','nav-community','hero-marine','hero-guides','hero-tide','hero-sea-spots',
  'spot-explore','spot-marker','place-river','place-lake','place-reservoir','place-pond','place-pay_pond',
  'place-sea','place-shore','place-brackish','place-harbor','place-island','place-raft','place-boat','place-service','place-other']);
 const source='/static/svg/anglr-icons.svg?v=20261230-icons2#';
 function icon(name,size='feature') {
  const safe=names.has(name)?name:'unknown';
  const scale=['hero','feature','action','dense','channel','terrain','marker-art','spot-heading','nav','hero-link'].includes(size)?size:'feature';
  return `<svg class="brand-icon brand-icon--${scale}" data-icon="${safe}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="${source}${safe}"></use></svg>`;
 }
 function weatherName(description, daylight) {
  const text=String(description||'');
  if(/雪/.test(text))return 'snow';
  if(/雷/.test(text))return 'thunder';
  if(/暴雨|大雨/.test(text))return 'rain-heavy';
  if(/中雨/.test(text))return 'rain';
  if(/雨/.test(text))return 'rain-light';
  if(/雾|霾/.test(text))return 'fog';
  if(/阴/.test(text))return 'overcast';
  const night = daylight === false || /夜|晚/.test(text);
  if (daylight == null && !night && /云|晴/.test(text)) return 'neutral';
  if(/云/.test(text))return night?'night-cloudy':'cloudy';
  if(/晴/.test(text))return night?'moon':'sun';
  return 'unknown';
 }
 window.AnglrIcon={html:icon,weatherName,weather(el,description,daylight){if(el)el.innerHTML=icon(weatherName(description,daylight),'hero');}};
})();
