const browserUrl = process.env.BOOKAROUND_BROWSER_URL || "http://127.0.0.1:9222";
const appUrl = process.env.BOOKAROUND_APP_URL || "http://127.0.0.1:5173";
const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

class Devtools {
  constructor(url) {
    this.socket = new WebSocket(url); this.id = 0; this.pending = new Map(); this.events = [];
    this.ready = new Promise((resolve, reject) => { this.socket.onopen = resolve; this.socket.onerror = reject; });
    this.socket.onmessage = ({ data }) => { const message = JSON.parse(data); if (!message.id) { this.events.push(message); return; } const pending = this.pending.get(message.id); if (!pending) return; this.pending.delete(message.id); if (message.error) pending.reject(new Error(message.error.message)); else pending.resolve(message.result); };
  }
  async send(method, params = {}) { await this.ready; const id = ++this.id; const result = new Promise((resolve, reject) => this.pending.set(id, { resolve, reject })); this.socket.send(JSON.stringify({ id, method, params })); return result; }
  async eval(expression) { const result = await this.send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }); if (result.exceptionDetails) throw new Error(result.exceptionDetails.text); return result.result.value; }
  close() { this.socket.close(); }
}

async function waitFor(devtools, expression, label, timeout = 10000) {
  const started = Date.now();
  while (Date.now() - started < timeout) { if (await devtools.eval(expression)) return; await delay(100); }
  const events = devtools.events.filter((event) => event.method === 'Runtime.exceptionThrown' || event.method === 'Runtime.consoleAPICalled');
  throw new Error(`Timed out waiting for ${label}:\n${await devtools.eval("location.href+'\\n'+document.documentElement.outerHTML.slice(0,1000)")}\n${JSON.stringify(events.slice(-3))}`);
}
const q = JSON.stringify;
async function click(devtools, text) { const found = await devtools.eval(`(() => { const e=[...document.querySelectorAll('button,a')].find(x=>x.textContent.includes(${q(text)})); if(!e)return false;e.click();return true })()`); if (!found) throw new Error(`Missing control: ${text}`); }
async function search(devtools, message) {
  await devtools.eval(`(() => { const e=document.querySelector('#discovery-query'); const s=Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set;s.call(e,${q(message)});e.dispatchEvent(new Event('input',{bubbles:true})); })()`);
  await click(devtools, "Discover books").catch(() => click(devtools, "Refine recommendations"));
}

async function keyboardRegression(d) {
  await d.eval(`(() => { const e=document.querySelector('#discovery-query'); e.focus(); Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(e,'keyboard query'); e.dispatchEvent(new Event('input',{bubbles:true})); })()`);
  await d.send('Input.dispatchKeyEvent', { type:'keyDown', key:'End', code:'End', windowsVirtualKeyCode:35 });
  await d.send('Input.dispatchKeyEvent', { type:'keyDown', key:'Enter', code:'Enter', windowsVirtualKeyCode:13, modifiers:8, text:'\r' });
  await d.send('Input.dispatchKeyEvent', { type:'keyUp', key:'Enter', code:'Enter', windowsVirtualKeyCode:13, modifiers:8 });
  if (!await d.eval("document.querySelector('#discovery-query').value.includes('\\n') && window.__discoveryRequests.length===0")) throw new Error('Shift+Enter failed to insert a newline without submitting');
  await d.eval("document.querySelector('#discovery-query').dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',bubbles:true,isComposing:true}))");
  if (await d.eval('window.__discoveryRequests.length')) throw new Error('IME Enter submitted before composition ended');
  await d.send('Input.dispatchKeyEvent', { type:'keyDown', key:'Enter', code:'Enter', windowsVirtualKeyCode:13, text:'\r' });
  await d.send('Input.dispatchKeyEvent', { type:'keyUp', key:'Enter', code:'Enter', windowsVirtualKeyCode:13 });
  // Exercise repeated submit events while a response is pending.
  await d.eval("document.querySelector('.discovery-composer').requestSubmit(); document.querySelector('.discovery-composer').requestSubmit()");
  await waitFor(d, "document.querySelectorAll('.discovery-card').length===2", 'keyboard search response');
  if (await d.eval('window.__discoveryRequests.length!==1')) throw new Error('Keyboard submit created duplicate requests');
  if (await d.eval("window.__discoveryRequests[0].message!=='keyboard query'")) throw new Error('Keyboard and button request payloads differ');
  await click(d, 'New conversation');
  await d.eval('window.__discoveryRequests=[]');
}

