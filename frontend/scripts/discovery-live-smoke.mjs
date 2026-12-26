// Uses the real running API and Sarvam; token is passed only in process memory.
import { writeFile, mkdir } from 'node:fs/promises';
const token = process.env.BOOKAROUND_TEST_TOKEN;
if (!token) throw new Error('BOOKAROUND_TEST_TOKEN is required');
const browser = process.env.BOOKAROUND_BROWSER_URL || 'http://127.0.0.1:9222';
const app = process.env.BOOKAROUND_APP_URL || 'http://127.0.0.1:5173';
const phase = process.env.BOOKAROUND_EVAL_PHASE || 'live';
if (!/^[a-z0-9-]+$/i.test(phase)) throw new Error('Invalid phase label');
const page = await (await fetch(`${browser}/json/new?about:blank`, {method:'PUT'})).json();
const socket = new WebSocket(page.webSocketDebuggerUrl);
await new Promise((resolve,reject)=>{socket.onopen=resolve;socket.onerror=reject});
let id=0; const pending=new Map();
socket.onmessage=({data})=>{const m=JSON.parse(data);const p=pending.get(m.id);if(p){pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result)}};
const send=(method,params={})=>new Promise((resolve,reject)=>{const n=++id;pending.set(n,{resolve,reject});socket.send(JSON.stringify({id:n,method,params}))});
const evaluate=async(expression)=>{const r=await send('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw new Error(r.exceptionDetails.text);return r.result.value};
const pause=(ms)=>new Promise(r=>setTimeout(r,ms));
const wait=async(expression)=>{const start=Date.now();while(Date.now()-start<150000){if(await evaluate(expression))return;await pause(200)}throw new Error('UI timed out')};
try {
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride',{width:1280,height:1000,deviceScaleFactor:1,mobile:false});
  await send('Page.addScriptToEvaluateOnNewDocument',{source:`localStorage.setItem('bookaround_access_token',${JSON.stringify(token)})`});
  await send('Page.navigate',{url:app+'/#/discover'});
  await wait(`!!document.querySelector('#discovery-query')`);
  const reports=[];
  for(const [index,message] of ['What should I read next?', 'I have had a rough week and want something hopeful', 'Something more adventurous please', 'मुझे अपनी आदतें बेहतर बनानी हैं, क्या पढ़ूँ?'].entries()) {
    if(index!==2)await evaluate(`[...document.querySelectorAll('button')].find(e=>e.textContent==='New conversation').click()`);
    await evaluate(`(()=>{const e=document.querySelector('#discovery-query');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,${JSON.stringify(message)});e.dispatchEvent(new Event('input',{bubbles:true}))})()`);
    await pause(50);
    await evaluate(`document.querySelector('.discovery-composer').requestSubmit()`);
    await wait(`!document.querySelector('#discovery-query').disabled`);
    const initialError = await evaluate(`document.querySelector('.discovery-error')?.innerText`);
    if(initialError) {
      await evaluate(`[...document.querySelectorAll('button')].find(e=>e.textContent==='Try again').click()`);
      await pause(100);
      await wait(`!document.querySelector('#discovery-query').disabled`);
    }
    reports.push({...await evaluate(`({cards:document.querySelectorAll('.discovery-card').length,response:document.querySelector('.discovery-response')?.innerText,error:document.querySelector('.discovery-error')?.innerText,titles:[...document.querySelectorAll('.discovery-card h3')].map(e=>e.textContent)})`),initial_error:initialError});
  }
  await mkdir('../logs',{recursive:true});
  const screenshot=await send('Page.captureScreenshot',{format:'png'});
  await writeFile(`../logs/discovery-${phase}.png`,Buffer.from(screenshot.data,'base64'));
  await writeFile(`../logs/discovery-ui-${phase}.json`,JSON.stringify(reports,null,2));
  console.log(JSON.stringify({phase,ui:reports}));
  if(phase!=='before' && reports.some(r=>r.error||!r.cards)) {console.error('Live UI failed to recommend books');process.exitCode=1}
} finally {socket.close();await fetch(`${browser}/json/close/${page.id}`)}
