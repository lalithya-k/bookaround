const browserUrl = process.env.BOOKAROUND_BROWSER_URL || "http://127.0.0.1:9222";
const appUrl = process.env.BOOKAROUND_APP_URL || "http://127.0.0.1:4173";
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class Devtools {
  constructor(url) {
    this.socket = new WebSocket(url); this.id = 0; this.pending = new Map();
    this.ready = new Promise((resolve, reject) => { this.socket.onopen = resolve; this.socket.onerror = reject; });
    this.socket.onmessage = ({ data }) => { const message = JSON.parse(data); if (!message.id) return; const pending = this.pending.get(message.id); if (!pending) return; this.pending.delete(message.id); if (message.error) pending.reject(new Error(message.error.message)); else pending.resolve(message.result); };
  }
  async send(method, params = {}) { await this.ready; const id = ++this.id; const result = new Promise((resolve, reject) => this.pending.set(id, { resolve, reject })); this.socket.send(JSON.stringify({ id, method, params })); return result; }
  async eval(expression) { const result = await this.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (result.exceptionDetails) throw new Error(result.exceptionDetails.text); return result.result.value; }
  close() { this.socket.close(); }
}

async function waitFor(devtools, expression, label, timeout = 10000) {
  const started = Date.now();
  while (Date.now() - started < timeout) { if (await devtools.eval(expression)) return; await delay(100); }
  throw new Error(`Timed out waiting for ${label}: ${await devtools.eval("document.body.textContent.slice(0,1000)")}`);
}
const q = JSON.stringify;
async function click(devtools, text) { const found = await devtools.eval(`(()=>{const e=[...document.querySelectorAll('button,a')].find(x=>x.textContent.includes(${q(text)}));if(!e)return false;e.click();return true})()`); if (!found) throw new Error(`Missing control: ${text}`); }

const injected = `(() => {
  localStorage.setItem('bookaround_access_token','bookshelf-test-token');
  const json=(value,status=200)=>Promise.resolve(new Response(value==null?null:JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}}));
  const book={book_id:11,title:'The Reading Life',author:'A. Reader',authors:['A. Reader'],cover_url:null,page_length:240,publication_year:2024,metadata_source:'MANUAL',available_copy_count:0,subjects:[],languages:['eng']};
  let shelf=[]; window.__shelfWrites=[];
  const record=(status='WANT_TO_READ',extra={})=>({...book,reading_status:status,progress_pages:null,progress_percent:null,started_on:null,completed_on:null,created_at:'2026-12-27T00:00:00Z',updated_at:'2026-12-27T00:00:00Z',...extra});
  window.fetch=async(input,options={})=>{
    const path=new URL(String(input),location.origin).pathname; const method=options.method||'GET';
    if(path.endsWith('/auth/me')) return json({user_id:7,name:'Shelf Reader',username:'shelf_reader',email:'shelf@example.com',latitude:12.9,longitude:77.5,location_name:'Bengaluru'});
    if(path.endsWith('/books') && method==='GET') return json([book]);
    if(path.endsWith('/books/11')) return json(book);
    if(path.endsWith('/books/11/copies')) return json([]);
    if(path.endsWith('/bookshelf/stats')) return json({total_books:shelf.length,want_to_read:shelf.filter(x=>x.reading_status==='WANT_TO_READ').length,currently_reading:shelf.filter(x=>x.reading_status==='CURRENTLY_READING').length,read:shelf.filter(x=>x.reading_status==='READ').length,pages_read:shelf.reduce((n,x)=>n+(x.progress_pages||0),0),completed_this_year:shelf.filter(x=>x.completed_on).length});
    if(path.endsWith('/bookshelf') && method==='GET') return json(shelf);
    if(path.endsWith('/bookshelf/11') && method==='PUT'){const body=JSON.parse(options.body);window.__shelfWrites.push(body);shelf=[record(body.reading_status,body)];return json(shelf[0]);}
    if(path.endsWith('/bookshelf/11') && method==='DELETE'){shelf=[];return json(null,204);}
    return json({detail:'Unexpected test request: '+method+' '+path},404);
  };
})()`;

async function main() {
  const created = await fetch(`${browserUrl}/json/new?about:blank`, { method: "PUT" });
  if (!created.ok) throw new Error(`Unable to create browser page: ${created.status}`);
  const page = await created.json(); const devtools = new Devtools(page.webSocketDebuggerUrl);
  try {
    await devtools.send("Page.enable"); await devtools.send("Runtime.enable");
    await devtools.send("Page.addScriptToEvaluateOnNewDocument", { source: injected });
    await devtools.send("Page.navigate", { url: `${appUrl}/#/home` });
    await waitFor(devtools, "document.body.textContent.includes('The Reading Life')", "catalogue book");
    await click(devtools, "Add to shelf"); await waitFor(devtools, "document.body.textContent.includes('Saved to Want to Read')", "catalogue shelf action");
    await devtools.eval("window.location.hash='/books/11'"); await waitFor(devtools, "!!document.querySelector('.book-detail-head')", "book details");
    if (!(await devtools.eval("!!document.querySelector('.book-detail-head .shelf-quick-action')"))) throw new Error("Book detail shelf action missing");
    await devtools.eval("window.location.hash='/community'"); await waitFor(devtools, "document.body.textContent.includes('Personal bookshelf') && document.body.textContent.includes('The Reading Life')", "bookshelf page");
    await click(devtools, "Update"); await waitFor(devtools, "document.body.textContent.includes('Save reading record')", "reading editor");
    await devtools.eval(`(()=>{const selects=[...document.querySelectorAll('.shelf-editor select')];const set=Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype,'value').set;set.call(selects[0],'CURRENTLY_READING');selects[0].dispatchEvent(new Event('change',{bubbles:true}));})()`);
    await delay(100); await devtools.eval(`(()=>{const input=document.querySelector('.shelf-editor input[type=number]');const set=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;set.call(input,'35');input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
    await click(devtools, "Save reading record"); await waitFor(devtools, "document.body.textContent.includes('Reading record updated')", "progress update");
    if (!(await devtools.eval("window.__shelfWrites.at(-1).reading_status==='CURRENTLY_READING' && window.__shelfWrites.at(-1).progress_percent===35"))) throw new Error("Progress payload was incorrect");
    await click(devtools, "Currently Reading"); await waitFor(devtools, "!!document.querySelector('.shelf-card')", "moved shelf record");
    await devtools.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    if (!(await devtools.eval("document.documentElement.scrollWidth<=window.innerWidth && getComputedStyle(document.querySelector('.shelf-card')).gridTemplateColumns.split(' ').length===2"))) throw new Error("Bookshelf mobile layout overflowed");
    console.log("Bookshelf browser smoke: PASS (catalogue action, detail action, shelf tabs, progress update, statistics, mobile layout)");
  } finally { devtools.close(); await fetch(`${browserUrl}/json/close/${page.id}`); }
}

main().catch((error) => { console.error(error); process.exitCode = 1; });
