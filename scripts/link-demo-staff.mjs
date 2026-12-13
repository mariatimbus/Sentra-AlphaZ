import { createRequire } from 'node:module'
import { readFile, mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { spawnSync } from 'node:child_process'

const root = resolve(import.meta.dirname, '..')
const webRequire = createRequire(resolve(root, 'apps/web/package.json'))
const { loadEnv } = await import(pathToFileURL(webRequire.resolve('vite')).href)
const env = { ...loadEnv('production', resolve(root, 'apps/web'), 'VITE_'), ...process.env }
const manifest = JSON.parse(await readFile(resolve(root, '.local/demo-accounts.json'), 'utf8'))
const supabase = env.VITE_SUPABASE_URL?.replace(/\/$/, '')
if (supabase !== manifest.supabaseUrl || !env.VITE_SUPABASE_ANON_KEY) throw Error('Demo accounts and configured Supabase project do not match.')
const hub = (env.SENTRA_HUB_URL || env.VITE_API_URL || '').replace(/\/$/, '')
if (!/^https?:\/\/(localhost|127\.0\.0\.1)(:\d+)?$/.test(hub)) throw Error('This helper is limited to the local development hub. Set SENTRA_HUB_URL=http://127.0.0.1:5080.')
const event = '00000000-0000-0000-0000-000000000001'
const definitions = {
  'admin.operations@demo.sentra.test': ['supervisor', 'incident_command', 'logistics'],
  'admin.security@demo.sentra.test': ['supervisor', 'incident_command', 'security'],
  'user.medical@demo.sentra.test': ['staff;medical_responder', 'first_aid', 'medical'],
  'user.security@demo.sentra.test': ['staff;security_responder', '', 'security'],
  'user.logistics@demo.sentra.test': ['staff;logistics', '', 'logistics'],
  'user.technical@demo.sentra.test': ['staff;logistics', '', 'technical'],
}
const accounts = manifest.accounts.filter(a => Object.hasOwn(definitions, a.email))
const sessions = []
async function login(account) {
  const response = await fetch(`${supabase}/auth/v1/token?grant_type=password`, {
    method: 'POST', headers: { apikey: env.VITE_SUPABASE_ANON_KEY, 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: account.email, password: account.password }), signal: AbortSignal.timeout(20_000),
  })
  if (!response.ok) throw Error(`Demo sign-in failed: HTTP ${response.status}`)
  const session = await response.json()
  if (!session.user?.app_metadata?.sentra_demo || session.user.id !== account.id) throw Error('Refusing to alter staff access for an account that is not one of the provisioned demo users.')
  sessions.push(session)
  return session
}
try {
  const missing = []
  let admin
  for (const account of accounts) {
    const session = await login(account)
    if (account.role === 'admin' && !admin) admin = session
    const me = await fetch(`${hub}/api/me?event_id=${event}`, { headers: { Authorization: `Bearer ${session.access_token}` }, signal: AbortSignal.timeout(20_000) })
    if (me.status === 403 || (me.ok && !(await me.json()).staff)) missing.push(account)
    else if (!me.ok) throw Error(`Staff check failed: HTTP ${me.status}`)
  }
  console.log(`${accounts.length} known demo accounts checked; ${missing.length} missing from the local event roster.`)
  if (!missing.length) process.exitCode = 0
  else if (!process.argv.includes('--apply')) console.log('Read-only preview. Use --apply to import only those missing demo staff records.')
  else {
    if (!admin) throw Error('No provisioned demo admin is available for the authorized staff import.')
    const directory = resolve(root, '.local/backups')
    await mkdir(directory, { recursive: true, mode: 0o700 })
    const backup = resolve(directory, `before-demo-staff-${Date.now()}.db`)
    const result = spawnSync('python3', ['-c', 'import sqlite3,sys; source=sqlite3.connect("file:"+sys.argv[1]+"?mode=ro",uri=True); dest=sqlite3.connect(sys.argv[2]); source.backup(dest); dest.close(); source.close()', resolve(root, 'backend/src/Sentra.Api/bin/Debug/net10.0/data/sentra.db'), backup], { stdio: 'inherit' })
    if (result.status !== 0) throw Error('The local database backup failed; nothing was imported.')
    const cell = value => `"${String(value).replaceAll('"', '""')}"`
    const csv = ['display_name,email,roles,qualifications,department,status', ...missing.map(account => [account.name, account.email, ...definitions[account.email], 'available'].map(cell).join(','))].join('\n')
    const response = await fetch(`${hub}/api/staff/import?event_id=${event}`, {
      method: 'POST', headers: { Authorization: `Bearer ${admin.access_token}`, 'Content-Type': 'text/csv' }, body: csv, signal: AbortSignal.timeout(20_000),
    })
    if (!response.ok) throw Error(`Staff import failed: HTTP ${response.status}`)
    const report = await response.json()
    console.log(`Staff import: ${report.imported} added, ${report.updated} updated, ${report.errors.length} errors. Backup: ${backup}`)
    if (report.errors.length) throw Error('The staff import reported rejected rows.')
    for (const account of missing) {
      const session = sessions.find(s => s.user.id === account.id)
      const response = await fetch(`${hub}/api/me?event_id=${event}`, { headers: { Authorization: `Bearer ${session.access_token}` } })
      if (!response.ok || !(await response.json()).staff) throw Error('A demo account is still missing its staff record.')
    }
    console.log('Every imported demo account can now reach its own staff record at the local hub.')
  }
} finally {
  await Promise.all(sessions.map(session => fetch(`${supabase}/auth/v1/logout?scope=local`, { method: 'POST', headers: { apikey: env.VITE_SUPABASE_ANON_KEY, Authorization: `Bearer ${session.access_token}` }, signal: AbortSignal.timeout(10_000) }).catch(() => {})))
}
