import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ command, mode }) => {
  const env = loadEnv(mode, process.cwd(), '')
  if (command === 'build') {
    const raw = env.VITE_API_URL?.trim()
    let url
    try { url = new URL(raw) } catch { throw new Error('Set VITE_API_URL before building.') }
    const local = ['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)
    if (url.username || url.password || url.search || url.hash || url.pathname !== '/' ||
        (url.protocol !== 'https:' && !(local && env.BOOKAROUND_LOCAL_BUILD === '1'))) {
      throw new Error('VITE_API_URL must be an HTTPS API origin. Local rehearsals require BOOKAROUND_LOCAL_BUILD=1.')
    }
    if (local && env.BOOKAROUND_LOCAL_BUILD !== '1') {
      throw new Error('A deployment build cannot target localhost.')
    }
  }
  return { plugins: [react()] }
})
