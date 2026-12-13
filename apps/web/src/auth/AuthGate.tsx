import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import type { Session } from '@supabase/supabase-js'
import { Eye, LogIn, Nfc } from 'lucide-react'
import { devToken, supabase, type Profile } from './supabase'
import { nfcSupported, parseWristband, readTag } from './wristband'
import { Wristbands } from '../ui/Wristbands'
import { API } from '../live'

interface Auth { profile: Profile; signOut: () => Promise<void>; guest?: boolean }
export const AuthCtx = createContext<Auth | null>(null) // exported for the phone shell (apps/mobile/webui)
const DEV_PROFILE: Profile = { id: 'sim-admin', email: 'sim-admin@sentra.local', display_name: 'Local preview admin', role: 'admin' }
// Guest: no account. With a hub, a read-only view of the live event (the hub issues the token, see live.ts);
// without one, the simulation in this browser only.
const GUEST_PROFILE: Profile = { id: 'guest', email: '', display_name: 'Guest', role: 'volunteer' }
const GUEST_KEY = 'sentra:guest'
export const useAuth = () => useContext(AuthCtx)!

// A verified wristband keeps the console open for 12 h on this device, also offline (same window as has_recent_wristband()).
const WB_TTL = 12 * 3600_000
const wbKey = (uid: string) => `sentra:wristband:${uid}`
const wbValid = (uid: string) => Number(localStorage.getItem(wbKey(uid)) ?? 0) > Date.now()

