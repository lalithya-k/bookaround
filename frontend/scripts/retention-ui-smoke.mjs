import { mkdir, writeFile } from 'node:fs/promises';
const fixture=JSON.parse(process.env.BOOKAROUND_RETENTION_FIXTURE||'null');
if(!fixture)throw new Error('Run through python -m app.services.evaluate_retention for an isolated API/DB.');
const browser=process.env.BOOKAROUND_BROWSER_URL||'http://127.0.0.1:9222';
const app=process.env.BOOKAROUND_APP_URL||'http://127.0.0.1:4173';
const q=JSON.stringify,delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
class Devtools {
  constructor(url){this.socket=new WebSocket(url);this.id=0;this.pending=new Map();this.errors=[];this.ready=new Promise((resolve,reject)=>{this.socket.onopen=resolve;this.socket.onerror=reject;});this.socket.onmessage=({data})=>{const m=JSON.parse(data);if(!m.id){if(m.method==='Runtime.exceptionThrown')this.errors.push(m);return;}const p=this.pending.get(m.id);if(!p)return;this.pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result);};}
  async send(method,params={}){await this.ready;const id=++this.id;const promise=new Promise((resolve,reject)=>this.pending.set(id,{resolve,reject}));this.socket.send(JSON.stringify({id,method,params}));return promise;}
  async eval(expression){const result=await this.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(result.exceptionDetails)throw new Error(JSON.stringify(result.exceptionDetails));return result.result.value;}
}
async function wait(d,expression,label){const started=Date.now();while(Date.now()-started<15000){if(await d.eval(expression))return;await delay(100);}throw new Error(`${label}: ${await d.eval('document.body.textContent.slice(-1800)')}`);}
async function click(d,label){if(!await d.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(e=>e.textContent.trim()===${q(label)});if(!e)return false;e.click();return true;})()`))throw new Error('Missing '+label);}
async function type(d,selector,text){await d.eval(`(()=>{const e=document.querySelector(${q(selector)});Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,${q(text)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
const reflection='I connect the uncertainty in this story with my own career decisions, because choosing a path without knowing the outcome makes me anxious.';
const edited=reflection+' I want to return to this feeling.';
async function main(){
 const page=await(await fetch(`${browser}/json/new?about:blank`,{method:'PUT'})).json(),d=new Devtools(page.webSocketDebuggerUrl);
 try{
  await d.send('Page.enable');await d.send('Runtime.enable');
  await d.send('Page.addScriptToEvaluateOnNewDocument',{source:`(()=>{localStorage.setItem('bookaround_access_token',${q(fixture.token)});window.confirm=()=>true;const native=window.fetch.bind(window);window.fetch=(input,options)=>{const url=new URL(String(input),location.origin);if(url.pathname.endsWith('/decision')&&window.__failDecisionOnce){window.__failDecisionOnce=false;return Promise.resolve(new Response(JSON.stringify({detail:'Synthetic transient decision failure. Retry saving.'}),{status:503,headers:{'Content-Type':'application/json'}}));}if(url.port==='8000')return native(${q(fixture.api_url)}+url.pathname+url.search,options);return native(input,options);};})()`});
  await d.send('Page.navigate',{url:`${app}/#/bookshelf/books/${fixture.book_id}`});
  await wait(d,"!!document.querySelector('#companion-message')",'companion');
  if(await d.eval("document.querySelectorAll('[aria-label=\"Playback language\"]').length!==1"))throw new Error('Language preference not shared');
  if(!await d.eval("!!document.querySelector('.companion-composer .reading-recorder')"))throw new Error('Microphone outside composer');
  await click(d,'Reflect');await type(d,'#companion-message',reflection);await click(d,'Send message');
  await wait(d,"!!document.querySelector('.companion-markdown strong') && !!document.querySelector('.companion-markdown li')",'safe Markdown');
  if(await d.eval("!!document.querySelector('.companion-markdown img,.companion-markdown script,.companion-markdown [href^=\"javascript:\"]')"))throw new Error('Unsafe Markdown');
  await wait(d,"document.body.textContent.includes('A moment worth remembering.')",'suggestion');
  await click(d,'Edit suggestion');await type(d,'[aria-label="Suggested memory text"]',edited);await d.eval('window.__failDecisionOnce=true');await click(d,'Save memory');
  await wait(d,"document.querySelector('.memory-suggestions').textContent.includes('Retry saving')",'approval retry after persisted edit');await click(d,'Save memory');
  await wait(d,"!document.querySelector('.memory-suggestion')",'approved suggestion');
  await d.eval("location.hash='/bookshelf/memories'");
  await wait(d,`document.querySelector('.memory-card')?.textContent.includes(${q(edited)})`,'immediately visible saved memory');
  const before=await d.eval(`fetch(${q(fixture.api_url+'/reading-memories')},{headers:{Authorization:'Bearer '+localStorage.getItem('bookaround_access_token')}}).then(r=>r.json()).then(v=>v.items[0])`);
  const other=await d.eval(`fetch(${q(fixture.api_url+'/reading-memories')},{headers:{Authorization:${q('Bearer '+fixture.other)}}}).then(r=>r.json())`);
  if(other.items.length)throw new Error('Cross-reader memory exposure');
  await click(d,'Revisit now');await wait(d,"!!document.querySelector('[aria-label=\"Your revisit reflection\"]')",'recall-first prompt');
  if(await d.eval(`document.querySelector('.memory-source').textContent.includes(${q(edited)})`))throw new Error('Saved reflection revealed before recall');
  await click(d,'Record message');await wait(d,"document.querySelector('.memory-source').textContent.includes('Recording 0s')",'revisit microphone');await delay(1100);await click(d,'Stop recording');
  await wait(d,"!!document.querySelector('.memory-source [aria-label=\"Edit transcription\"]')",'revisit transcript');await click(d,'Use transcription');
  await wait(d,"document.querySelector('[aria-label=\"Your revisit reflection\"]')?.value.includes('Today the uncertainty')",'reviewed voice reflection');
  await click(d,'See my original reflection');await wait(d,`document.querySelector('.memory-source blockquote')?.textContent===${q(edited)}`,'reveal');
  await click(d,'Complete revisit');await wait(d,"document.querySelector('.memory-source').textContent.includes('Your scheduled date is unchanged')",'manual completion');
  const after=await d.eval(`fetch(${q(fixture.api_url+'/reading-memories')},{headers:{Authorization:'Bearer '+localStorage.getItem('bookaround_access_token')}}).then(r=>r.json()).then(v=>v.items[0])`);
  if(before.next_review_at!==after.next_review_at || after.review_count!==0)throw new Error('Manual revisit moved due schedule');
  await click(d,'Continue in Reading Companion');await wait(d,"document.querySelector('#companion-message')?.value.includes('Today the uncertainty')",'continue discussion draft');
  if(!await d.eval("[...document.querySelectorAll('.companion-modes button')].find(e=>e.textContent==='Revisit')?.getAttribute('aria-pressed')==='true'"))throw new Error('Revisit mode not selected');
  await d.eval("location.hash='/'");await wait(d,"[...document.querySelectorAll('.home-memories button')].some(e=>e.textContent==='Revisit now')",'home due section');await click(d,'Revisit now');await wait(d,"!!document.querySelector('[aria-label=\"Your revisit reflection\"]')",'home immediate revisit');await click(d,'Close revisit');
  await d.eval("location.hash='/bookshelf/memories'");await wait(d,"!!document.querySelector('.memory-card')",'memory return');
  for(const width of [320,390,768,1280]){await d.send('Emulation.setDeviceMetricsOverride',{width,height:844,deviceScaleFactor:1,mobile:width<500});if(!await d.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Overflow at '+width);}
  await d.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});await mkdir(new URL('../../logs/',import.meta.url),{recursive:true});await writeFile(new URL('../../logs/retention-memories-mobile.png',import.meta.url),Buffer.from((await d.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
  await d.send('Page.reload');await wait(d,`document.querySelector('.memory-card')?.textContent.includes(${q(edited)})`,'persistence');
  await d.eval(`location.hash='/bookshelf/books/${fixture.book_id}'`);await wait(d,"!!document.querySelector('#companion-message')",'companion return');
  await type(d,'#companion-message','Reading about the character taking time alone reminded me that quiet evenings help me notice my feelings instead of rushing past them.');await click(d,'Send message');
  await wait(d,"!!document.querySelector('.memory-suggestion')",'second suggestion');await click(d,'Dismiss');await wait(d,"!document.querySelector('.memory-suggestion')",'dismissal');
  await d.send('Page.reload');await wait(d,"!!document.querySelector('#companion-message')",'dismissal reload');
  if(await d.eval("!!document.querySelector('.memory-suggestion')"))throw new Error('Dismissed suggestion returned');
  if(d.errors.length)throw new Error(JSON.stringify(d.errors));
  console.log('Retention browser: PASS (real authenticated API/PostgreSQL, mode, safe Markdown, editable approval, immediate visibility, ownership, hidden recall, reveal, explicit completion, unchanged manual schedule, companion handoff, Home, reload, 320/390/768/1280px).');
 }finally{d.socket.close();await fetch(`${browser}/json/close/${page.id}`);}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
