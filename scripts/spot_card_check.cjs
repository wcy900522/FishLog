const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const base=process.env.BASE||'http://127.0.0.1:18120';
const sample={id:43,name:'测试钓点',city:'琼海',water_type:'river',tags:'路亚,野钓',target_species:'鲤鱼',best_season:'四季',description:'测试钓点说明',fishing_status:'unknown'};
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
 for(const width of [1440,390,320]){
 const mobile=width<500;
 const page=await browser.newPage({viewport:{width,height:900},hasTouch:mobile,isMobile:mobile,reducedMotion:'reduce'});
 page.setDefaultTimeout(6000);
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',r=>{
   const u=new URL(r.request().url());
   if(u.origin!==base||r.request().method()!=='GET')return r.abort();
   if(u.pathname==='/api/spots')return r.fulfill({json:[sample,{...sample,id:44,latitude:30,longitude:115,coordinates_verified:true,coordinate_crs:'WGS84',coordinate_source:'reviewed'}]});
   if(u.pathname==='/api/spots/43')return r.fulfill({json:sample});
   return r.continue();
 });
 await page.goto(base+'/spots',{waitUntil:'domcontentloaded'});
 const card=page.locator('.spot-result').first();
 await card.waitFor();
 await page.evaluate(()=>document.fonts.ready);
 for(const scope of ['mine','archived','all']){
 await page.evaluate(({scope,sample})=>{
    document.querySelector('#spotScope').value=scope;
    if(scope!=='all')renderSpotCards([{...sample,publish_status:scope==='archived'?'archived':'draft'}]);
    else renderSpotCards(allMySpots);
 },{scope,sample});
 await card.evaluate(e=>e.scrollIntoView({block:'center',behavior:'instant'}));
 const result=await card.evaluate(el=>{
  const a=el.querySelector('h2 a'),at=(x,y)=>document.elementFromPoint(x,y)?.closest('a,button'),box=el.getBoundingClientRect(),bad=[];
  for(const node of el.querySelectorAll('.spot-result__media,h2,.spot-result__place,.catalog-state span,.spot-result__facts span,.spot-result__desc,.chip,.btn')){
    const b=node.getBoundingClientRect(),target=at(b.x+b.width/2,b.y+b.height/2);
    if(target!==(node.matches('.btn')?node:a))bad.push([node.outerHTML.slice(0,90),target?.outerHTML.slice(0,90)]);
  }
  for(const [x,y] of [[box.left+8,box.top+8],[box.right-7,box.bottom-8],[box.right-7,box.top+80]])if(at(x,y)!==a)bad.push([x,y,at(x,y)?.outerHTML]);
  return {bad,path:a.getAttribute('href'),width:document.documentElement.scrollWidth};
 });
 assert.deepEqual(result.bad,[],width+' '+scope+' '+JSON.stringify(result.bad));
 assert.equal(result.path,'/spots/43'+(scope==='all'?'':'?mine=1'));
 assert(result.width<=width);
 }
 const hit=async selector=>{
   const loc=card.locator(selector);
   const b=await loc.boundingBox();
   const x=b.x+b.width/2,y=b.y+b.height/2;
   if(mobile)await page.touchscreen.tap(x,y);else await page.mouse.click(x,y);
 };
 await hit('[data-map-select]');
 assert.equal(page.url(),base+'/spots');
 await Promise.all([page.waitForURL(base+'/spots/43',{waitUntil:'commit'}),hit(mobile?'.spot-result__media':'.spot-result__desc')]);
 assert.deepEqual(errors,[]);
 console.log('PASS',width, mobile?'touch':'mouse',page.url());
 await page.close();
 }
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
