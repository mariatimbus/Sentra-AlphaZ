import { randomBytes } from 'node:crypto'
import { mkdir, readFile, writeFile, rename } from 'node:fs/promises'
import { resolve } from 'node:path'

// Server-side only. No secret key or demo password is included in the web build.
const root = resolve(import.meta.dirname, '..')
const output = resolve(root, '.local/demo-accounts.json')
const base = process.env.SUPABASE_URL?.replace(/\/$/, '')
const secret = process.env.SUPABASE_SECRET_KEY
const publicKey = process.env.VITE_SUPABASE_ANON_KEY
if (!base || !secret || !publicKey) throw Error('Load .env.supabase-secrets and apps/web/.env before running this script.')
if (base !== process.env.VITE_SUPABASE_URL?.replace(/\/$/, '')) throw Error('Server and web Supabase URLs differ.')
const apply = process.argv.includes('--apply')
const accounts = [
  { email: 'admin.operations@demo.sentra.test', name: 'Demo · Operations Admin', role: 'admin', tags: ['demo', 'operations', 'supervisor'] },
  { email: 'admin.security@demo.sentra.test', name: 'Demo · Security Admin', role: 'admin', tags: ['demo', 'security', 'supervisor'] },
  { email: 'user.medical@demo.sentra.test', name: 'Demo · Medical Volunteer', role: 'volunteer', tags: ['demo', 'medical', 'field'] },
  { email: 'user.security@demo.sentra.test', name: 'Demo · Security Volunteer', role: 'volunteer', tags: ['demo', 'security', 'field'] },
  { email: 'user.logistics@demo.sentra.test', name: 'Demo · Logistics Volunteer', role: 'volunteer', tags: ['demo', 'logistics', 'field'] },
  { email: 'user.technical@demo.sentra.test', name: 'Demo · Technical Volunteer', role: 'volunteer', tags: ['demo', 'technical', 'field'] },
]

async function request(path, { method = 'GET', body, token = secret, key = secret, headers = {} } = {}) {
  const response = await fetch(`${base}${path}`, {
    method,
    headers: { apikey: key, Authorization: `Bearer ${token}`, 'Content-Type': 'application/json', ...headers },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    signal: AbortSignal.timeout(30_000),
  })
  const text = await response.text()
  const data = text ? JSON.parse(text) : null
  if (!response.ok) {
    const error = Error(`${method} ${path.split('?')[0]}: HTTP ${response.status} (${data?.code || data?.error_code || 'request_failed'})`)
    error.status = response.status
    throw error
  }
  return data
}
const login = account => request('/auth/v1/token?grant_type=password', {
  method: 'POST', key: publicKey, token: publicKey,
  body: { email: account.email, password: account.password },
})
const asUser = session => ({ key: publicKey, token: session.access_token })

const users = []
for (let page = 1; ; page++) {
  const data = await request(`/auth/v1/admin/users?page=${page}&per_page=100`)
  users.push(...data.users)
  if (data.users.length < 100) break
}
console.log(`Supabase reachable; ${users.length} existing accounts. Planned: 2 admins, 4 volunteers.`)
if (!apply) {
  console.log('Read-only preview. Run with --apply to create the demo accounts and wristband codes.')
  process.exit(0)
}

await mkdir(resolve(root, '.local'), { recursive: true, mode: 0o700 })
let manifest
try { manifest = JSON.parse(await readFile(output, 'utf8')) }
catch (error) {
  if (error.code !== 'ENOENT') throw error
  manifest = { supabaseUrl: base, createdAt: new Date().toISOString(), accounts: [] }
}
if (manifest.supabaseUrl !== base) throw Error('The saved demo accounts belong to a different project.')
const save = async () => {
  await writeFile(`${output}.tmp`, JSON.stringify(manifest, null, 2) + '\n', { mode: 0o600 })
  await rename(`${output}.tmp`, output)
}

