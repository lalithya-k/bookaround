// Optional local-only redirect for legacy browser journeys; never uses production data.
export function isolatedApiScript(apiUrl) {
  const parsed=new URL(apiUrl);
  if(!['localhost','127.0.0.1'].includes(parsed.hostname))throw new Error('Browser fixture API must be local');
  return `(()=>{if(!sessionStorage.getItem('isolated-browser-initialized')){localStorage.removeItem('bookaround_access_token');sessionStorage.setItem('isolated-browser-initialized','1');}const original=window.fetch.bind(window);window.fetch=(input,options)=>{const url=new URL(String(input),location.origin);return original(${JSON.stringify(parsed.origin)}+url.pathname+url.search,options);};})()`;
}
