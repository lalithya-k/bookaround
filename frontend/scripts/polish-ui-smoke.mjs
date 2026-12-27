// Product regression at the HTTP boundary; real DOM, keyboard and React lifecycle.
const browserUrl = process.env.BOOKAROUND_BROWSER_URL || 'http://127.0.0.1:9223';
const appUrl = process.env.BOOKAROUND_APP_URL || 'http://127.0.0.1:4173';
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
class Devtools {
  constructor(url) {
    this.socket = new WebSocket(url); this.id = 0; this.pending = new Map(); this.errors = [];
    this.ready = new Promise((resolve, reject) => { this.socket.onopen = resolve; this.socket.onerror = reject; });
    this.socket.onmessage = ({ data }) => {
      const result = JSON.parse(data);
      if (!result.id) { if (result.method === 'Runtime.exceptionThrown') this.errors.push(result); return; }
      const request = this.pending.get(result.id); this.pending.delete(result.id);
      if (result.error) request.reject(new Error(result.error.message)); else request.resolve(result.result);
    };
  }
  async send(method, params = {}) { await this.ready; const id = ++this.id; const promise = new Promise((resolve, reject) => this.pending.set(id, { resolve, reject })); this.socket.send(JSON.stringify({ id, method, params })); return promise; }
  async eval(expression) { const result = await this.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true }); if (result.exceptionDetails) throw new Error(JSON.stringify(result.exceptionDetails)); return result.result.value; }
}
async function wait(d, expression, label) {
  const start = Date.now(); while (Date.now() - start < 12000) { if (await d.eval(expression)) return; await delay(50); }
  throw new Error(`Waiting for ${label}: ${await d.eval('document.body.textContent.slice(-1800)')}`);
}
async function value(d, selector, text) {
  await d.eval(`(() => { const e=document.querySelector(${JSON.stringify(selector)}); const prototype=e.tagName==='TEXTAREA'?HTMLTextAreaElement.prototype:HTMLInputElement.prototype; Object.getOwnPropertyDescriptor(prototype,'value').set.call(e,${JSON.stringify(text)}); e.dispatchEvent(new Event('input',{bubbles:true})); })()`);
}
async function click(d, text) { await d.eval(`(() => { const e=[...document.querySelectorAll('button,a')].find(e=>e.textContent.trim()===${JSON.stringify(text)}); if(!e||e.disabled)throw new Error('Missing/enabled control '+${JSON.stringify(text)});e.click(); })()`); }
const injected = `(() => {
  localStorage.setItem('bookaround_access_token','polish-test-token');
  const json=(value,status=200)=>new Response(JSON.stringify(value),{status,headers:{'Content-Type':'application/json'}});
  const book=(id,title)=>({book_id:id,title,author:'Synthetic author',authors:['Synthetic author'],cover_url:title==='Fast Result'?'data:image/svg+xml,%3Csvg xmlns="http://www.w3.org/2000/svg" width="20" height="20"%3E%3Crect width="20" height="20" fill="purple"/%3E%3C/svg%3E':'data:image/png;base64,invalid',available_copy_count:0});
  const loan={loan_id:91,book_id:1,title:'Payment Fixture',status:'ACCEPTED',fee_charged:10,payment_status:'PENDING',requested_start_date:'2026-12-27',requested_end_date:'2026-12-30',has_conversation:false,owner:{user_id:2,name:'Lender',username:'lender'},borrower:{user_id:7,name:'Reader',username:'reader'}};
  window.__requests=[];window.__verify=0;window.__postCopies=0;
  window.fetch=async(input,options={})=>{
    const url=new URL(String(input),location.origin), path=url.pathname;
    window.__requests.push({path,search:url.search,method:options.method||'GET'});
    if(path==='/auth/me'){if(sessionStorage.getItem('me-failure')){sessionStorage.removeItem('me-failure');throw new TypeError('Simulated offline');}return json({user_id:7,name:'Reader',username:'reader',email:'reader@example.com'});}
    if(path==='/books/1')return json(book(1,'Detail fixture'));
    if(path==='/books/1/copies')return json([{copy_id:10,status:'AVAILABLE',condition:'GOOD',fee:0,lending_days:7,distance_km:1,pickup_locality:'Library'}]);
    if(path==='/books'){
      const term=url.searchParams.get('search')||'';
      if(term==='slow')await new Promise(resolve=>setTimeout(resolve,500));
      const offset=Number(url.searchParams.get('offset')||0);
      if(term==='page')return json(offset ? [] : Array.from({length:24},(_,i)=>book(i+1,'Page '+i)));
      return json([book(1,term==='fast'?'Fast Result':term==='slow'?'Stale Result':'Catalogue Book')]);
    }
    if(path==='/copies'){window.__postCopies++;return json({copy_id:2},201);}
    if(path==='/dashboard/requests/outgoing')return json([loan]);
    if(path.startsWith('/dashboard/requests/'))return json([]);
    if(path.startsWith('/dashboard/loans/'))return json({borrowing:[],lending:[]});
    if(path==='/payments/history'||path==='/payments/earnings')return json([]);
    if(path.endsWith('/order'))return json({key_id:'rzp_test_fixture',order_id:'order_fixture',amount:1000,currency:'INR'});
    if(path.endsWith('/verify')){window.__verify++;await new Promise(resolve=>setTimeout(resolve,300));return json({});}
    return json({detail:'Fixture missing '+path},404);
  };
  // Deliberately fail the first script load without depending on external network.
  const append=Node.prototype.appendChild;
  Node.prototype.appendChild=function(node){if(node.dataset?.bookaroundRazorpay){node.src='data:text/javascript,';const result=append.call(this,node);queueMicrotask(()=>node.onerror());return result;}return append.call(this,node);};
})()`;
async function main() {
  const page = await (await fetch(`${browserUrl}/json/new?about:blank`, { method:'PUT' })).json(); const d = new Devtools(page.webSocketDebuggerUrl);
  try {
    await d.send('Page.enable'); await d.send('Runtime.enable'); await d.send('Page.addScriptToEvaluateOnNewDocument', { source:injected });
    await d.send('Page.navigate', { url:`${appUrl}/#/home` });
    await wait(d, "!!document.querySelector('.catalog-card')", 'catalogue');
    await wait(d, "!document.querySelector('.catalog-card .book-cover img')", 'failed cover fallback');
    await value(d, '.search-box input', 'slow'); await click(d, 'Search');
    await value(d, '.search-box input', 'fast'); await click(d, 'Search');
    await wait(d, "document.querySelector('.catalog-card h3')?.textContent==='Fast Result'", 'latest search');
    await wait(d, "document.querySelector('.catalog-card .book-cover img')?.naturalWidth===20", 'cover recovery after URL change');
    await delay(550);
    if (await d.eval("document.querySelector('.catalog-card h3').textContent!=='Fast Result'")) throw new Error('Stale search replaced newer results');
    await value(d, '.search-box input', 'page'); await click(d, 'Search');
    await wait(d, "document.querySelectorAll('.catalog-card').length===24", 'paginated search');
    await value(d, '.search-box input', 'unsent draft'); await click(d, 'Load more books');
    await wait(d, "!document.querySelector('.catalog-load-more')", 'pagination exhausted');
    if (!await d.eval("window.__requests.some(r=>r.search.includes('search=page')&&r.search.includes('offset=24'))")) throw new Error('Pagination used the edited draft');
    await d.eval("location.hash='/books/1'");await wait(d,"!!document.querySelector('.copy-card')",'book detail');await click(d,'Request');
    await wait(d,"document.activeElement?.type==='date'",'dialog initial focus');
    await d.send('Input.dispatchKeyEvent',{type:'keyDown',key:'Tab',code:'Tab',windowsVirtualKeyCode:9,modifiers:8});
    if(!await d.eval("document.activeElement.textContent==='Send request'"))throw new Error('Dialog Shift+Tab escaped the focus trap');
    await d.send('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
    await wait(d,"!document.querySelector('.modal-backdrop')",'dialog Escape close');
    await d.eval("location.hash='/lend'"); await wait(d, "!!document.querySelector('.inline-search input')", 'lending search');
    await value(d, '.inline-search input', 'fast'); await d.eval("document.querySelector('.inline-search input').focus()");
    await d.send('Input.dispatchKeyEvent', { type:'keyDown',key:'Enter',code:'Enter',windowsVirtualKeyCode:13,text:'\r' });
    await d.send('Input.dispatchKeyEvent', { type:'keyUp',key:'Enter',code:'Enter',windowsVirtualKeyCode:13 });
    await wait(d, "document.querySelector('.surface-form select').textContent.includes('Fast Result')", 'lending Enter search');
    if (await d.eval('window.__postCopies!==0')) throw new Error('Catalogue Enter submitted a listing');
    await d.eval("location.hash='/borrow-lend'"); await wait(d, "document.body.textContent.includes('Pay securely')", 'paid loan');
    await click(d,'Pay securely'); await wait(d,"document.body.textContent.includes('Unable to load Razorpay')",'Checkout script failure');
    if (await d.eval("!!document.querySelector('script[data-bookaround-razorpay]')")) throw new Error('Failed Checkout script cannot retry');
    await d.eval(`window.Razorpay=class { constructor(options){this.options=options;} on(){} open(){this.options.handler({razorpay_order_id:'order_fixture',razorpay_payment_id:'pay_fixture',razorpay_signature:'test'});this.options.modal.ondismiss();} close(){} }`);
    await click(d,'Pay securely'); await wait(d,"document.body.textContent.includes('Payment verified')",'verify survives Checkout dismissal');
    if (await d.eval('window.__verify!==1')) throw new Error('Checkout verification was duplicated');
    await d.eval("sessionStorage.setItem('me-failure','1')"); await d.send('Page.reload');
    await wait(d,"document.body.textContent.includes('Retry connection')",'recoverable session restore');
    if(!await d.eval("localStorage.getItem('bookaround_access_token')==='polish-test-token'"))throw new Error('Network failure deleted a valid session');
    await click(d,'Retry connection');await wait(d,"!!document.querySelector('.loan-card')",'session restore retry');
    await d.eval("window.dispatchEvent(new CustomEvent('bookaround-session-expired',{detail:'polish-test-token'}))");
    await wait(d,"!!document.querySelector('.auth-card')",'expired session cleanup');
    await click(d,'Create account');
    if (!await d.eval("document.querySelector('[autocomplete=username]').maxLength===30 && document.querySelector('[autocomplete=new-password]').maxLength===128 && document.body.textContent.includes('3–30 lowercase')")) throw new Error('Registration rules unclear');
    if (d.errors.length) throw new Error(JSON.stringify(d.errors));
    console.log('Product polish browser: PASS (search races, pagination, cover fallback/recovery, dialog keyboard focus/Escape, lending Enter, Checkout load retry/dismissal, session recovery/expiry, validation guidance)');
  } finally { d.socket.close(); await fetch(`${browserUrl}/json/close/${page.id}`); }
}
main().catch(error=>{console.error(error);process.exitCode=1;});