for (const definition of accounts) {
  let local = manifest.accounts.find(a => a.email === definition.email)
  const existing = users.find(u => u.email?.toLowerCase() === definition.email)
  if (existing && (!existing.app_metadata?.sentra_demo || !local)) {
    throw Error(`Refusing to overwrite an existing account without its saved demo credentials: ${definition.email}`)
  }
  if (!local) {
    local = { ...definition, password: `Snt!${randomBytes(18).toString('base64url')}9a` }
    manifest.accounts.push(local)
    await save() // Save the password before creating a remote account, so retries can resume safely.
  }
  let user = existing
  if (!user) {
    user = await request('/auth/v1/admin/users', {
      method: 'POST', body: {
        email: local.email, password: local.password, email_confirm: true,
        app_metadata: { sentra_demo: true },
        user_metadata: { name: definition.name, tags: definition.tags },
      },
    })
    if (!user.id) throw Error(`No user id returned for ${definition.email}`)
    users.push(user)
  }
  local.id = user.id
  await save()
  await request(`/rest/v1/profiles?id=eq.${user.id}`, {
    method: 'PATCH', body: { display_name: definition.name, role: definition.role },
  })
  console.log(`Ready: ${definition.email} (${definition.role}).`)
}

const admin = await login(manifest.accounts[0])
try {
  for (const account of manifest.accounts) {
    const active = await request(`/rest/v1/wristbands?select=id&user_id=eq.${account.id}&revoked_at=is.null`)
    if (!account.wristbandToken) {
      if (active.length) throw Error(`An active tag already exists for ${account.email}; refusing to revoke it automatically.`)
      account.wristbandToken = await request('/rest/v1/rpc/issue_wristband', {
        ...asUser(admin), method: 'POST', body: { target: account.id },
      })
      account.ndefText = `sentra:wb:${account.wristbandToken}`
      await save()
    }
    const session = await login(account)
    try {
      const options = asUser(session)
      const profiles = await request('/rest/v1/profiles?select=id,role', options)
      const own = profiles.find(p => p.id === account.id)
      if (own?.role !== account.role) throw Error(`Role mismatch for ${account.email}`)
      if (account.role === 'volunteer' && profiles.length !== 1) throw Error('Volunteer can see other profiles.')
      const verify = token => request('/rest/v1/rpc/verify_wristband', { ...options, method: 'POST', body: { token } })
      if (await verify(account.wristbandToken) !== true) throw Error(`Tag verification failed for ${account.email}`)
      const other = manifest.accounts.find(a => a.id !== account.id && a.wristbandToken)
      if (other && await verify(other.wristbandToken) !== false) throw Error('A different user’s tag was accepted.')
      if (account.role === 'volunteer') {
        let denied = false
        try { await request('/rest/v1/rpc/issue_wristband', { ...options, method: 'POST', body: { target: account.id } }) }
        catch (error) { if (error.status === 403) denied = true; else throw error }
        if (!denied) throw Error('Volunteer was allowed to issue wristbands.')
      }
      console.log(`Verified: ${account.email} — password, role, own tag and access rules.`)
    } finally { await request('/auth/v1/logout?scope=local', { ...asUser(session), method: 'POST' }) }
  }
} finally { await request('/auth/v1/logout?scope=local', { ...asUser(admin), method: 'POST' }) }

manifest.verifiedAt = new Date().toISOString()
await save()
const markdown = [
  '# SENTRA · Conturi demo private', '',
  'Login: https://sentra-command-center.vercel.app/app', '',
  '1. Introdu emailul și parola. 2. La Wristband code introdu codul tagului și apasă Verify.',
  'Pentru un tag fizic, scrie valoarea NDEF ca înregistrare text cu NFC Tools sau prin Wristbands în aplicație.',
  'Etichetele de departament sunt metadate demo; permisiunile sunt date de rolul admin/volunteer.', '',
  ...manifest.accounts.flatMap(a => [
    `## ${a.name}`, '', `- Email: \`${a.email}\``, `- Parolă: \`${a.password}\``,
    `- Rol: ${a.role}`, `- Etichete: ${a.tags.join(', ')}`, `- Cod tag: \`${a.wristbandToken}\``,
    `- Text NDEF: \`${a.ndefText}\``, '',
  ]),
  'Fișier privat, ignorat de Git. Adresele .test sunt pentru demonstrație și nu primesc email.', '',
].join('\n')
await writeFile(resolve(root, '.local/demo-accounts.md'), markdown, { mode: 0o600 })
console.log('Done. Private credentials: .local/demo-accounts.md (not printed, not committed).')
