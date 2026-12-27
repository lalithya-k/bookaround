import { isolatedApiScript } from './isolated-api.mjs';
const browserUrl = process.env.BOOKAROUND_BROWSER_URL || "http://127.0.0.1:9222";
const testApiUrl = process.env.BOOKAROUND_TEST_API_URL;
const appUrl = process.env.BOOKAROUND_APP_URL || "http://127.0.0.1:5173";
const suffix = Date.now().toString(36);

const delay = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const page = await fetch(`${browserUrl}/json/new?${encodeURIComponent(testApiUrl ? 'about:blank' : appUrl)}`, { method: "PUT" }).then((response) => response.json());
const socket = new WebSocket(page.webSocketDebuggerUrl);
let nextId = 1;
const pending = new Map();
await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
socket.onmessage = ({ data }) => {
  const message = JSON.parse(data);
  if (!message.id || !pending.has(message.id)) return;
  const { resolve, reject } = pending.get(message.id);
  pending.delete(message.id);
  if (message.error) reject(new Error(message.error.message));
  else resolve(message.result);
};
const send = (method, params = {}) => new Promise((resolve, reject) => {
  const id = nextId++;
  pending.set(id, { resolve, reject });
  socket.send(JSON.stringify({ id, method, params }));
});
const evaluate = async (expression) => {
  const result = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
  if (result.exceptionDetails) throw new Error(result.exceptionDetails.text);
  return result.result.value;
};
const waitFor = async (expression, label) => {
  for (let index = 0; index < 100; index++) {
    if (await evaluate(expression)) return;
    await delay(100);
  }
  throw new Error(`Timed out waiting for ${label}: ${await evaluate("document.body.innerText")}`);
};
const setField = async (label, value) => {
  const changed = await evaluate(`(() => { const wrapper=[...document.querySelectorAll('label')].find(x=>x.childNodes[0]?.textContent.trim().startsWith(${JSON.stringify(label)})); const input=wrapper?.querySelector('input'); if(!input)return false; Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set.call(input,${JSON.stringify(value)}); input.dispatchEvent(new Event('input',{bubbles:true})); return true; })()`);
  if (!changed) throw new Error(`Field not found: ${label}`);
};
const click = async (text) => {
  const clicked = await evaluate(`(() => { const item=[...document.querySelectorAll('button,a')].find(x=>x.textContent.includes(${JSON.stringify(text)})); if(!item)return false; item.click(); return true; })()`);
  if (!clicked) throw new Error(`Control not found: ${text}`);
};

try {
  await send("Runtime.enable");
  if(testApiUrl){await send('Page.enable');await send('Page.addScriptToEvaluateOnNewDocument',{source:isolatedApiScript(testApiUrl)});await send('Page.navigate',{url:appUrl});}
  await waitFor("document.body.textContent.includes('Welcome back')", "authentication page");
  await click("Create account");
  await setField("Full name", "Location Test Reader");
  await setField("Username", `location_${suffix}`);
  await setField("Email address", `location-${suffix}@example.com`);
  await setField("Password", "location-test-password");
  await evaluate(`(() => { const original=window.fetch.bind(window); window.fetch=(input,options)=>String(input).includes('/locations/search') ? Promise.resolve(new Response(JSON.stringify([{name:'Bengaluru, Karnataka, 560001, India',latitude:12.9716,longitude:77.5946}]),{status:200,headers:{'Content-Type':'application/json'}})) : original(input,options); })()`);
  await setField("Locality, city or PIN code", "560001");
  await waitFor("!!document.querySelector('.location-results button')", "debounced suggestions");
  await click("Bengaluru, Karnataka, 560001, India");
  await click("Create my account");
  await waitFor("!!document.querySelector('.hero')", "registration");
  await evaluate("window.location.hash='/profile'");
  await waitFor("!!document.querySelector('.profile-card')", "profile");
  await click("Update location");
  await setField("Locality, city or PIN code", "560001 update");
  await waitFor("!!document.querySelector('.location-results button')", "updated suggestions");
  await click("Bengaluru, Karnataka, 560001, India");
  await click("Save location");
  await waitFor("document.body.textContent.includes('Your location was updated.')", "saved location");
  console.log(JSON.stringify({ result: "pass", journey: ["debounced-search", "select", "register", "profile-update"] }));
} finally {
  socket.close();
  await fetch(`${browserUrl}/json/close/${page.id}`);
}
