import {mkdir,writeFile} from 'node:fs/promises';
import {isolatedBrowserPage} from './browser-page.mjs';
const fixture=JSON.parse(process.env.BOOKAROUND_CATALOGUE_FIXTURE||'null');
if(!fixture)throw new Error('Run python -m app.services.evaluate_catalogue --browser');
const browser=process.env.BOOKAROUND_BROWSER_URL||'http://127.0.0.1:9224';
const app=process.env.BOOKAROUND_APP_URL||'http://127.0.0.1:4173';
const q=JSON.stringify,delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
class Devtools {
 constructor(url){this.ws=new WebSocket(url);this.id=0;this.pending=new Map();this.errors=[];this.ready=new Promise((resolve,reject)=>{this.ws.onopen=resolve;this.ws.onerror=reject;});this.ws.onmessage=({data})=>{const m=JSON.parse(data);if(!m.id){if(m.method==='Runtime.exceptionThrown')this.errors.push(m);return;}const p=this.pending.get(m.id);this.pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result);};}
 async send(method,params={}){await this.ready;const id=++this.id;const result=new Promise((resolve,reject)=>this.pending.set(id,{resolve,reject}));this.ws.send(JSON.stringify({id,method,params}));return result;}
 async eval(expression){const r=await this.send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
}
async function wait(d,expression,label){const start=Date.now();while(Date.now()-start<20000){if(await d.eval(expression))return;await delay(100);}throw new Error(label+': '+await d.eval('document.body.textContent.slice(-2000)'));}
async function click(d,text){if(!await d.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(e=>e.textContent.trim()===${q(text)});if(!e||e.disabled)return false;e.click();return true;})()`))throw new Error('Missing/enabled '+text);}
async function type(d,selector,text){await d.eval(`(()=>{const e=document.querySelector(${q(selector)});const p=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(p,'value').set.call(e,${q(text)});e.dispatchEvent(new Event('input',{bubbles:true}));e.focus();})()`);}
async function enter(d){await d.send('Input.dispatchKeyEvent',{type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r'});await d.send('Input.dispatchKeyEvent',{type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13});}
const injected=`(()=>{
 localStorage.setItem('bookaround_access_token',${q(fixture.token)});
 if(!sessionStorage.getItem('fixture-initialized')){localStorage.setItem('bookaround-auto-location:${fixture.reader}','true');sessionStorage.setItem('fixture-initialized','1');}
 window.__geoCalls=0;window.__locationWrites=0;window.__copyWrites=0;window.__discoveryMessages=[];
 Object.defineProperty(navigator,'permissions',{configurable:true,value:sessionStorage.getItem('geo-mode')==='unsupported'?undefined:{query:async()=>({state:sessionStorage.getItem('geo-mode')==='denied'?'denied':'granted'})}});
 Object.defineProperty(navigator,'geolocation',{configurable:true,value:{getCurrentPosition:(success,error)=>{window.__geoCalls++;if(sessionStorage.getItem('geo-mode')==='timeout')error({code:3});else success({coords:{latitude:12.975,longitude:77.59}});}}});
 const native=fetch.bind(window);window.fetch=(input,options={})=>{
  const url=new URL(String(input),location.origin);
  if(url.pathname==='/users/me/location'&&options.method==='PUT')window.__locationWrites++;
  if(url.pathname==='/copies'&&options.method==='POST')window.__copyWrites++;
  if(url.pathname==='/voice/transcribe'){window.__voiceLanguage=options.body.get('language_code');return Promise.resolve(new Response(JSON.stringify({transcript:'Homo sapiens.',language_code:'en-IN'}),{status:200,headers:{'Content-Type':'application/json'}}));}
  if(url.pathname==='/discovery/conversation')window.__discoveryMessages.push(JSON.parse(options.body).message);
  if(url.pathname==='/discovery/conversation'&&window.__captureExampleOnly)return Promise.resolve(new Response(JSON.stringify({response_message:'Synthetic multilingual response',intent:{},recommendations:[],outcome:'no_results',notices:[],unsupported_constraints:[]}),{status:200,headers:{'Content-Type':'application/json'}}));
  if(url.port==='8000')return native(${q(fixture.api_url)}+url.pathname+url.search,options);
  return native(input,options);
 };
})()`;
async function main(){const page=await isolatedBrowserPage(browser),d=new Devtools(page.webSocketDebuggerUrl);const checks=[];
 try{
  await d.send('Page.enable');await d.send('Runtime.enable');await d.send('Page.addScriptToEvaluateOnNewDocument',{source:injected});
  await d.send('Page.navigate',{url:app+'/#/home'});
  await wait(d,"!!document.querySelector('.catalog-card')&&!!document.querySelector('.available-card')&&window.__locationWrites===1",'Overview and granted automatic refresh');
  if(await d.eval("!!document.querySelector('[aria-label=\"Voice search language\"]')||!document.querySelector('.search-box .mic-button')"))throw new Error('Overview voice not English-only inline');
  const order=await d.eval("[...document.querySelectorAll('.catalog-card h3')].map(e=>e.textContent)");
  const available=await d.eval(`fetch(${q(fixture.api_url+'/books/available')},{headers:{Authorization:${q('Bearer '+fixture.token)}}}).then(r=>r.json())`);
  if(available.items.some(c=>c.copy_id===fixture.copies.own||c.copy_id===fixture.copies.unlisted))throw new Error('Own/unavailable copy exposed');
  checks.push('granted automatic refresh once; own/unavailable copies excluded');
  await click(d,'View All');await wait(d,"location.hash==='#/home/available'&&document.querySelectorAll('.available-card').length===3",'View All without query');
  await d.eval(`(()=>{const e=document.querySelector('[aria-label="Sort available copies"]');e.value='fee';e.dispatchEvent(new Event('change',{bubbles:true}));})()`);
  await wait(d,"document.querySelector('.available-card h3')?.textContent==='A Thousand Splendid Suns'",'fee sort');
  await d.eval("document.querySelector('.free-filter input').click()");await wait(d,"document.querySelectorAll('.available-card').length===1",'free filter');
  await click(d,'View & borrow');await wait(d,"!!document.querySelector('.copy-card')",'existing borrow workflow');
  await click(d,'Request');await wait(d,"!!document.querySelector('[aria-label=\"Borrow request\"]')",'borrow dialog');await click(d,'Cancel');
  await d.eval("location.hash='/home'");await wait(d,"document.querySelectorAll('.catalog-card').length===24",'stable selection');
  if(JSON.stringify(order)!==JSON.stringify(await d.eval("[...document.querySelectorAll('.catalog-card h3')].map(e=>e.textContent)")))throw new Error('Selection reshuffled on navigation');
  if(await d.eval('window.__geoCalls!==1'))throw new Error('Navigation repeated geolocation');
  for(const [query,title] of [['Homo sapiens.','Homo sapiens'],['1000 splendid suns','A Thousand Splendid Suns'],['alchemis','The Alchemist']]){
    await type(d,'[aria-label="Search catalogue"]',query);await enter(d);
    await wait(d,`document.querySelectorAll('.catalog-card').length===1&&document.querySelector('.catalog-card h3')?.textContent===${q(title)}`,'Overview Enter '+query);
  }
  checks.push('stable recommendations; catalogue punctuation/numbers/partial Enter; borrow dialog');
  await d.eval("document.querySelector('[aria-label=\"Start voice search\"]').click()");await wait(d,"!!document.querySelector('[aria-label=\"Stop voice recording\"]')",'English voice recording');await delay(1200);await d.eval("document.querySelector('[aria-label=\"Stop voice recording\"]').click()");
  await wait(d,"window.__voiceLanguage==='en-IN'&&document.querySelector('.catalog-card h3')?.textContent==='Homo sapiens'",'English voice transcript through actual catalogue API');
  checks.push('English-only inline voice; real browser recording with synthetic transcription boundary');
  await d.eval("location.hash='/lend'");await wait(d,"!!document.querySelector('.catalogue-results button')",'integrated catalogue list');
  await type(d,'[aria-label="Find a book to list"]','Homo:sapiens');await enter(d);await wait(d,"document.querySelector('.catalogue-results')?.textContent.includes('Homo sapiens')",'listing Enter search');
  await d.eval("document.querySelector('.catalogue-results button').click()");await wait(d,"!!document.querySelector('.catalogue-selection')",'selected book');
  await type(d,'[aria-label="Find a book to list"]','1000 splendid suns');await enter(d);await wait(d,"document.querySelector('.catalogue-results')?.textContent.includes('A Thousand Splendid Suns')",'change book');
  if(await d.eval("!!document.querySelector('.catalogue-selection')||window.__copyWrites!==0"))throw new Error('Stale selection or Enter submitted listing');
  await d.eval("document.querySelector('.catalogue-results button').click()");
  await type(d,'input[placeholder="Central Library, Indiranagar"]','Fixture Library');await type(d,'textarea[placeholder^="Meet beside"]','Meet beside the staffed public desk.');
  await click(d,'List this copy');await wait(d,"document.body.textContent.includes('Your copy is now listed')",'existing listing validation/persistence');
  await type(d,'[aria-label="Find a book to list"]','zzzzzzzz no such title');await enter(d);await wait(d,"document.body.textContent.includes('No matching catalogue books')",'listing no results');
  checks.push('integrated selection, replacement, Enter isolation, real copy persistence, empty state');
  await d.eval("location.hash='/discover'");await wait(d,"!!document.querySelector('#discovery-query')",'Discovery');
  const starters=await d.eval("document.querySelector('.starter-queries').textContent");
  await click(d,'More examples');if(starters===await d.eval("document.querySelector('.starter-queries').textContent"))throw new Error('Examples did not rotate');
  await type(d,'#discovery-query','1000 splendid suns');await enter(d);await wait(d,"document.querySelector('.discovery-card h3')?.textContent==='A Thousand Splendid Suns'",'actual zero-AI Discovery numeric lookup');
  await click(d,'New conversation');await type(d,'#discovery-query','alchemis');await enter(d);await wait(d,"document.querySelector('.discovery-card h3')?.textContent==='The Alchemist'",'actual zero-AI partial Discovery');
  await click(d,'New conversation');await d.eval("window.__captureExampleOnly=true");
  const example=await d.eval("(()=>{const e=[...document.querySelectorAll('.starter-queries button')].find(e=>/[^\\x00-\\x7F]/.test(e.textContent));e.click();return e.textContent;})()");
  await wait(d,"document.body.textContent.includes('Synthetic multilingual response')",'click multilingual example');
  if(await d.eval('window.__discoveryMessages.at(-1)')!==example)throw new Error('Multilingual example changed during submission');
  checks.push('rotating multilingual examples; actual API numeric and partial Discovery Enter');
  await d.eval("location.hash='/profile'");await wait(d,"!!document.querySelector('.profile-card')",'Profile');await click(d,'Update location');
  await type(d,'.location-search input','Mumbai');await wait(d,"!!document.querySelector('.location-results button')",'manual location');await click(d,'Mumbai, Maharashtra, India');await click(d,'Save location');
  await wait(d,"document.body.textContent.includes('This manually selected location stays fixed')",'manual save');await d.send('Page.reload');
  await wait(d,"!!document.querySelector('.profile-card')",'manual reopen');if(await d.eval('window.__geoCalls!==0'))throw new Error('Manual location overwritten');
  await d.eval("location.hash='/home/available'");await wait(d,"document.querySelector('.available-card h3')?.textContent==='The Alchemist'",'nearest uses manually changed location');
  await d.eval(`localStorage.setItem('bookaround-auto-location:${fixture.reader}','true');sessionStorage.setItem('geo-mode','timeout')`);await d.send('Page.reload');
  await wait(d,"!!document.querySelector('.available-card')&&window.__geoCalls===1",'timeout fallback');if(await d.eval("window.__locationWrites!==0||document.querySelector('.available-card h3')?.textContent!=='The Alchemist'"))throw new Error('Timeout replaced saved location');
  await d.eval("sessionStorage.setItem('geo-mode','denied')");await d.send('Page.reload');await wait(d,"!!document.querySelector('.available-card')",'denied fallback');if(await d.eval('window.__geoCalls!==0||window.__locationWrites!==0'))throw new Error('Denied permission prompted/updated');
  checks.push('manual location preserved; changed nearest ranking; timeout and denied fallback');
  await d.eval("sessionStorage.setItem('geo-mode','unsupported')");await d.send('Page.reload');await wait(d,"!!document.querySelector('.available-card')",'unsupported location fallback');if(await d.eval('window.__geoCalls!==0||window.__locationWrites!==0'))throw new Error('Unsupported browser altered location');
  checks.push('unsupported browser retains saved location');
  for(const width of [320,390,768,1280]){await d.send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<500});if(!await d.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Available page overflow '+width);}
  await d.eval("location.hash='/lend'");await wait(d,"!!document.querySelector('.catalogue-results')",'listing responsive');for(const width of [320,390,768,1280]){await d.send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<500});if(!await d.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Listing overflow '+width);}
  await d.eval("location.hash='/home'");await wait(d,"!!document.querySelector('.catalog-card')",'Overview responsive');
  for(const width of [320,390,768,1280]){await d.send('Emulation.setDeviceMetricsOverride',{width,height:900,deviceScaleFactor:1,mobile:width<500});if(!await d.eval(`(()=>{const a=document.querySelector('[aria-label="Search catalogue"]').getBoundingClientRect(),b=document.querySelector('.mic-button').getBoundingClientRect();return document.documentElement.scrollWidth<=innerWidth&&a.right<=b.left&&Math.abs(a.top-b.top)<15;})()`))throw new Error('Overview inline microphone layout '+width);}
  if(d.errors.length)throw new Error(JSON.stringify(d.errors));
  await mkdir(new URL('../../logs/',import.meta.url),{recursive:true});await writeFile(new URL('../../logs/catalogue-browser-evaluation.json',import.meta.url),JSON.stringify({passed:true,checks,real_http_postgresql:true,synthetic_geolocation_and_geocoding:true,ai_calls:0},null,2));
  await d.send('Emulation.setDeviceMetricsOverride',{width:390,height:900,deviceScaleFactor:1,mobile:true});await writeFile(new URL('../../logs/catalogue-listing-mobile.png',import.meta.url),Buffer.from((await d.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
  console.log('Catalogue browser: PASS; '+checks.join('; '));
 }finally{d.ws.close();await page.dispose();}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
