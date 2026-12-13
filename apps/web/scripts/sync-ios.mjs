import { networkInterfaces } from 'node:os'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import { loadEnv } from 'vite'

const root = fileURLToPath(new URL('../', import.meta.url))
const env = { ...loadEnv('production', root, 'VITE_'), ...process.env }
let hub = env.VITE_IOS_API_URL?.trim() || env.VITE_API_URL?.trim()
if (hub) {
  const url = new URL(hub === 'auto' ? 'http://localhost:5080' : hub)
  if (['localhost', '127.0.0.1', '[::1]'].includes(url.hostname)) {
    const interfaces = Object.entries(networkInterfaces()).sort(([a], [b]) => Number(b === 'en0') - Number(a === 'en0'))
    const address = interfaces.flatMap(([, addresses]) => addresses ?? []).find(a => a.family === 'IPv4' && !a.internal && !a.address.startsWith('169.254.'))
    if (!address) throw new Error('No LAN address found. Connect the Mac to Wi-Fi or set VITE_IOS_API_URL to the hub HTTPS address.')
    url.hostname = address.address
    hub = url.href.replace(/\/$/, '')
  }
  env.VITE_IOS_API_URL = hub
  console.log(`iOS hub: ${hub}. The iPhone must be able to reach this address.`)
}
const run = (command, args) => {
  const result = spawnSync(command, args, { cwd: root, env, stdio: 'inherit' })
  if (result.error) throw result.error
  if (result.status !== 0) process.exit(result.status ?? 1)
}
run(process.platform === 'win32' ? 'npm.cmd' : 'npm', ['run', 'build'])
run(process.execPath, ['node_modules/@capacitor/cli/bin/capacitor', 'sync', 'ios'])
