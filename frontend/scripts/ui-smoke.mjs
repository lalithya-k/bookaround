import { isolatedApiScript } from './isolated-api.mjs';
const browserUrl = process.env.BOOKAROUND_BROWSER_URL || "http://127.0.0.1:9222";
const testApiUrl = process.env.BOOKAROUND_TEST_API_URL;
const appUrl = process.env.BOOKAROUND_APP_URL || "http://127.0.0.1:5173";
const suffix = Date.now().toString(36);
const ownerEmail = `ui-owner-${suffix}@example.com`;
const borrowerEmail = `ui-borrower-${suffix}@example.com`;
const password = "bookaround-ui-test-password";
const title = `UI Journey ${suffix}`;
const pickupLocality = "Central Library";
const pickupDetails = "Meet beside the staffed information desk";

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function createPage() {
  const response = await fetch(`${browserUrl}/json/new?${encodeURIComponent(testApiUrl ? 'about:blank' : appUrl)}`, { method: "PUT" });
  if (!response.ok) throw new Error(`Unable to create browser page: ${response.status}`);
  return response.json();
}

class Devtools {
  constructor(url) {
    this.socket = new WebSocket(url);
    this.nextId = 1;
    this.pending = new Map();
    this.ready = new Promise((resolve, reject) => {
      this.socket.addEventListener("open", resolve);
      this.socket.addEventListener("error", reject);
    });
    this.socket.addEventListener("message", ({ data }) => {
      const message = JSON.parse(data.toString());
      if (!message.id) return;
      const pending = this.pending.get(message.id);
      if (!pending) return;
      this.pending.delete(message.id);
      if (message.error) pending.reject(new Error(message.error.message));
      else pending.resolve(message.result);
    });
  }

  async send(method, params = {}) {
    await this.ready;
    const id = this.nextId++;
    const promise = new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
    this.socket.send(JSON.stringify({ id, method, params }));
    return promise;
  }

  async evaluate(expression) {
    const result = await this.send("Runtime.evaluate", {
      expression,
      awaitPromise: true,
      returnByValue: true,
    });
    if (result.exceptionDetails) throw new Error(result.exceptionDetails.text);
    return result.result.value;
  }

  close() { this.socket.close(); }
}

async function waitFor(devtools, expression, message, timeout = 12000) {
  const started = Date.now();
  while (Date.now() - started < timeout) {
    if (await devtools.evaluate(expression)) return;
    await delay(120);
  }
  const body = await devtools.evaluate(`document.body.innerText.slice(0, 1200)`);
  throw new Error(`Timed out: ${message}\nVisible page:\n${body}`);
}

const quoted = (value) => JSON.stringify(value);

async function clickText(devtools, text) {
  await waitFor(devtools, `[...document.querySelectorAll('button,a')].some(item=>item.textContent.includes(${quoted(text)}))`, `control ${text}`);
  const found = await devtools.evaluate(`(() => {
    const text = ${quoted(text)};
    const element = [...document.querySelectorAll('button, a')]
      .find((item) => item.textContent.trim() === text || item.textContent.includes(text));
    if (!element) return false;
    element.click();
    return true;
  })()`);
  if (!found) throw new Error(`Control not found: ${text}`);
}

async function setField(devtools, label, value) {
  const changed = await devtools.evaluate(`(() => {
    const labelText = ${quoted(label)};
    const value = ${quoted(String(value))};
    const wrapper = [...document.querySelectorAll('label')]
      .find((item) => item.childNodes[0]?.textContent.trim().startsWith(labelText));
    const input = wrapper?.querySelector('input, select, textarea');
    if (!input) return false;
    const setter = Object.getOwnPropertyDescriptor(input.constructor.prototype, 'value').set;
    setter.call(input, value);
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.dispatchEvent(new Event('change', { bubbles: true }));
    return true;
  })()`);
  if (!changed) throw new Error(`Field not found: ${label}`);
}

async function route(devtools, path) {
  await devtools.evaluate(`window.location.hash = ${quoted(path)}`);
  await delay(100);
}

