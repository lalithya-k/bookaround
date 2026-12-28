const browserUrl = process.env.BOOKAROUND_BROWSER_URL || "http://127.0.0.1:9222";
const appUrl = process.env.BOOKAROUND_APP_URL || "http://127.0.0.1:4173";
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const q = JSON.stringify;

class Devtools {
  constructor(url) {
    this.socket = new WebSocket(url); this.id = 0; this.pending = new Map(); this.errors = [];
    this.ready = new Promise((resolve, reject) => { this.socket.onopen = resolve; this.socket.onerror = reject; });
    this.socket.onmessage = ({ data }) => { const message = JSON.parse(data); if (!message.id) { if (message.method === "Runtime.exceptionThrown") this.errors.push(message); return; } const pending = this.pending.get(message.id); if (!pending) return; this.pending.delete(message.id); if (message.error) pending.reject(new Error(message.error.message)); else pending.resolve(message.result); };
  }
  async send(method, params = {}) { await this.ready; const id = ++this.id; const result = new Promise((resolve, reject) => this.pending.set(id, { resolve, reject })); this.socket.send(JSON.stringify({ id, method, params })); return result; }
  async eval(expression) { const result = await this.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails)); return result.result.value; }
  close() { this.socket.close(); }
}

async function waitFor(devtools, expression, label, timeout = 10000) {
  const started = Date.now();
  while (Date.now() - started < timeout) { if (await devtools.eval(`!!document.body && (${expression})`)) return; await delay(100); }
  throw new Error(`Timed out waiting for ${label}: ${await devtools.eval("document.body.textContent.slice(-1800)")}`);
}
async function click(devtools, text) { const found = await devtools.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(x=>x.textContent.trim()===${q(text)});if(!e)return false;e.click();return true})()`); if (!found) throw new Error(`Missing control: ${text}`); }
async function type(devtools, message) { await devtools.eval(`(()=>{const e=document.querySelector('#companion-message');const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(e,${q(message)});e.dispatchEvent(new Event('input',{bubbles:true}));})()`); }

const injected = `(() => {
  localStorage.setItem('bookaround_access_token','companion-test-token');
  const json=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
  const book={book_id:11,title:'A Reading Journey',author:'Test Author',authors:['Test Author'],cover_url:null,page_length:240,reading_status:'CURRENTLY_READING',progress_pages:60,progress_percent:null,started_on:null,completed_on:null,created_at:'2026-12-27T00:00:00Z',updated_at:'2026-12-27T00:00:00Z'};
  let saved=JSON.parse(sessionStorage.getItem('companion-smoke-state')||'{"revision":0,"exchanges":[]}');
  const persist=()=>sessionStorage.setItem('companion-smoke-state',JSON.stringify(saved));
  window.__requests=[];window.__failNext=false;
  window.fetch=async(input,options={})=>{
    const path=new URL(String(input),location.origin).pathname;
    if(path.endsWith('/auth/me'))return json({user_id:7,name:'Companion Reader',username:'companion',email:'companion@example.com',latitude:12.9,longitude:77.5});
    if(path.endsWith('/bookshelf'))return json([book]);
    if(path.endsWith('/bookshelf/stats'))return json({total_books:1,want_to_read:0,currently_reading:1,read:0,pages_read:60,completed_this_year:0});
    if(path.endsWith('/reading-memories/suggestions'))return json([]);
    if(path.endsWith('/reading-memories/books'))return json([]);
    if(path.endsWith('/reading-memories'))return json({items:[],has_more:false});
    if(path.endsWith('/companion'))return json({book,book_kind:'fiction',revision:saved.revision,exchanges:saved.exchanges,has_more:false,starters:["Help me reflect on a character's choices so far.","What themes could I pay attention to as I read?"],source_notice:'The companion has no book text. Page progress does not establish chapter boundaries; spoiler-free answers cannot be guaranteed.'});
    if(path.endsWith('/companion/messages')){
      const body=JSON.parse(options.body);window.__requests.push(body);
      await new Promise(resolve=>setTimeout(resolve,450));
      if(window.__failNext){window.__failNext=false;return json({detail:'Companion temporarily unavailable. Please try again.'},503);}
      if(body.expected_revision!==saved.revision)return json({detail:'Conversation changed. Reload it.'},409);
      const item={exchange_id:saved.revision+1,request_id:body.request_id,user_message:body.message,assistant_message:body.message.includes('हिंदी')?'हम इस विचार पर साथ में बात कर सकते हैं।':'Let us explore what stood out to you. <img src=x onerror=alert(1)>',familiarity:'uncertain',created_at:'2026-12-27T00:00:00Z',elapsed_ms:450};
      saved.exchanges.push(item);saved.revision++;persist();return json({exchange:item,revision:saved.revision});
    }
    if(path.endsWith('/companion/reset')){saved={revision:saved.revision+1,exchanges:[]};persist();return json({revision:saved.revision});}
    return json({detail:'Unexpected test request '+path},404);
  };
})()`;

async function main() {
  const created = await fetch(`${browserUrl}/json/new?about:blank`, { method: "PUT" });
  const page = await created.json(); const devtools = new Devtools(page.webSocketDebuggerUrl);
  try {
    await devtools.send("Page.enable"); await devtools.send("Runtime.enable");
    await devtools.send("Page.addScriptToEvaluateOnNewDocument", { source: injected });
    await devtools.send("Page.navigate", { url: `${appUrl}/#/bookshelf` });
    await waitFor(devtools, "[...document.querySelectorAll('[role=tab]')].some(e=>e.textContent==='Currently Reading1')", "loaded bookshelf");
    await click(devtools, "Currently Reading1");
    await waitFor(devtools, "!!document.querySelector('.shelf-card')", "reading shelf");
    await click(devtools, "Reading Companion");
    await waitFor(devtools,"location.hash==='#/bookshelf/books/11'",'canonical companion link');
    await devtools.eval("location.hash='/community/books/11'");
    await waitFor(devtools,"location.hash==='#/bookshelf/books/11' && document.querySelector('.mobile-nav [aria-current=page]')?.textContent==='My Bookshelf'",'legacy companion redirect');
    await waitFor(devtools, "document.body.textContent.includes('What stayed with you?')", "empty companion");
    if (!(await devtools.eval("document.body.textContent.includes('Page 60') && document.body.textContent.includes('Spoiler precautions')"))) throw new Error("Reading progress or spoiler precaution missing");
    await click(devtools, "Help me reflect on a character's choices so far.");
    await waitFor(devtools, "document.body.textContent.includes('Thinking about your reading')", "loading state");
    if (!(await devtools.eval("document.querySelector('#companion-message').disabled"))) throw new Error("Composer not disabled during send");
    await waitFor(devtools, "document.body.textContent.includes('Let us explore')", "assistant response");
    if (await devtools.eval("!!document.querySelector('.companion-message img')")) throw new Error("Assistant HTML was interpreted");
    await devtools.send("Page.reload");
    await waitFor(devtools, "document.body.textContent.includes('Let us explore')", "persisted conversation reload");
    await type(devtools, "हिंदी में बात करें"); await click(devtools, "Send message");
    await waitFor(devtools, "document.body.textContent.includes('हम इस विचार')", "multilingual conversation");
    await devtools.eval("window.__failNext=true"); await type(devtools, "A second idea stayed with me"); await click(devtools, "Send message");
    await waitFor(devtools, "document.body.textContent.includes('temporarily unavailable')", "provider failure");
    await click(devtools, "Send message"); await waitFor(devtools, "window.__requests.length===3 && !document.querySelector('#companion-message').disabled", "retry");
    if (!(await devtools.eval("window.__requests[1].request_id===window.__requests[2].request_id"))) throw new Error("Retry UUID changed");
    await devtools.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    if (!(await devtools.eval("document.documentElement.scrollWidth<=window.innerWidth"))) throw new Error("Mobile companion overflow");
    await click(devtools, "Reset conversation"); await waitFor(devtools, "document.body.textContent.includes('Reset this conversation?')", "reset confirmation");
    await click(devtools, "Delete messages"); await waitFor(devtools, "document.body.textContent.includes('What stayed with you?')", "reset empty state");
    await devtools.send("Page.reload"); await waitFor(devtools, "document.body.textContent.includes('What stayed with you?')", "reset persisted");
    if (devtools.errors.length) throw new Error(JSON.stringify(devtools.errors));
    console.log("Companion browser smoke: PASS (shelf entry, context, starters, loading, persistence, Hindi, safe rendering, retry, reset, mobile)");
  } finally { devtools.close(); await fetch(`${browserUrl}/json/close/${page.id}`); }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
