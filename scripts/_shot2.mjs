import { chromium } from 'playwright';
const BASE='https://127.0.0.1';
const TOKEN=process.env.TOKEN||'';
const [path, name, scroll] = process.argv.slice(2);
const b = await chromium.launch({args:['--no-sandbox','--disable-dev-shm-usage']});
const ctx = await b.newContext({viewport:{width:1280,height:900}, ignoreHTTPSErrors:true, deviceScaleFactor:1});
if (TOKEN) await ctx.addInitScript(t=>localStorage.setItem('token',t), TOKEN);
const p = await ctx.newPage();
await p.goto(BASE+path,{waitUntil:'domcontentloaded',timeout:20000});
await p.waitForTimeout(1600);
if (scroll) { await p.evaluate(y=>window.scrollTo(0,Number(y)), scroll); await p.waitForTimeout(800); }
await p.screenshot({path:'/tmp/shots/'+name+'.png'});
console.log('shot', name);
await b.close();