async function register(devtools, { name, username, email }) {
  const opened = await devtools.evaluate(`(() => { const button = document.querySelector('.auth-tabs button:nth-child(2)'); if (!button) return false; button.click(); return true; })()`);
  if (!opened) throw new Error("Registration tab not found");
  await waitFor(devtools, `!![...document.querySelectorAll('label')].find(x => x.textContent.includes('Full name'))`, "registration form");
  await setField(devtools, "Full name", name);
  await setField(devtools, "Username", username);
  await setField(devtools, "Email address", email);
  await setField(devtools, "Password", password);
  await devtools.evaluate(`(() => {
    const originalFetch = window.fetch.bind(window);
    window.fetch = (input, options) => String(input).includes('/locations/search')
      ? Promise.resolve(new Response(JSON.stringify([{ name: 'Bengaluru, Karnataka, 560001, India', latitude: 12.9716, longitude: 77.5946 }]), { status: 200, headers: { 'Content-Type': 'application/json' } }))
      : originalFetch(input, options);
  })()`);
  await setField(devtools, "Locality, city or PIN code", "560001");
  await waitFor(devtools, `!!document.querySelector('.location-results button')`, "location autocomplete result");
  await clickText(devtools, "Bengaluru, Karnataka, 560001, India");
  await clickText(devtools, "Create my account");
  await waitFor(devtools, `!!document.querySelector('.hero')`, `${name} registration and login`);
}

async function login(devtools, email) {
  await waitFor(devtools, `document.body.textContent.includes('Welcome back')`, "login screen");
  await setField(devtools, "Email address", email);
  await setField(devtools, "Password", password);
  await clickText(devtools, "Sign in to bookaround");
  await waitFor(devtools, `!!document.querySelector('.hero')`, `login for ${email}`);
}

async function logout(devtools) {
  const clicked = await devtools.evaluate(`(() => { const button = document.querySelector('button[title="Sign out"]'); if (!button) return false; button.click(); return true; })()`);
  if (!clicked) throw new Error("Sign out control not found");
  await waitFor(devtools, `document.body.textContent.includes('Welcome back')`, "logout");
}

async function updateProfileLocation(devtools) {
  await route(devtools, "/profile");
  await waitFor(devtools, `!!document.querySelector('.profile-card')`, "profile page");
  await clickText(devtools, "Update location");
  await setField(devtools, "Locality, city or PIN code", "560001 updated");
  await waitFor(devtools, `!!document.querySelector('.location-results button')`, "profile location suggestions");
  await clickText(devtools, "Bengaluru, Karnataka, 560001, India");
  await clickText(devtools, "Save location");
  await waitFor(devtools, `document.body.textContent.includes('Your location was updated.')`, "profile location update");
}

async function openBook(devtools) {
  await route(devtools, "/home");
  await waitFor(devtools, `!!document.querySelector('.search-box input')`, 'catalogue search');
  await devtools.evaluate(`(()=>{const input=document.querySelector('.search-box input');Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,${quoted(title)});input.dispatchEvent(new Event('input',{bubbles:true}));})()`);
  await clickText(devtools,'Search');
  await waitFor(devtools, `[...document.querySelectorAll('.catalog-card h3')].some(x => x.textContent === ${quoted(title)})`, "listed book in catalog");
  const opened = await devtools.evaluate(`(() => {
    const card = [...document.querySelectorAll('.catalog-card')].find(x => x.querySelector('h3')?.textContent === ${quoted(title)});
    if (!card) return false;
    card.querySelector('.card-link').click();
    return true;
  })()`);
  if (!opened) throw new Error("Could not open listed book");
  await waitFor(devtools, `document.querySelector('.book-detail-head h1')?.textContent === ${quoted(title)} && !!document.querySelector('.copy-card')`, "available copy details");
  await waitFor(devtools, `document.querySelector('.copy-card')?.textContent.includes(${quoted(pickupLocality)})`, "approximate pickup locality");
  if (await devtools.evaluate(`document.querySelector('.copy-card')?.textContent.includes(${quoted(pickupDetails)})`)) throw new Error("Exact pickup details leaked before acceptance");
}

async function requestBook(devtools) {
  await clickText(devtools, "Request");
  await waitFor(devtools, `document.body.textContent.includes('Choose your reading dates')`, "borrow date dialog");
  await clickText(devtools, "Send request");
  await waitFor(devtools, `document.body.textContent.includes('Track it in Borrow & Lend')`, "request success");
}

