const browserUrl=process.env.BOOKAROUND_BROWSER_URL||'http://127.0.0.1:9222';
const appUrl=process.env.BOOKAROUND_APP_URL||'http://127.0.0.1:4173';
const delay=ms=>new Promise(resolve=>setTimeout(resolve,ms));
const q=JSON.stringify;
class Devtools {
  constructor(url){this.socket=new WebSocket(url);this.id=0;this.pending=new Map();this.errors=[];this.ready=new Promise((resolve,reject)=>{this.socket.onopen=resolve;this.socket.onerror=reject;});this.socket.onmessage=({data})=>{const m=JSON.parse(data);if(!m.id){if(m.method==='Runtime.exceptionThrown')this.errors.push(m);return;}const p=this.pending.get(m.id);if(!p)return;this.pending.delete(m.id);if(m.error)p.reject(new Error(m.error.message));else p.resolve(m.result);};}
  async send(method,params={}){await this.ready;const id=++this.id;const result=new Promise((resolve,reject)=>this.pending.set(id,{resolve,reject}));this.socket.send(JSON.stringify({id,method,params}));return result;}
  async eval(expression){const r=await this.send('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw new Error(JSON.stringify(r.exceptionDetails));return r.result.value;}
  close(){this.socket.close();}
}
async function waitFor(d,expression,label){const start=Date.now();while(Date.now()-start<10000){if(await d.eval(`!!document.body && (${expression})`))return;await delay(100);}throw new Error(`Timed out: ${label}: ${await d.eval('document.body.textContent.slice(-1500)')}`);}
async function click(d,text){if(!await d.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(x=>x.textContent.trim()===${q(text)});if(!e)return false;e.click();return true})()`))throw new Error(`Missing ${text}`);}

const injected=`(()=>{
 localStorage.setItem('bookaround_access_token','memory-smoke-token');window.confirm=()=>true;
 const json=(value,status=200)=>new Response(value==null?null:JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
 const old='2026-12-01T00:00:00Z';
 const fresh='2026-12-27T00:00:00Z';
 let items=JSON.parse(sessionStorage.getItem('memory-items')||'null')||[
 {memory_id:1,book_id:11,book_title:'Dune',category:'PERSONAL_REFLECTION',text:'I connect the uncertainty in this story with my own decisions about work and family.',source_conversation_id:1,source_exchange_id:1,source_excerpt:'I connect the uncertainty in this story with my own decisions about work and family.',is_edited:false,created_at:old,updated_at:old,last_revisited_at:null},
 {memory_id:2,book_id:12,book_title:'Atomic Habits',category:'KEY_TAKEAWAY',text:'I will leave my book beside the kettle so making tea becomes a cue to read every morning.',source_conversation_id:2,source_exchange_id:2,source_excerpt:'I will leave my book beside the kettle so making tea becomes a cue to read every morning.',is_edited:false,created_at:fresh,updated_at:fresh,last_revisited_at:null}];
 const persist=()=>sessionStorage.setItem('memory-items',JSON.stringify(items));window.__failExtract=false;
 window.fetch=async(input,options={})=>{const url=new URL(String(input),location.origin),path=url.pathname;const bid=url.searchParams.get('book_id');
 if(path.endsWith('/auth/me'))return json({user_id:7,name:'Memory Reader',username:'memory',email:'memory@example.com'});
 if(path.endsWith('/bookshelf'))return json([]);
 if(path.endsWith('/bookshelf/stats'))return json({total_books:0,currently_reading:0,read:0,pages_read:0,completed_this_year:0});
 if(path.endsWith('/reading-memories/suggestions'))return json([]);
 if(path.endsWith('/reading-memories/books'))return json([{book_id:11,title:'Dune',memory_count:items.filter(x=>x.book_id===11).length,pending_exchanges:1},{book_id:12,title:'Atomic Habits',memory_count:items.filter(x=>x.book_id===12).length,pending_exchanges:0}]);
 if(path.endsWith('/reading-memories/remember'))return json(items.filter(x=>x.created_at===old&&!x.last_revisited_at&&(!bid||String(x.book_id)===bid)));
 if(path.endsWith('/reading-memories/extract'))return json(window.__failExtract?{status:'failed',saved_count:0}:{status:'up_to_date',saved_count:0});
 if(path.endsWith('/reading-memories'))return json({items:items.filter(x=>!bid||String(x.book_id)===bid),has_more:false});
 const session=path.match(/reading-memories\\/(\\d+)\\/revisits\\/synthetic-session\\/(reveal|complete)$/);
 if(session){const item=items.find(x=>x.memory_id===Number(session[1]));return json(session[2]==='reveal'?item:{memory:item,schedule_advanced:false,already_completed:false});}
 const match=path.match(/reading-memories\\/(\\d+)(?:\\/(revisit))?$/);
 if(match){const id=Number(match[1]);let item=items.find(x=>x.memory_id===id);if(!item)return json({detail:'Not found'},404);
 if(match[2]){persist();return json({revisit_id:'synthetic-session',memory_id:id,book_id:item.book_id,book_title:item.book_title,prompt:'What stays with you from this book today?',scheduled:false});}
 if(options.method==='PATCH'){const body=JSON.parse(options.body);Object.assign(item,{text:body.text,category:body.category,is_edited:true,updated_at:fresh});persist();return json(item);}
 if(options.method==='DELETE'){items=items.filter(x=>x.memory_id!==id);persist();return json(null,204);}}
 return json({detail:'Unexpected test request '+path},404);
 };
})()`;

async function main(){
 const page=await(await fetch(`${browserUrl}/json/new?about:blank`,{method:'PUT'})).json();const d=new Devtools(page.webSocketDebuggerUrl);
 try{
  await d.send('Page.enable');await d.send('Runtime.enable');await d.send('Page.addScriptToEvaluateOnNewDocument',{source:injected});await d.send('Page.navigate',{url:`${appUrl}/#/bookshelf`});
  await waitFor(d,"document.body.textContent.includes('My Bookshelf')",'shelf');await click(d,'Reading Memories');
  await waitFor(d,"document.body.textContent.includes('Your Reading Memories') && document.body.textContent.includes('Atomic Habits')",'memories');
  await d.eval("location.hash='/memories?book_id=12'");
  await waitFor(d,"location.hash==='#/bookshelf/memories?book_id=12' && document.querySelector('[aria-label=\"Filter memories by book\"]')?.value==='12'",'legacy filtered memories redirect');
  await d.send('Page.reload');
  await waitFor(d,"document.querySelector('[aria-label=\"Filter memories by book\"]')?.value==='12'",'filtered memory reload');
  await d.eval("location.hash='/bookshelf/memories'");
  await waitFor(d,"document.querySelector('.remember-section .memory-card h3')?.textContent==='Dune'",'all memories restored');
  if(!await d.eval("document.body.textContent.includes('Private to you') && document.querySelector('.remember-section .memory-card h3')?.textContent==='Dune'"))throw new Error('Privacy or resurfacing missing');
  await d.eval("(()=>{const e=document.querySelector('[aria-label=\"Filter memories by book\"]');e.value='12';e.dispatchEvent(new Event('change',{bubbles:true}));})()");
  await waitFor(d,"document.querySelectorAll('.memory-card').length===1 && document.querySelector('.memory-card h3').textContent==='Atomic Habits'",'book filter');
  await click(d,'Edit');await waitFor(d,"!!document.querySelector('.memory-editor textarea')",'edit dialog');
  await d.eval(`(()=>{const e=document.querySelector('.memory-editor textarea');Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,${q('I will put my book beside the kettle and read five pages after making my morning tea.')});e.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await click(d,'Save memory');await waitFor(d,"document.body.textContent.includes('read five pages') && !document.querySelector('.memory-editor')",'save edit');
  await click(d,'Revisit now');await waitFor(d,"!!document.querySelector('[aria-label=\"Your revisit reflection\"]')",'recall prompt');
  if(await d.eval("document.querySelector('.memory-source').textContent.includes('read five pages')"))throw new Error('Reflection revealed early');
  await click(d,'Reveal original reflection');await waitFor(d,"!!document.querySelector('.memory-source blockquote')",'reveal');
  if(!await d.eval("document.querySelector('.memory-source details p').textContent.includes('cue to read every morning')"))throw new Error('Original source lost after edit');
  await click(d,'Complete revisit');await waitFor(d,"document.querySelector('.memory-source').textContent.includes('Revisit complete')",'complete');
  await click(d,'Close revisit');await d.send('Page.reload');await waitFor(d,"document.body.textContent.includes('read five pages')",'persistence');
  await d.send('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  if(!await d.eval('document.documentElement.scrollWidth<=window.innerWidth'))throw new Error('Mobile overflow');
  await d.eval("(()=>{const e=document.querySelector('[aria-label=\"Filter memories by book\"]');e.value='11';e.dispatchEvent(new Event('change',{bubbles:true}));})()");
  await waitFor(d,"document.querySelector('.memory-card h3')?.textContent==='Dune'",'fiction filter');await d.eval('window.__failExtract=true');await click(d,'Find meaningful moments');
  await waitFor(d,"document.body.textContent.includes('Your conversation is saved')",'extraction failure');
  await d.eval("(()=>{const e=document.querySelector('[aria-label=\"Filter memories by book\"]');e.value='12';e.dispatchEvent(new Event('change',{bubbles:true}));})()");
  await waitFor(d,"document.querySelectorAll('.memory-card').length===1 && document.querySelector('.memory-card h3').textContent==='Atomic Habits'",'delete book');await click(d,'Delete');
  await waitFor(d,"document.body.textContent.includes('No reading memories yet')",'delete empty state');
  if(d.errors.length)throw new Error(JSON.stringify(d.errors));
  console.log('Reading Memories browser smoke: PASS (shelf entry, privacy, books, resurfacing, edit, source, persistence, failures, delete, mobile)');
 }finally{d.close();await fetch(`${browserUrl}/json/close/${page.id}`);}
}
main().catch(error=>{console.error(error);process.exitCode=1;});