const injected = `(() => {
  localStorage.setItem('bookaround_access_token','phase-d-test-token');
  const json=(value,status=200)=>Promise.resolve(new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}}));
  const intent=(type='discovery',extra={})=>({intent_type:type,semantic_query:'books',reference_books:[],interests:[],genres:[],language:null,subject:null,available_only:null,max_distance_km:null,max_fee:null,publication_year_from:null,publication_year_to:null,clear_constraints:[],unsupported_constraints:[],needs_clarification:false,clarification_question:null,...extra});
  const book=(id,title,available=1)=>({book_id:id,title,authors:['Test Author'],description:'Grounded catalogue metadata.',subjects:['Fiction'],isbn_10:null,isbn_13:id===101?'9780441172719':null,cover_url:null,publication_year:1965,languages:['eng'],external_source_id:'OL'+id,metadata_source:'OPEN_LIBRARY',availability:{available_copy_count:available,min_fee:available?40:null,nearest_distance_km:available?2.4:null},ranking:{rrf_score:1}});
  const recommendation=(b,explanation='A grounded match for your request.')=>({book:b,explanation,grounding_evidence:['Catalogue metadata']});
  window.__discoveryRequests=[]; window.__retryFailed=false;
  window.fetch=async(input,options={})=>{
    const url=String(input); const path=new URL(url,location.origin).pathname;
    if(path.endsWith('/auth/me')) return json({user_id:77,name:'Phase D Reader',username:'phase_d',email:'reader@example.com',latitude:12.97,longitude:77.59,location_name:'Bengaluru'});
    if(path.endsWith('/discovery/conversation')) {
      const body=JSON.parse(options.body); window.__discoveryRequests.push(body); const message=body.message.toLowerCase();
      if(message.includes('keyboard query')) await new Promise(resolve=>setTimeout(resolve,500));
      if(message.includes('temporary error') && !window.__retryFailed){window.__retryFailed=true;return json({detail:'Discovery is temporarily unavailable.'},503)}
      if(message.includes('nothing matches')) return json({response_message:'No catalogue matches were found.',intent:intent(),retrieval_mode:'hybrid',recommendations:[],unsupported_constraints:[],used_personalization:false,metrics:{}});
      if(message.includes('हिंदी')) return json({response_message:'ये वास्तविक कैटलॉग सुझाव हैं।',intent:intent('discovery',{language:'hi'}),retrieval_mode:'hybrid',recommendations:[recommendation(book(103,'गोदान',0),'हिंदी साहित्य के लिए एक प्रासंगिक विकल्प।')],unsupported_constraints:[],used_personalization:false,metrics:{}});
      if(message.includes('cheaper')) return json({response_message:'I refined the earlier matches.',intent:intent('follow_up',{max_fee:50,available_only:true}),retrieval_mode:'hybrid',recommendations:[recommendation(book(101,'Dune'))],unsupported_constraints:['signed first edition'],used_personalization:false,metrics:{}});
      const exact=message.includes('9780441172719')||message.includes('dune');
      return json({response_message:exact?'I found this exact catalogue match.':'Here are grounded recommendations.',intent:intent(exact?'exact_lookup':'discovery'),retrieval_mode:exact?'keyword':'hybrid',recommendations:[recommendation(book(101,'Dune')),recommendation(book(102,'The Left Hand of Darkness',0))],unsupported_constraints:[],used_personalization:false,metrics:{}});
    }
    if(path.endsWith('/books/101')) return json(book(101,'Dune'));
    if(path.endsWith('/books/101/copies')) return json([{copy_id:501,status:'AVAILABLE',condition:'GOOD',pickup_locality:'Indiranagar',distance_km:2.4,lending_days:14,fee:40}]);
    return json({detail:'Unexpected test request: '+path},404);
  };
})()`;

