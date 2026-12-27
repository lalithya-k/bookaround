// Real Chromium MediaRecorder/WebAudio conversion and audio playback; deterministic HTTP boundary.
import { mkdir, writeFile } from 'node:fs/promises';
const browserUrl=process.env.BOOKAROUND_BROWSER_URL || 'http://127.0.0.1:9222';
const appUrl=process.env.BOOKAROUND_APP_URL || 'http://127.0.0.1:4173';
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
class Devtools {
  constructor(url){this.socket=new WebSocket(url);this.id=0;this.pending=new Map();this.errors=[];this.ready=new Promise((resolve,reject)=>{this.socket.onopen=resolve;this.socket.onerror=reject;});this.socket.onmessage=({data})=>{const m=JSON.parse(data);if(!m.id){if(m.method==='Runtime.exceptionThrown')this.errors.push(m);return;}const p=this.pending.get(m.id);this.pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result);};}
  async send(method,params={}){await this.ready;const id=++this.id;const promise=new Promise((resolve,reject)=>this.pending.set(id,{resolve,reject}));this.socket.send(JSON.stringify({id,method,params}));return promise;}
  async eval(expression){const r=await this.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true,userGesture:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
}
async function wait(d,expression,label){const start=Date.now();while(Date.now()-start<12000){if(await d.eval(expression))return;await delay(100);}throw new Error(`Waiting for ${label}: ${await d.eval('document.body.textContent.slice(-2200)')}`);}
async function click(d,label){if(!await d.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(e=>e.textContent.trim()===${JSON.stringify(label)});if(!e)return false;e.click();return true;})()`))throw new Error('Missing '+label);}
async function type(d,selector,text){await d.eval(`(()=>{const e=document.querySelector(${JSON.stringify(selector)});Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,${JSON.stringify(text)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);}
const injected=`(()=>{
  localStorage.setItem('bookaround_access_token','voice-browser-test');
  const json=(v,status=200)=>new Response(JSON.stringify(v),{status,headers:{'Content-Type':'application/json'}});
  const book={book_id:11,title:'Reading Voice Journey',authors:['Synthetic Author'],reading_status:'CURRENTLY_READING',progress_percent:20};
  const memory={memory_id:31,book_id:11,book_title:book.title,category:'KEY_TAKEAWAY',text:'Keeping my book next to my tea will help me read a few pages every morning.',created_at:'2026-12-01T00:00:00Z',updated_at:'2026-12-01T00:00:00Z'};
  let exchanges=[],revision=0;window.__sttCalls=0;window.__ttsCalls=0;window.__messages=[];window.__sttFail=true;window.__ttsFail=true;window.__denied=true;
  const play=HTMLMediaElement.prototype.play;HTMLMediaElement.prototype.play=function(){if(window.__blockPlay){window.__blockPlay=false;return Promise.reject(new DOMException('Gesture required','NotAllowedError'));}return play.call(this);};
  const capture=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia=async(...args)=>{if(window.__denied)throw new DOMException('Denied','NotAllowedError');const stream=await capture(...args);window.__tracks=stream.getTracks();if(window.__waitPermission)await new Promise(resolve=>{window.__allow=resolve;});return stream;};
  if(sessionStorage.getItem('voice-unsupported'))Object.defineProperty(window,'MediaRecorder',{value:undefined,configurable:true});
  const wav=()=>{const a=new Uint8Array(320044),v=new DataView(a.buffer);const s=(o,t)=>[...t].forEach((c,i)=>v.setUint8(o+i,c.charCodeAt(0)));s(0,'RIFF');v.setUint32(4,320036,true);s(8,'WAVE');s(12,'fmt ');v.setUint32(16,16,true);v.setUint16(20,1,true);v.setUint16(22,1,true);v.setUint32(24,16000,true);v.setUint32(28,32000,true);v.setUint16(32,2,true);v.setUint16(34,16,true);s(36,'data');v.setUint32(40,320000,true);let b='';for(let i=0;i<a.length;i+=8192)b+=String.fromCharCode(...a.subarray(i,i+8192));return btoa(b);};
  window.fetch=async(input,options={})=>{
    const path=new URL(String(input),location.origin).pathname;
    if(path.endsWith('/auth/me'))return json({user_id:7,name:'Voice Reader',username:'voice',email:'voice@example.com'});
    if(path.endsWith('/companion/messages')){const b=JSON.parse(options.body);window.__messages.push(b.message);const item={exchange_id:++revision,user_message:b.message,assistant_message:'What small change could help you make time for reading?',familiarity:'uncertain'};exchanges.push(item);return json({revision,exchange:item});}
    if(path.endsWith('/companion'))return json({book,revision,exchanges,starters:[],has_more:false,source_notice:'Synthetic voice test.'});
    if(path.endsWith('/reading-voice/transcribe')){window.__sttCalls++;const file=options.body.get('file');const a=await file.arrayBuffer();const v=new DataView(a);if(v.getUint32(24,true)!==16000 || v.getUint16(22,true)!==1 || a.byteLength<=44)throw new Error('Recorder did not produce PCM WAV');window.__uploadedBytes=a.byteLength;if(window.__sttFail){window.__sttFail=false;return json({detail:'Speech provider unavailable; retry transcription.'},503);}return json({transcript:'Reading a few pages every morning matters to me.',language_code:'en-IN'});}
    if(path.endsWith('/reading-voice/synthesize')){window.__ttsCalls++;window.__lastTts=JSON.parse(options.body);if(window.__ttsFail){window.__ttsFail=false;return json({detail:'Speech provider unavailable; retry Listen.'},503);}return json({audio:wav(),content_type:'audio/wav',provider_calls:1,cached:false});}
    if(path.endsWith('/reading-memories/books'))return json([{book_id:11,title:book.title,memory_count:1,pending_exchanges:0}]);
    if(path.endsWith('/reading-memories/suggestions'))return json([]);
    if(path.endsWith('/reading-memories/remember'))return json([memory]);
    if(path.endsWith('/reading-memories'))return json({items:[memory],has_more:false});
    return json({detail:'Unexpected path '+path},404);
  };
})()`;
async function main(){
  const page=await(await fetch(`${browserUrl}/json/new?about:blank`,{method:'PUT'})).json();const d=new Devtools(page.webSocketDebuggerUrl);
  try{
    await d.send('Page.enable');await d.send('Runtime.enable');await d.send('Page.addScriptToEvaluateOnNewDocument',{source:injected});await d.send('Page.navigate',{url:`${appUrl}/#/bookshelf/books/11`});
    await wait(d,"!!document.querySelector('#companion-message')",'companion');
    if(await d.eval("document.querySelector('.voice-auto input').checked"))throw new Error('Autoplay enabled by default');
    await click(d,'Record message');await wait(d,"document.body.textContent.includes('permission was denied')",'permission denial');
    await type(d,'#companion-message','My typed draft');
    await d.eval('window.__denied=false;window.__waitPermission=true');await click(d,'Record again');await wait(d,"!!window.__allow",'pending permission');await click(d,'Cancel recording');await d.eval('window.__allow();window.__waitPermission=false');await wait(d,"window.__tracks.every(t=>t.readyState==='ended')",'cancelled permission tracks');
    await click(d,'Record message');await wait(d,"document.body.textContent.includes('Recording 0s')",'microphone');await delay(1100);await click(d,'Cancel recording');
    if(await d.eval('window.__sttCalls!==0'))throw new Error('Cancelled recording was uploaded');
    await click(d,'Record message');await wait(d,"document.body.textContent.includes('Recording 0s')",'record again');await delay(1100);await click(d,'Stop recording');
    await wait(d,"document.body.textContent.includes('Retry transcription')",'provider error');await click(d,'Retry transcription');await wait(d,"!!document.querySelector('[aria-label=\"Edit transcription\"]')",'editable transcript');
    if(await d.eval('window.__messages.length!==0'))throw new Error('Transcription sent without review');
    await type(d,'[aria-label="Edit transcription"]','I will keep my book next to my morning tea.');await click(d,'Use transcription');
    if(!await d.eval("document.querySelector('#companion-message').value.includes('My typed draft\\nI will keep')"))throw new Error('Typed draft was lost');
    await click(d,'Send message');await wait(d,"document.body.textContent.includes('What small change')",'shared companion pipeline');
    if(await d.eval('window.__ttsCalls!==0'))throw new Error('Unexpected automatic synthesis');
    await click(d,'Listen');await wait(d,"document.body.textContent.includes('retry Listen')",'TTS error');await d.eval('window.__blockPlay=true');await click(d,'Listen');await wait(d,"document.body.textContent.includes('Automatic playback was blocked')",'autoplay policy fallback');await click(d,'Replay');await wait(d,"document.body.textContent.includes('Pause')",'audio playback');
    await delay(350);await click(d,'Pause');const time=await d.eval("document.querySelector('audio').currentTime");await click(d,'Resume');
    await wait(d,"!document.querySelector('audio').paused",'resume');if(!await d.eval(`document.querySelector('audio').currentTime>=${time}`))throw new Error('Resume restarted audio');
    await click(d,'Stop audio');if(!await d.eval("document.querySelector('audio').paused && document.querySelector('audio').currentTime===0"))throw new Error('Stop failed');
    await click(d,'Replay');await wait(d,"!document.querySelector('audio').paused",'replay');if(await d.eval('window.__ttsCalls!==2'))throw new Error('Replay resynthesized unchanged text');
    await d.eval("(()=>{const e=document.querySelector('[aria-label=\"Playback language\"]');e.value='te-IN';e.dispatchEvent(new Event('change',{bubbles:true}));})()");
    await wait(d,"[...document.querySelectorAll('audio')].every(e=>e.paused)",'language change stops previous playback');
    await d.eval("document.querySelector('.voice-auto input').click()");await type(d,'#companion-message','A second reflection');await click(d,'Send message');await wait(d,"window.__ttsCalls===3 && window.__lastTts.language_code==='te-IN'",'optional auto playback uses selected language');
    await d.eval("document.querySelector('.voice-auto input').click()");await wait(d,"[...document.querySelectorAll('audio')].every(e=>e.paused)",'disable auto stops audio');
    await d.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});if(!await d.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Voice mobile overflow');
    await mkdir(new URL('../../logs/',import.meta.url),{recursive:true});await writeFile(new URL('../../logs/reading-voice-mobile.png',import.meta.url),Buffer.from((await d.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
    await d.eval("location.hash='/bookshelf/memories'");await wait(d,"!!document.querySelector('.memory-card')",'memory voice');
    if(!await d.eval("document.querySelectorAll('[aria-label=\"Playback language\"]').length===1 && document.querySelector('[aria-label=\"Playback language\"]').value==='te-IN'"))throw new Error('Shared language preference lost');
    await click(d,'Listen');await wait(d,"window.__lastTts.source_kind==='memory' && window.__lastTts.language_code==='te-IN'",'saved memory synthesis');await wait(d,"!document.querySelector('audio').paused",'memory playback');
    if(!await d.eval('document.documentElement.scrollWidth<=innerWidth'))throw new Error('Memory voice mobile overflow');
    await writeFile(new URL('../../logs/reading-memory-voice-mobile.png',import.meta.url),Buffer.from((await d.send('Page.captureScreenshot',{format:'png'})).data,'base64'));
    await d.eval("sessionStorage.setItem('voice-unsupported','1');location.hash='/bookshelf/books/11'");await d.send('Page.reload');await wait(d,"document.body.textContent.includes('Voice recording is unavailable')",'unsupported browser fallback');
    if(!await d.eval("!document.querySelector('#companion-message').disabled"))throw new Error('Text unavailable without voice');
    if(d.errors.length)throw new Error(JSON.stringify(d.errors));
    console.log('Reading voice browser smoke: PASS (real MediaRecorder/WAV conversion, permission/cancel cleanup, retry, editable transcript, shared send, default-off/optional autoplay, playback/pause/resume/stop/replay/cache, memory audio, unsupported fallback, 390px)');
  }finally{d.socket.close();await fetch(`${browserUrl}/json/close/${page.id}`);}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