async function verifyVoiceSearch(devtools) {
  const installed = await devtools.evaluate(`(() => {
    if (!document.querySelector('button[aria-label="Start voice search"]')) return false;
    const originalFetch = window.fetch.bind(window);
    window.__bookaroundOriginalFetch = originalFetch;
    window.fetch = (input, options) => String(input).includes('/voice/transcribe')
      ? Promise.resolve(new Response(JSON.stringify({ transcript: ${quoted(title.toUpperCase() + '.')}, language_code: 'en-IN' }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        }))
      : originalFetch(input, options);
    Object.defineProperty(navigator, 'mediaDevices', {
      configurable: true,
      value: { getUserMedia: async () => ({ getTracks: () => [{ stop() {} }] }) },
    });
    window.MediaRecorder = class MockMediaRecorder {
      static isTypeSupported(type) { return type.startsWith('audio/webm'); }
      constructor() { this.mimeType = 'audio/webm;codecs=opus'; this.state = 'inactive'; }
      start() {
        this.state = 'recording';
        setTimeout(() => this.ondataavailable?.({ data: new Blob(['voice'], { type: this.mimeType }) }), 0);
      }
      stop() {
        this.state = 'inactive';
        setTimeout(() => this.onstop?.(), 0);
      }
    };
    return true;
  })()`);
  if (!installed) throw new Error("Voice-search control not found");
  await clickText(devtools, "English voice search");
  await waitFor(devtools, `!!document.querySelector('button[aria-label="Stop voice recording"]')`, "voice recording start");
  await clickText(devtools, "Stop");
  await waitFor(devtools, `document.querySelector('.search-box input')?.value === ${quoted(title.toUpperCase() + '.')}`, "original punctuated voice transcript in search field");
  await waitFor(devtools, `[...document.querySelectorAll('.catalog-card h3')].some(x => x.textContent === ${quoted(title)})`, "voice-triggered catalog search");
  await devtools.evaluate(`window.fetch = window.__bookaroundOriginalFetch`);
}

async function libraryAction(devtools, tab, action, expectedStatus) {
  await route(devtools, "/borrow-lend");
  await waitFor(devtools, `document.body.textContent.includes('Borrow & Lend')`, "library page");
  if (tab) await clickText(devtools, tab);
  await waitFor(devtools, `[...document.querySelectorAll('.loan-card h3')].some(x => x.textContent === ${quoted(title)})`, `${tab} loan card`);
  await clickText(devtools, action);
  await waitFor(devtools, `document.body.textContent.includes('Loan updated successfully.')`, `${action} success`);
  if (expectedStatus) await waitFor(devtools, `document.body.textContent.includes(${quoted(expectedStatus)})`, `${expectedStatus} status`);
}

async function openCoordination(devtools) {
  await clickText(devtools, "Coordinate exchange");
  await waitFor(devtools, `document.body.textContent.includes(${quoted(pickupDetails)}) && !!document.querySelector('.coordination-modal')`, "private exchange coordination");
}

async function sendCoordinationMessage(devtools, content) {
  const changed = await devtools.evaluate(`(() => { const input = document.querySelector('.message-form input'); if (!input) return false; const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set; setter.call(input, ${quoted(content)}); input.dispatchEvent(new Event('input', { bubbles: true })); return true; })()`);
  if (!changed) throw new Error("Coordination message field not found");
  await clickText(devtools, "Send");
  await waitFor(devtools, `document.querySelector('.message-list')?.textContent.includes(${quoted(content)})`, "coordination message");
}

async function closeCoordination(devtools) {
  const closed = await devtools.evaluate(`(() => { const button = document.querySelector('button[aria-label="Close coordination"]'); if (!button) return false; button.click(); return true; })()`);
  if (!closed) throw new Error("Coordination close control not found");
  await waitFor(devtools, `!document.querySelector('.coordination-modal')`, "coordination close");
}