async function main() {
  const created = await fetch(`${browserUrl}/json/new?about:blank`, { method: "PUT" });
  if (!created.ok) throw new Error(`Unable to create browser page: ${created.status}`);
  const page = await created.json(); const devtools = new Devtools(page.webSocketDebuggerUrl);
  try {
    await devtools.send("Page.enable"); await devtools.send("Runtime.enable");
    await devtools.send("Page.addScriptToEvaluateOnNewDocument", { source: injected });
    await devtools.send("Page.navigate", { url: `${appUrl}/#/discover` });
    await delay(500);
    await waitFor(devtools, "document.body.textContent.includes('What should you read next?')", "discovery page");
    await keyboardRegression(devtools);
    await click(devtools, "A thoughtful science-fiction");
    await waitFor(devtools, "document.body.textContent.includes('The Left Hand of Darkness')", "initial recommendations");
    if (!(await devtools.eval("document.body.textContent.includes('Catalogue only') && document.body.textContent.includes('From ₹40')"))) throw new Error("Availability and fee presentation failed");
    await search(devtools, "Only available and cheaper, but a signed first edition");
    await waitFor(devtools, "document.body.textContent.includes('Up to ₹50') && document.body.textContent.includes('signed first edition')", "follow-up constraints");
    const followup = await devtools.eval("window.__discoveryRequests.at(-1)");
    if (!followup.previous_intent || followup.context.length > 6 || followup.context.length === 0) throw new Error("Bounded follow-up context was not sent");
    await click(devtools, "New conversation");
    if (await devtools.eval("!!document.querySelector('.discovery-card')")) throw new Error("Reset retained recommendations");
    await search(devtools, "9780441172719");
    await waitFor(devtools, "document.body.textContent.includes('exact catalogue match')", "exact lookup");
    await click(devtools, "New conversation"); await search(devtools, "हिंदी में उपन्यास सुझाइए");
    await waitFor(devtools, "document.body.textContent.includes('गोदान') && document.body.textContent.includes('वास्तविक कैटलॉग')", "multilingual rendering");
    await click(devtools, "New conversation"); await search(devtools, "nothing matches");
    await waitFor(devtools, "document.body.textContent.includes('No matching books yet')", "empty state");
    await click(devtools, "New conversation"); await search(devtools, "temporary error");
    await waitFor(devtools, "document.body.textContent.includes('temporarily unavailable')", "provider error"); await click(devtools, "Try again");
    await waitFor(devtools, "document.body.textContent.includes('Here are grounded recommendations')", "retry recovery");
    await click(devtools, "View & borrow");
    await waitFor(devtools, "document.querySelector('.book-detail-head h1')?.textContent==='Dune'", "book details navigation"); await click(devtools, "Request");
    await waitFor(devtools, "document.body.textContent.includes('Choose your reading dates')", "borrowing dialog");
    await devtools.send("Emulation.setDeviceMetricsOverride", { width: 390, height: 844, deviceScaleFactor: 1, mobile: true });
    await devtools.eval("window.location.hash='/discover'");
    await waitFor(devtools, "document.body.textContent.includes('What should you read next?')", "mobile discovery page");
    const mobileLayout = await devtools.eval("getComputedStyle(document.querySelector('.discovery-composer')).gridTemplateColumns.split(' ').length===1 && document.documentElement.scrollWidth<=window.innerWidth");
    if (!mobileLayout) throw new Error("Discovery layout overflowed or did not collapse on mobile");
    console.log("Discovery browser: PASS (Enter, Shift+Enter, IME, duplicate suppression, initial/follow-up, exact, multilingual, unavailable, empty, retry, borrow navigation, mobile)");
  } finally { devtools.close(); await fetch(`${browserUrl}/json/close/${page.id}`); }
}

main().catch((error)=>{console.error(error);process.exitCode=1});
