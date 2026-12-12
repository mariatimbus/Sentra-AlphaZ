import { useEffect, useRef, useState } from 'react'
import { Copy, Nfc, ShieldCheck, ShieldX } from 'lucide-react'
import { useAuth } from '../auth/AuthGate'
import { supabase, type AppRole, type Profile } from '../auth/supabase'
import { nfcSupported, parseWristband, readTag, writeTag } from '../auth/wristband'
import { copyText } from '../uuid'

interface Found { display_name: string; role: AppRole; active: boolean; issued_at: string }
type Busy = { id: string; text: string } | null

/** Phone screen: everyone can read a wristband; admins also issue, write and revoke them. */
export function Wristbands({ active = true, standalone = false, onOwnWritten }: { active?: boolean; standalone?: boolean; onOwnWritten?: () => void }) {
  const { profile, signOut } = useAuth()
  const admin = profile.role === 'admin'
  const stopRef = useRef<AbortController | null>(null)
  useEffect(() => () => stopRef.current?.abort(), [])
  useEffect(() => { if (!active) stopRef.current?.abort() }, [active])
  const nfc = nfcSupported()
  return (
    <section className={`wristbands${standalone ? ' is-standalone' : ''}`} aria-label="Wristbands" hidden={!active}>
      <header className="admin-head">
        <h1>Wristbands</h1>
        <span className={`role-tag role-tag--${profile.role}`}>{admin ? 'Admin · read & write' : 'Volunteer · read only'}</span>
        {standalone && <><button className="btn" onClick={onOwnWritten}>I have my wristband, scan it</button><button className="link" onClick={signOut}>Sign out</button></>}
      </header>
      <div className="admin-body wb-body">
        {standalone && <p className="wb-note">You are an admin without a wristband yet. Write your own below, then scan it to enter the console.</p>}
        {!nfc && <p className="wb-note">NFC needs Chrome on Android over https. Here you can still check a code by typing it{admin ? ', and issue codes for a USB writer or the NFC Tools app' : ''}.</p>}
        {!standalone && <ReadCard stopRef={stopRef} nfc={nfc} />}
        {admin && <WriteCard stopRef={stopRef} nfc={nfc} onlySelf={standalone} onOwnWritten={onOwnWritten} />}
      </div>
    </section>
  )
}

function ReadCard({ stopRef, nfc }: { stopRef: React.RefObject<AbortController | null>; nfc: boolean }) {
  const [state, setState] = useState<'idle' | 'scanning' | 'checking'>('idle')
  const [found, setFound] = useState<Found | null>(null)
  const [serial, setSerial] = useState('')
  const [err, setErr] = useState('')
  const [code, setCode] = useState('')
  const lookup = async (raw: string) => {
    const token = parseWristband(raw)
    if (!token) { setState('idle'); return setErr('Not a SENTRA wristband (no SENTRA record on the tag).') }
    setState('checking')
    const { data, error } = await supabase!.rpc('lookup_wristband', { token })
    setState('idle')
    if (error) return setErr(error.message)
    const row = (data as Found[])[0]
    if (!row) return setErr('Unknown wristband: it was never issued by SENTRA.')
    setFound(row)
  }
  const scan = async () => {
    setErr(''); setFound(null); setState('scanning')
    stopRef.current?.abort(); stopRef.current = new AbortController()
    try { const r = await readTag(stopRef.current.signal); setSerial(r.serial); await lookup(r.texts[0] ?? '') }
    catch (e) { setState('idle'); if ((e as Error).name !== 'AbortError') setErr((e as Error).message) }
  }
  return (
    <section className="wb-card">
      <h2>Read a wristband</h2>
      {nfc && <button className={`nfc-target${state === 'scanning' ? ' is-on' : ''}`} onClick={state === 'scanning' ? () => { stopRef.current?.abort(); setState('idle') } : scan} disabled={state === 'checking'}>
        <Nfc size={40} /><span>{state === 'scanning' ? 'Hold the wristband to the phone… tap to stop' : state === 'checking' ? 'Checking…' : 'Tap to scan'}</span>
      </button>}
      <form className="gate-form" onSubmit={(e) => { e.preventDefault(); setErr(''); setFound(null); setSerial(''); void lookup(code) }}>
        <label>{nfc ? 'Or type a code' : 'Wristband code'}<span className="row"><input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} /><button className="btn" disabled={!code.trim()}>Check</button></span></label>
      </form>
      {err && <p className="form-err" role="alert">{err}</p>}
      {found && (
        <div className={`wb-result${found.active ? '' : ' is-bad'}`} role="status">
          {found.active ? <ShieldCheck size={28} /> : <ShieldX size={28} />}
          <div><b>{found.display_name}</b><span>{found.role === 'admin' ? 'Admin' : 'Volunteer'} · {found.active ? 'valid' : 'revoked, do not accept'} · issued {new Date(found.issued_at).toLocaleDateString('en-GB')}</span>{serial && <small>Tag {serial}</small>}</div>
        </div>
      )}
    </section>
  )
}