export function AuthGate({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null | undefined>(undefined)
  const [profile, setProfile] = useState<Profile | null>(null)
  const [err, setErr] = useState('')
  const [wbOk, setWbOk] = useState(false)
  const [guest, setGuest] = useState(() => sessionStorage.getItem(GUEST_KEY) === '1')
  const [bootstrap, setBootstrap] = useState(false) // admin without any wristband yet: may only write their own

  useEffect(() => {
    if (!supabase) return
    void supabase.auth.getSession().then(({ data }) => setSession(data.session))
    const { data } = supabase.auth.onAuthStateChange((_e, s) => setSession(s))
    return () => data.subscription.unsubscribe()
  }, [])

  const uid = session?.user.id
  useEffect(() => {
    if (!supabase || !uid) { setProfile(null); return }
    setWbOk(wbValid(uid))
    void supabase.from('profiles').select('id, email, display_name, role').eq('id', uid).single().then(async ({ data, error }) => {
      if (error || !data) return setErr(error?.message ?? 'No profile for this account. Did you run supabase/schema.sql?')
      setProfile(data as Profile)
      if (data.role === 'admin') {
        const { count } = await supabase!.from('wristbands').select('id', { count: 'exact', head: true }).eq('user_id', uid).is('revoked_at', null)
        setBootstrap(count === 0)
      }
    })
  }, [uid])

  const signOut = useCallback(async () => {
    if (uid) localStorage.removeItem(wbKey(uid))
    setWbOk(false); setProfile(null); setErr('')
    await supabase?.auth.signOut()
  }, [uid])

  const enterGuest = () => { sessionStorage.setItem(GUEST_KEY, '1'); setGuest(true) }
  const leaveGuest = async () => { sessionStorage.removeItem(GUEST_KEY); location.reload() } // a fresh page: tearing the 3D map down in place throws
  if (guest) return <AuthCtx.Provider value={{ profile: GUEST_PROFILE, signOut: leaveGuest, guest: true }}>{children}</AuthCtx.Provider>

  // Local preview only (npm run dev + VITE_DEV_TOKEN): skip login and act as the demo admin. Never active in a production build.
  if (devToken) return <AuthCtx.Provider value={{ profile: DEV_PROFILE, signOut: async () => {} }}>{children}</AuthCtx.Provider>
  if (!supabase) return <Setup onGuest={enterGuest} />
  if (session === undefined) return <Shell><p className="hint">Loading…</p></Shell>
  if (!session) return <Login onGuest={enterGuest} />
  if (!profile) return <Shell>{err ? <><p className="form-err" role="alert">{err}</p><button className="btn" onClick={signOut}>Sign out</button></> : <p className="hint">Loading your profile…</p>}</Shell>
  const auth = { profile, signOut }
  if (!wbOk) {
    if (bootstrap) return <AuthCtx.Provider value={auth}><Wristbands standalone onOwnWritten={() => setBootstrap(false)} /></AuthCtx.Provider>
    return <WristbandStep profile={profile} onOk={() => { localStorage.setItem(wbKey(profile.id), String(Date.now() + WB_TTL)); setWbOk(true) }} onSignOut={signOut} />
  }
  return <AuthCtx.Provider value={auth}>{children}</AuthCtx.Provider>
}

function Shell({ children, step }: { children: ReactNode; step?: string }) {
  return (
    <main className="gate">
      <div className="gate-card">
        <p className="brand"><span className="brand-mark">SENTRA</span><span className="brand-event">Beach, Please!</span></p>
        {step && <p className="gate-step">{step}</p>}
        {children}
      </div>
      <a className="gate-about" href="/">What is SENTRA?</a>
    </main>
  )
}

function GuestButton({ onGuest }: { onGuest: () => void }) {
  return (
    <div className="gate-guest">
      <button type="button" className="btn btn--big" onClick={onGuest}><Eye size={18} />Look around as a guest</button>
      <p className="hint">{API ? 'No account needed. Watch the live event, read-only.' : 'No account needed. Simulated data: nothing you do leaves this device.'}</p>
    </div>
  )
}

function Setup({ onGuest }: { onGuest: () => void }) {
  return (
    <Shell step="Setup">
      <h1>Connect Supabase</h1>
      <ol className="gate-list">
        <li>Put the project URL and anon key in <code>apps/web/.env</code> (see <code>.env.example</code>).</li>
        <li>Run <code>apps/web/supabase/schema.sql</code> in the Supabase SQL editor.</li>
        <li>Restart <code>npm run dev</code>.</li>
      </ol>
      <GuestButton onGuest={onGuest} />
    </Shell>
  )
}

function Login({ onGuest }: { onGuest: () => void }) {
  const [mode, setMode] = useState<'in' | 'up'>('in')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [name, setName] = useState('')
  const [msg, setMsg] = useState<{ err: boolean; text: string } | null>(null)
  const [busy, setBusy] = useState(false)
  return (
    <Shell step="Step 1 of 2 · Account">
      <h1>{mode === 'in' ? 'Sign in' : 'Create account'}</h1>
      <form className="gate-form" onSubmit={async (e) => {
        e.preventDefault(); setBusy(true); setMsg(null)
        const r = mode === 'in'
          ? await supabase!.auth.signInWithPassword({ email, password })
          : await supabase!.auth.signUp({ email, password, options: { data: { name: name.trim() || undefined } } })
        setBusy(false)
        if (r.error) return setMsg({ err: true, text: r.error.message })
        if (mode === 'up' && !r.data.session) setMsg({ err: false, text: 'Check your email to confirm the account, then sign in. An admin then issues your wristband.' })
      }}>
        {mode === 'up' && <label>Name<input value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" placeholder="Ana Zamfir" /></label>}
        <label>Email<input type="email" required value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email" /></label>
        <label>Password<input type="password" required minLength={8} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === 'in' ? 'current-password' : 'new-password'} /></label>
        {msg && <p className={msg.err ? 'form-err' : 'form-ok'} role={msg.err ? 'alert' : 'status'}>{msg.text}</p>}
        <button className="btn btn--primary btn--big" disabled={busy}><LogIn size={18} />{busy ? 'Please wait…' : mode === 'in' ? 'Continue' : 'Create account'}</button>
      </form>
      <button className="link" onClick={() => { setMode(mode === 'in' ? 'up' : 'in'); setMsg(null) }}>{mode === 'in' ? 'New here? Create an account' : 'I already have an account'}</button>
      <GuestButton onGuest={onGuest} />
    </Shell>
  )
}

function WristbandStep({ profile, onOk, onSignOut }: { profile: Profile; onOk: () => void; onSignOut: () => void }) {
  const [state, setState] = useState<'idle' | 'scanning' | 'checking'>('idle')
  const [err, setErr] = useState('')
  const [code, setCode] = useState('')
  const stop = useRef<AbortController | null>(null)
  useEffect(() => () => stop.current?.abort(), [])
  const check = async (raw: string) => {
    const token = parseWristband(raw)
    if (!token) { setState('idle'); return setErr('This is not a SENTRA wristband.') }
    setState('checking')
    const { data, error } = await supabase!.rpc('verify_wristband', { token })
    if (error) { setState('idle'); return setErr(navigator.onLine ? error.message : 'No connection. The wristband check needs the server once; after that the console works offline for 12 h.') }
    if (data !== true) { setState('idle'); return setErr('This wristband is not yours, or it was revoked. Ask an admin.') }
    onOk()
  }
  const scan = async () => {
    setErr(''); setState('scanning')
    stop.current = new AbortController()
    try { const { texts } = await readTag(stop.current.signal); await check(texts[0] ?? '') }
    catch (e) { setState('idle'); if ((e as Error).name !== 'AbortError') setErr((e as Error).message) }
  }
  const nfc = nfcSupported()
  return (
    <Shell step="Step 2 of 2 · Wristband">
      <h1>Hi {profile.display_name.split(' ')[0]}</h1>
      <p className="gate-lead">{nfc ? 'Hold your SENTRA wristband against the back of this phone.' : 'Scan your wristband with the USB reader, or type the code printed for you.'}</p>
      {nfc && <button className={`nfc-target${state === 'scanning' ? ' is-on' : ''}`} onClick={state === 'scanning' ? () => { stop.current?.abort(); setState('idle') } : scan} disabled={state === 'checking'}>
        <Nfc size={44} /><span>{state === 'scanning' ? 'Waiting for the wristband… tap to stop' : state === 'checking' ? 'Checking…' : 'Tap to scan'}</span>
      </button>}
      <form className="gate-form" onSubmit={(e) => { e.preventDefault(); setErr(''); void check(code) }}>
        <label>{nfc ? 'Or type the wristband code' : 'Wristband code'}<input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} autoFocus={!nfc} /></label>
        <button className="btn btn--primary btn--big" disabled={state === 'checking' || !code.trim()}>Verify</button>
      </form>
      {err && <p className="form-err" role="alert">{err}</p>}
      <button className="link" onClick={onSignOut}>Not {profile.email}? Sign out</button>
    </Shell>
  )
}
