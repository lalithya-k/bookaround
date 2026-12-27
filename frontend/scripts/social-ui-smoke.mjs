// Two signed-in reader tabs, real HTTP/API/PostgreSQL, no mocked social responses.
import { mkdir, writeFile } from 'node:fs/promises';
import { isolatedBrowserPage } from './browser-page.mjs';
const fixture=JSON.parse(process.env.BOOKAROUND_SOCIAL_FIXTURE || 'null');
const browserUrl=process.env.BOOKAROUND_BROWSER_URL || 'http://127.0.0.1:9222';
const appUrl=process.env.BOOKAROUND_APP_URL || 'http://127.0.0.1:4173';
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
class Devtools {
  constructor(url){this.socket=new WebSocket(url);this.id=0;this.pending=new Map();this.errors=[];this.ready=new Promise((resolve,reject)=>{this.socket.onopen=resolve;this.socket.onerror=reject;});this.socket.onmessage=({data})=>{const m=JSON.parse(data);if(!m.id){if(m.method==='Runtime.exceptionThrown')this.errors.push(m);return;}const p=this.pending.get(m.id);this.pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result);};}
  async send(method,params={}){await this.ready;const id=++this.id;const promise=new Promise((resolve,reject)=>this.pending.set(id,{resolve,reject}));this.socket.send(JSON.stringify({id,method,params}));return promise;}
  async eval(expression){const r=await this.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
}
async function wait(d,expression,label){const start=Date.now();while(Date.now()-start<20000){if(await d.eval(expression))return;await delay(100);}throw new Error(`Waiting for ${label}: ${await d.eval('document.body.textContent.slice(-2500)')}`);}
async function click(d,label,selector='document'){await wait(d,`(()=>{const root=${selector};return !!root && [...root.querySelectorAll('button,a')].some(e=>e.textContent.trim()===${JSON.stringify(label)} && !e.disabled);})()`,'control '+label);await d.eval(`(()=>{const root=${selector};[...root.querySelectorAll('button,a')].find(e=>e.textContent.trim()===${JSON.stringify(label)}).click();})()`);}
async function value(d,selector,text){await wait(d,`!!document.querySelector(${JSON.stringify(selector)})`,'input '+selector);await d.eval(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});const proto=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:e.tagName==='SELECT'?HTMLSelectElement.prototype:HTMLInputElement.prototype;Object.getOwnPropertyDescriptor(proto,'value').set.call(e,${JSON.stringify(text)});e.dispatchEvent(new Event(e.tagName==='SELECT'?'change':'input',{bubbles:true}));})()`);}
async function navigate(d,path){await d.eval(`location.hash=${JSON.stringify(path)}`);}
async function tab(token,path){
  const page=await isolatedBrowserPage(browserUrl);const d=new Devtools(page.webSocketDebuggerUrl);d.dispose=page.dispose;
  await d.send('Page.enable');await d.send('Runtime.enable');
  const injected=`(()=>{localStorage.setItem('bookaround_access_token',${JSON.stringify(token)});const original=window.fetch.bind(window);window.fetch=(input,options)=>{const url=new URL(String(input),location.origin);return original(${JSON.stringify(fixture.api_url)}+url.pathname+url.search,options);};window.confirm=()=>true;})()`;
  await d.send('Page.addScriptToEvaluateOnNewDocument',{source:injected});await d.send('Page.navigate',{url:`${appUrl}/#${path}`});return d;
}
async function reviewReady(d){await wait(d,"!!document.querySelector('[aria-label=\"Your review\"]') && !document.querySelector('[aria-label=\"Your review\"]').disabled",'review editor');}
async function main(){
  if(!fixture)throw new Error('Run via python -m app.services.evaluate_social to create isolated real API fixtures');
  const pages=[];
  try{
    const a=await tab(fixture.alice,'/profile');pages.push(a);
    await wait(a,"!!document.querySelector('[aria-label=\"Public bio\"]')",'public settings');
    await value(a,'[aria-label="Public bio"]','I enjoy nature writing.');await a.eval("document.querySelector('.social-check input').click()");await click(a,'Save public profile');await wait(a,"document.body.textContent.includes('settings saved')",'profile persistence');
    await navigate(a,'/bookshelf');await wait(a,"document.querySelectorAll('.shelf-card').length===1",'existing Want to Read shelf');
    await click(a,'Make public');await wait(a,"document.body.textContent.includes('Public shelf entry')",'shelf publication');
    const b=await tab(fixture.bob,'/readers/social_alice_eval');pages.push(b);
    await wait(b,"document.body.textContent.includes('Shared Reading Journey') && location.hash==='#/community/readers/social_alice_eval'",'legacy public-profile redirect and bookshelf');
    if(await b.eval("document.body.textContent.includes('Secret Private Reading History') || document.body.textContent.includes('@example.com') || document.body.textContent.includes('12.9')"))throw new Error('Private fields leaked in public profile');
    await click(b,'Follow');await wait(b,"document.body.textContent.includes('1 followers')",'follow count');await b.send('Page.reload');await wait(b,"[...document.querySelectorAll('button')].some(e=>e.textContent==='Unfollow')",'follow persisted');
    await navigate(b,'/community');await click(b,'Community feed');await wait(b,"document.body.textContent.includes('Your following feed is quiet')",'no backfill');
    await click(a,'Update');await value(a,'.shelf-editor select','CURRENTLY_READING');await click(a,'Save reading record');await wait(a,"!document.querySelector('.shelf-editor')",'status change');
    await click(b,'Refresh feed');await wait(b,"document.body.textContent.includes('started reading')",'cross-reader feed update');
    await click(b,'Everyone');await wait(b,"document.querySelectorAll('.feed-card').length===20",'Everyone page');await click(b,'Load more activities');await wait(b,"document.querySelectorAll('.feed-card').length===23",'keyset load more');
    await navigate(b,`/books/${fixture.book_id}`);await reviewReady(b);if(!await b.eval("document.body.textContent.includes('Nearby copies unavailable')"))throw new Error('Location-free social fixture was not exercised');await value(b,'[aria-label="Your rating"]','5');await value(b,'[aria-label="Your review"]','A vivid reading journey. <img src=x onerror=alert(1)>');await b.eval("document.querySelector('.book-reviews .social-check input').click()");await click(b,'Save rating and review');await wait(b,"document.body.textContent.includes('5.0/5 from 1 public rating')",'published aggregate');
    if(await b.eval("!!document.querySelector('.review-card img')"))throw new Error('Review HTML executed');
    await navigate(a,`/books/${fixture.book_id}`);await reviewReady(a);await click(a,'Like (0)');await wait(a,"document.body.textContent.includes('Unlike (1)')",'review like');await click(a,'Comments (0)');await value(a,'[aria-label="Public comment"]','Which idea stayed with you most?');await click(a,'Post comment');await wait(a,"document.body.textContent.includes('Which idea stayed')",'comment persistence');
    await b.send('Page.reload');await reviewReady(b);await click(b,'Comments (1)');await wait(b,"document.body.textContent.includes('Which idea stayed')",'other reader comment');
    if(await b.eval("[...document.querySelectorAll('.review-comments button')].some(e=>e.textContent==='Delete comment')"))throw new Error('Other reader has comment owner control');
    await value(b,'[aria-label="Your rating"]','4');await value(b,'[aria-label="Your review"]','I reconsidered the argument, but still found it engaging.');await click(b,'Save rating and review');await wait(b,"document.body.textContent.includes('4.0/5 from 1 public rating')",'edit review');
    await value(a,'[aria-label="Your rating"]','1');await value(a,'[aria-label="Your review"]','This opinion stays private.');await click(a,'Save rating and review');await wait(a,"document.body.textContent.includes('saved privately')",'private review');
    await wait(a,"document.body.textContent.includes('4.0/5 from 1 public rating')",'private rating excluded from aggregate');
    await b.send('Page.reload');await reviewReady(b);if(await b.eval("document.body.textContent.includes('This opinion stays private')"))throw new Error('Private review exposed to other reader');
    await click(b,'Delete my review');await wait(b,"document.body.textContent.includes('No public ratings yet')",'delete own review');
    await navigate(a,'/bookshelf');await wait(a,"document.body.textContent.includes('My Bookshelf')",'return to shelf');await click(a,'Currently Reading1');await click(a,'Update');await value(a,'.shelf-editor select','READ');await click(a,'Save reading record');await wait(a,"!document.querySelector('.shelf-editor')",'complete book');
    await navigate(b,'/community');await click(b,'Community feed');await wait(b,"document.body.textContent.includes('finished reading')",'completion feed');
    await click(a,'Read2');await click(a,'Make private',"[...document.querySelectorAll('.shelf-card')].find(e=>e.textContent.includes('Shared Reading Journey'))");await wait(a,"document.querySelectorAll('.shelf-visibility small').length===2 && [...document.querySelectorAll('.shelf-visibility small')].every(e=>e.textContent==='Private shelf entry')",'visibility withdrawal');
    await click(b,'Refresh feed');await wait(b,"document.body.textContent.includes('Your following feed is quiet')",'private status removed from feed');
    await click(a,'Make public',"[...document.querySelectorAll('.shelf-card')].find(e=>e.textContent.includes('Shared Reading Journey'))");await click(b,'Refresh feed');await wait(b,"document.body.textContent.includes('Your following feed is quiet')",'no withdrawn history resurfacing');
    await navigate(a,'/community/readers');await wait(a,"document.body.textContent.includes('Readers you might connect with') && document.body.textContent.includes('@social_bob_eval')",'overlap recommendation');
    await navigate(b,'/readers/social_alice_eval');await wait(b,"document.body.textContent.includes('Unfollow')",'reader profile');await click(b,'Unfollow');await wait(b,"document.body.textContent.includes('0 followers')",'unfollow count');
    await b.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});if(!await b.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Mobile public profile overflow');
    if(!await b.eval("document.querySelector('.mobile-nav a[href=\"#/community\"]').classList.contains('is-active')"))throw new Error('Public reader profile lost Community navigation context');
    await mkdir(new URL('../../logs/',import.meta.url),{recursive:true});await writeFile(new URL('../../logs/social-profile-mobile.png',import.meta.url),Buffer.from((await b.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
    await navigate(b,`/books/${fixture.book_id}`);await reviewReady(b);if(!await b.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Mobile review overflow');
    await b.eval("window.scrollTo(0,document.querySelector('.book-reviews').offsetTop-90)");
    await writeFile(new URL('../../logs/social-reviews-mobile.png',import.meta.url),Buffer.from((await b.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
    if(pages.some(page=>page.errors.length))throw new Error(JSON.stringify(pages.flatMap(page=>page.errors)));
    const report={passed:true,readers:2,http:'real',database:'disposable PostgreSQL',provider_calls:0,checks:['profile/bio','public shelf projection','follow/unfollow persistence','opt-in/no backfill','cross-reader feed/completion','Everyone pagination','ratings/review edit/delete','safe text rendering','likes/comments ownership','private aggregate exclusion','visibility withdrawal','reader overlap','390px layout']};
    await writeFile(new URL('../../logs/social-browser-evaluation.json',import.meta.url),JSON.stringify(report,null,2));console.log('Community multi-user browser: PASS '+JSON.stringify(report));
  }finally{for(const page of pages){page.socket.close();await page.dispose();}}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