function WriteCard({ stopRef, nfc, onlySelf, onOwnWritten }: { stopRef: React.RefObject<AbortController | null>; nfc: boolean; onlySelf: boolean; onOwnWritten?: () => void }) {
  const { profile: me } = useAuth()
  const [people, setPeople] = useState<Profile[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState<Busy>(null)
  const [pending, setPending] = useState<{ id: string; token: string } | null>(null) // issued, not yet on a tag
  const [done, setDone] = useState('')
  const [err, setErr] = useState('')
  const load = async () => !supabase ? setErr('Wristbands need Supabase (not available in local preview).') : supabase.from('profiles').select('id, email, display_name, role').order('display_name').then(({ data, error }) => error ? setErr(error.message) : setPeople(data as Profile[]))
  useEffect(() => { void load() }, [])

  const write = async (p: Profile, token: string) => {
    if (!nfc) { setBusy(null); return }
    setBusy({ id: p.id, text: 'Hold the wristband to the phone…' })
    stopRef.current?.abort(); stopRef.current = new AbortController()
    try {
      await writeTag(token, stopRef.current.signal)
      setPending(null); setBusy(null); setDone(`Wristband written for ${p.display_name}.`)
      if (p.id === me.id) onOwnWritten?.()
    } catch (e) { setBusy(null); if ((e as Error).name !== 'AbortError') setErr(`${(e as Error).message} The code is kept: press “Write again”.`) }
  }
  const issue = async (p: Profile) => {
    setErr(''); setDone(''); setBusy({ id: p.id, text: 'Issuing…' })
    const { data, error } = await supabase!.rpc('issue_wristband', { target: p.id })
    if (error) { setBusy(null); return setErr(error.message) }
    setPending({ id: p.id, token: data as string })
    await write(p, data as string)
  }
  const revoke = async (p: Profile) => {
    if (!confirm(`Revoke ${p.display_name}'s wristband? It stops working at once.`)) return
    const { error } = await supabase!.rpc('revoke_wristband', { target: p.id })
    if (error) setErr(error.message); else setDone(`Revoked ${p.display_name}'s wristband.`)
  }
  const setRole = async (p: Profile, role: AppRole) => {
    const { error } = await supabase!.from('profiles').update({ role }).eq('id', p.id)
    if (error) setErr(error.message); else void load()
  }
  const needle = q.trim().toLowerCase()
  const list = people.filter((p) => (!onlySelf || p.id === me.id) && (!needle || `${p.display_name} ${p.email}`.toLowerCase().includes(needle)))
  return (
    <section className="wb-card">
      <h2>Write a wristband <span className="count">admin</span></h2>
      <p className="hint">Writing issues a new code and revokes the person's previous wristband.</p>
      {!onlySelf && <input type="search" className="explore-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search people" aria-label="Search people" />}
      {err && <p className="form-err" role="alert">{err}</p>}
      {done && <p className="form-ok" role="status">{done}</p>}
      <ul className="wb-people">
        {list.map((p) => (
          <li key={p.id}>
            <span className="wb-who"><b>{p.display_name}{p.id === me.id && ' (you)'}</b><small>{p.email}</small></span>
            {!onlySelf && <select value={p.role} onChange={(e) => void setRole(p, e.target.value as AppRole)} aria-label={`Role of ${p.display_name}`} disabled={p.id === me.id}>
              <option value="volunteer">Volunteer</option><option value="admin">Admin</option>
            </select>}
            <span className="wb-actions">
              {busy?.id === p.id ? <span className="hint">{busy.text}</span> : pending?.id === p.id && nfc
                ? <button className="btn btn--primary" onClick={() => void write(p, pending.token)}><Nfc size={16} />Write again</button>
                : <button className="btn btn--primary" onClick={() => void issue(p)}><Nfc size={16} />{nfc ? 'Write' : 'Issue code'}</button>}
              {!onlySelf && <button className="btn btn--ghost" onClick={() => void revoke(p)}>Revoke</button>}
            </span>
            {pending?.id === p.id && !nfc && (
              <span className="wb-code">Code for {p.display_name}, shown once: <code>{pending.token}</code>
                <button className="btn" onClick={() => void copyText(pending.token)}><Copy size={14} />Copy</button></span>
            )}
          </li>
        ))}
      </ul>
    </section>
  )
}
