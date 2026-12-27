// Distinct readers need distinct browser storage, just as separate browser profiles do.
export async function isolatedBrowserPage(browserUrl) {
  const version = await (await fetch(`${browserUrl}/json/version`)).json();
  const socket = new WebSocket(version.webSocketDebuggerUrl);
  let id = 0;
  const pending = new Map();
  await new Promise((resolve, reject) => { socket.onopen = resolve; socket.onerror = reject; });
  socket.onmessage = ({ data }) => {
    const result = JSON.parse(data);
    const request = pending.get(result.id);
    if (!request) return;
    pending.delete(result.id);
    if (result.error) request.reject(new Error(result.error.message)); else request.resolve(result.result);
  };
  const send = (method, params = {}) => new Promise((resolve, reject) => {
    const key = ++id; pending.set(key, { resolve, reject }); socket.send(JSON.stringify({ id: key, method, params }));
  });
  const { browserContextId } = await send('Target.createBrowserContext', { disposeOnDetach: true });
  try {
    const { targetId } = await send('Target.createTarget', { url: 'about:blank', browserContextId });
    const pages = await (await fetch(`${browserUrl}/json/list`)).json();
    const page = pages.find(item => item.id === targetId);
    if (!page) throw new Error('Isolated browser page was not created');
    return { ...page, dispose: async () => { try { await send('Target.disposeBrowserContext', { browserContextId }); } finally { socket.close(); } } };
  } catch (error) { socket.close(); throw error; }
}
