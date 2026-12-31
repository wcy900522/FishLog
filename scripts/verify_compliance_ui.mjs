// Run via scripts/limited-task.sh. One browser, one page; resize in place.
import assert from 'node:assert/strict';
import { chromium } from 'playwright';

const base=process.env.REVIEW_BASE||'http://127.0.0.1:18000';
const mode=process.env.REVIEW_UI_BATCH||'spots';
const spots=await fetch(`${base}/api/spots`).then(r=>r.json());
const inland=spots.find(s=>['river','lake','reservoir','pond','pay_pond'].includes(s.water_type));
const browser=await chromium.launch({timeout:120000,args:['--disable-gpu','--no-zygote','--single-process','--no-proxy-server','--disable-background-networking','--disable-extensions','--js-flags=--max-old-space-size=96']});
const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'});
page.setDefaultTimeout(25000);
let tileAttempts=0,registered=0;
const issues=[];
page.on('pageerror',error=>issues.push(`${new URL(page.url()).pathname}: ${error.message}`));
await page.route('**/*',async route=>{
 const req=route.request(),url=new URL(req.url());
 if(url.hostname.endsWith('.tianditu.gov.cn')){tileAttempts++;return route.fulfill({status:403,contentType:'application/json',body:'{"code":301007,"msg":"域名不匹配"}'});}
 if(url.origin!==base||['font','image','media'].includes(req.resourceType()))return route.abort();
 if(url.pathname==='/api/auth/register'&&req.method()==='POST'){registered++;return route.fulfill({status:422,body:'{}',contentType:'application/json'});}
 return route.continue();
});
async function open(path,selector){
 const response=await page.goto(base+path,{waitUntil:'commit',timeout:90000});assert.equal(response.status(),200,path);
 await page.locator(selector).first().waitFor({state:'attached',timeout:45000});
 await page.waitForFunction(()=>document.readyState!=='loading',{},{timeout:45000});
 console.log('loaded',path);
}
async function layouts(path,badge=false){
 for(const width of [1440,390])for(const theme of ['dark','light']){
  await page.setViewportSize({width,height:width===390?844:900});
  await page.evaluate(t=>{document.documentElement.dataset.bsTheme=t;localStorage.setItem('anglrlog.theme',t);},theme);
  const result=await page.evaluate(()=>({scroll:document.documentElement.scrollWidth,width:innerWidth}));
  assert(result.scroll<=result.width+2,`${path} ${width} ${theme}: overflow ${result.scroll}`);
  if(badge){
   const ratio=await page.locator('#mySpots [data-status-badge="unknown"]').first().evaluate(el=>{
    const c=document.createElement('canvas');c.width=c.height=1;const ctx=c.getContext('2d');const style=getComputedStyle(el);
    ctx.fillStyle=getComputedStyle(el.closest('.spot-result')).backgroundColor;ctx.fillRect(0,0,1,1);ctx.fillStyle=style.backgroundColor;ctx.fillRect(0,0,1,1);const bg=[...ctx.getImageData(0,0,1,1).data].slice(0,3);
    ctx.clearRect(0,0,1,1);ctx.fillStyle=style.color;ctx.fillRect(0,0,1,1);const fg=[...ctx.getImageData(0,0,1,1).data].slice(0,3);
    const lum=rgb=>rgb.map(x=>x/255).map(v=>v<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((sum,v,i)=>sum+v*[.2126,.7152,.0722][i],0);
    const [a,b]=[lum(bg),lum(fg)].sort((x,y)=>y-x);return (a+.05)/(b+.05);
   });
   assert(ratio>=4.5,`${theme} badge contrast ${ratio}`);console.log(`PASS ${path} ${width} ${theme} contrast ${ratio.toFixed(2)}:1`);
  }else console.log(`PASS ${path} ${width} ${theme}`);
 }
}
try{
 if(mode==='spots'){
  await open('/spots','#mySpots');await page.waitForFunction(()=>document.querySelectorAll('#mySpots .spot-result').length===37);
  assert.equal(await page.locator('#mySpots [data-status-badge="unknown"]').count(),37);
  assert.match(await page.locator('#spotResults').textContent(),/地图标注 0 个 · 坐标待核实 37 个/);
  await page.locator('.anglr-map-status[data-state="error"]').waitFor({timeout:25000});
  const count=tileAttempts;await page.locator('.anglr-map-status button').click();await page.waitForFunction(()=>document.querySelector('.anglr-map-status')?.dataset.state==='error');assert(tileAttempts>count);
  await layouts('/spots',true);
  await open(`/spots/${inland.id}`,'#spotAccessNotice');await page.locator('#spotAccessNotice').waitFor({state:'visible'});
  assert.equal(await page.locator('#spot-lat').textContent(),'坐标待核实');assert.equal(await page.locator('#environmentMarine').isVisible(),false);
  await layouts('/spots/detail');
 }else if(mode==='account'){
  await open('/register','#registerForm');assert(await page.locator('#registerForm [type=submit]').isDisabled());
  await page.locator('#registerForm').evaluate(form=>form.dispatchEvent(new Event('submit',{bubbles:true,cancelable:true})));
  assert.equal(registered,0);assert.match(await page.locator('#formAlert').innerText(),/阅读并同意/);
  assert.equal(await page.locator('#registerForm a[href="/terms"]').getAttribute('target'),'_blank');
  await page.locator('#agreementAccepted').check();assert.equal(await page.locator('#registerForm [type=submit]').isDisabled(),false);
  await layouts('/register');
  for(const path of ['/privacy','/terms','/contact','/login']){await open(path,'footer');await layouts(path);assert(await page.locator('footer a[href="/privacy"]').isVisible());}
 }else if(mode==='home'){
  await open('/','#spots-list[aria-busy="false"]');
  const cards=page.locator('#spots-list .home-spot');
  if(await cards.count()){
   const badges=await cards.locator('[data-status-badge]').evaluateAll(nodes=>nodes.map(n=>n.dataset.statusBadge));
   assert.equal(badges.length,await cards.count());
   assert(badges.length<=5 && badges.every(s=>['confirmed_fishing','conditional_fishing','unknown'].includes(s)));
   if(badges.includes('unknown')){
    assert(await page.locator('.home-spot-note').isVisible());
    assert(await page.evaluate(()=>allSpots.every(s=>s.fishing_status!=='unknown')));
   }
  }else await page.locator('#spots-list').getByText('钓点核实中',{exact:true}).waitFor();
  await page.waitForFunction(()=>['适宜出钓','谨慎出钓','不建议出钓'].includes(document.getElementById('environmentAssessmentState')?.textContent),{},{timeout:30000});
  const basis=await page.locator('#environmentAssessmentBasis').innerText();assert(basis.includes('风速')&&basis.includes('阵风'),basis);
  await layouts('/');
  const posts=await fetch(`${base}/api/forum/posts?limit=1`).then(r=>r.json());
  if(posts.length){await open(`/forum/posts/${posts[0].id}`,'#postReportDialog');await page.locator('.post-actions').getByRole('button',{name:/举报$/}).waitFor();await layouts('/forum/detail');}
 }
 assert.deepEqual(issues,[]);
 console.log('PASS batch',mode);
}finally{await browser.close();}
