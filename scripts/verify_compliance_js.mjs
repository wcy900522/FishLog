import { randomBytes } from "node:crypto";
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';

class Element {
    constructor(){this.listeners={};this.dataset={};this.checked=false;this.disabled=false;this.value='';this.textContent='';this.classList={add(){},remove(){}};}
    addEventListener(name,callback){this.listeners[name]=callback;}
    querySelector(){return this.child??=new Element();}
    checkValidity(){return true;}
    replaceChildren(...children){this.children=children;}
}
const ids=new Map();const element=id=>{if(!ids.has(id))ids.set(id,new Element());return ids.get(id);};
const form=element('registerForm'),button=form.querySelector('button');
const document={getElementById:element,querySelector:()=>button,createElement:()=>new Element(),createTextNode:value=>({textContent:String(value)})};
let payload;const context={document,window:{},console,Intl,Date,fetch:async(url,options)=>{payload=JSON.parse(options.body);return {ok:false,json:async()=>({detail:'验收拦截'})};}};
const registration=fs.readFileSync('app/templates/register.html','utf8');
vm.runInNewContext(registration.match(/<script>([\s\S]+?)<\/script>/)[1],context);
assert(button.disabled);assert.match(registration,/href="\/terms" target="_blank"/);assert.match(registration,/href="\/privacy" target="_blank"/);
await form.listeners.submit.call(form,{preventDefault(){}});
assert.equal(payload,undefined);assert.match(element('formAlert').querySelector().textContent,/阅读并同意/);
element('agreementAccepted').checked=true;element('agreementAccepted').listeners.change();assert(!button.disabled);
const password="Aa9"+randomBytes(16).toString("hex");
for(const [id,val] of Object.entries({nickname:'验收钓友',email:'review@example.invalid',verificationCode:'463729',password,confirmPassword:password}))element(id).value=val;
await form.listeners.submit.call(form,{preventDefault(){}});assert.equal(payload.agreement_accepted,true);assert.equal(payload.verification_code,'463729');
console.log('PASS frontend consent disabled button, forced submit blocked, agreed payload and new-tab links');
vm.runInNewContext(fs.readFileSync('app/static/js/home-weather-assistant.js','utf8'),context);
const assessment={state:'caution',primary:['wind'],reasons:[{code:'wind',start:null,end:null}],hazards:[],missing:[],basis:{wind_speed:31,gusts:35,precipitation_mm:0}};
context.window.AnglrHomeWeatherView.renderAssessment({status:'ok',assistant:{assessment,timezone:'Asia/Shanghai'}});
assert.equal(element('environmentAssessmentState').textContent,'谨慎出钓');assert.match(element('environmentAssessmentBasis').textContent,/风速 31.0 km\/h.*阵风 35.0 km\/h.*降水 0.0 mm/);
context.window.AnglrHomeWeatherView.renderAssessment({status:'ok',assistant:{timezone:'Asia/Shanghai',assessment:{...assessment,state:'unknown',primary:['incomplete'],missing:['阵风'],basis:{wind_speed:10}}}});
assert.equal(element('environmentAssessmentState').textContent,'暂无法评估');assert.match(element('environmentAssessmentBasis').textContent,/缺少 阵风/);
console.log('PASS weather assessment renders measured values and names missing core data');