async function main() {
  const page = await createPage();
  const devtools = new Devtools(page.webSocketDebuggerUrl);
  try {
    await devtools.send("Runtime.enable");
    if(testApiUrl){await devtools.send('Page.enable');await devtools.send('Page.addScriptToEvaluateOnNewDocument',{source:isolatedApiScript(testApiUrl)});await devtools.send('Page.navigate',{url:appUrl});}
    await waitFor(devtools, `document.body.textContent.includes('Join bookaround') || document.body.textContent.includes('Welcome back')`, "bookaround auth page");

    await register(devtools, { name: "UI Owner", username: `ui_owner_${suffix}`, email: ownerEmail });
    await updateProfileLocation(devtools);
    await route(devtools, "/lend");
    await waitFor(devtools, `document.body.textContent.includes('List a book')`, "lending form");
    await clickText(devtools, "Book not found");
    await setField(devtools, "Title", title);
    await setField(devtools, "Author", "bookaround test reader");
    // Optional ISBN is omitted; identifier format validation is covered by catalogue API tests.
    await setField(devtools, "Rental fee", "0");
    await setField(devtools, "Maximum lending days", "14");
    await setField(devtools, "Public pickup area", pickupLocality);
    await setField(devtools, "Exact meeting details", pickupDetails);
    await clickText(devtools, "List this copy");
    await waitFor(devtools, `document.body.textContent.includes('now listed on bookaround')`, "copy listing");
    await logout(devtools);

    await register(devtools, { name: "UI Borrower", username: `ui_borrower_${suffix}`, email: borrowerEmail });
    await verifyVoiceSearch(devtools);
    await openBook(devtools);
    await requestBook(devtools);
    await libraryAction(devtools, "Borrowing", "Cancel request", null);
    await openBook(devtools);
    await requestBook(devtools);
    await logout(devtools);

    await login(devtools, ownerEmail);
    await libraryAction(devtools, "Lending", "Accept", "Ready for handover");
    await openCoordination(devtools);
    if (await devtools.evaluate(`!!document.querySelector('.handover-pin')`)) throw new Error("Lender could see borrower handover PIN");
    await sendCoordinationMessage(devtools, "I can meet at 4 PM by the desk.");
    await closeCoordination(devtools);
    await logout(devtools);

    await login(devtools, borrowerEmail);
    await route(devtools, "/borrow-lend");
    await waitFor(devtools, `[...document.querySelectorAll('.loan-card h3')].some(x => x.textContent === ${quoted(title)})`, "borrower ready loan");
    await openCoordination(devtools);
    await waitFor(devtools, `/^\\d{6}$/.test(document.querySelector('.handover-pin strong')?.textContent.trim() || '')`, "borrower handover PIN");
    const handoverPin = await devtools.evaluate(`document.querySelector('.handover-pin strong').textContent.trim()`);
    await sendCoordinationMessage(devtools, "4 PM works for me.");
    await closeCoordination(devtools);
    await logout(devtools);

    await login(devtools, ownerEmail);
    await route(devtools, "/borrow-lend");
    await clickText(devtools, "Lending");
    await waitFor(devtools, `[...document.querySelectorAll('.loan-card h3')].some(x => x.textContent === ${quoted(title)})`, "lender ready loan");
    await openCoordination(devtools);
    await setField(devtools, "Borrower’s handover PIN", handoverPin);
    await clickText(devtools, "Verify PIN & hand over");
    await waitFor(devtools, `!document.querySelector('.coordination-modal') && document.body.textContent.includes('Active')`, "PIN handover activation");
    await logout(devtools);

    await login(devtools, borrowerEmail);
    await route(devtools, "/borrow-lend");
    await waitFor(devtools, `[...document.querySelectorAll('.loan-card h3')].some(x => x.textContent === ${quoted(title)})`, "active borrowing loan");
    await openCoordination(devtools);
    await sendCoordinationMessage(devtools, "I will return it tomorrow morning.");
    await closeCoordination(devtools);
    await libraryAction(devtools, "Borrowing", "Start return", "Return requested");
    await logout(devtools);

    await login(devtools, ownerEmail);
    await libraryAction(devtools, "Lending", "Confirm receipt", null);
    await clickText(devtools, "History");
    await waitFor(devtools, `[...document.querySelectorAll('.loan-card')].some(x => x.textContent.includes(${quoted(title)}) && x.textContent.includes('Returned'))`, "returned history");
    await logout(devtools);

    await login(devtools, borrowerEmail);
    await openBook(devtools);
    await waitFor(devtools, `document.body.textContent.includes('Available copies') && !!document.querySelector('.copy-card')`, "availability restoration");

    console.log(JSON.stringify({
      result: "pass",
      journey: ["register-location-search", "update-location", "list-with-pickup", "public-locality", "private-details", "voice-search", "request", "cancel", "request-again", "accept", "private-messages", "borrower-only-pin", "pin-handover", "return-message", "return-request", "receipt", "history", "availability-restored"],
      title,
    }));
  } finally {
    devtools.close();
  }
}

main().catch((error) => {
  console.error(error.stack || error.message);
  process.exitCode = 1;
});
