import { useEffect, useMemo, useRef, useState } from 'react'
import { ArrowLeft, Users, Check, CheckCheck, Clock, Flame, Hash, HeartPulse, MapPin, Megaphone, MessageCircle, Send, Shield, SlidersHorizontal, Wrench, type LucideIcon } from 'lucide-react'
import { unread, useStore } from '../store'
import { useAuth } from '../auth/AuthGate'
import { API } from '../live'
import { channelById, keyOf, ME, QUICK, SERVERS } from '../data/chat'
import { ZONES } from '../data/venue'
import { ROLE_COLOR, ROLE_LABEL, STAFF_COLOR, STAFF_STATUS_LABEL } from '../theme'
import type { Message, Priority, Staff, StaffStatus } from '../types'

export const SERVER_ICON: Record<string, LucideIcon> = { hq: Megaphone, medical: HeartPulse, security: Shield, fire: Flame, ops: Wrench }
// everyone on shift is a member of every server, so the list is the same staff list grouped by status
const MEMBER_GROUPS: StaffStatus[] = ['available', 'busy', 'offline_unknown', 'off_duty']
const initials = (name: string) => name.split(' · ')[0].split(' ').map((w) => w[0]).join('').slice(0, 2)
const time = (iso: string) => new Date(iso).toLocaleTimeString('en-GB', { hour: '2-digit', minute: '2-digit' })
const STATE: Record<Message['delivery_state'], [LucideIcon, string]> = {
  queued: [Clock, 'Waiting for a path to the hub'], relayed: [Check, 'Relayed'], delivered: [CheckCheck, 'Delivered'],
  read: [CheckCheck, 'Read'], expired: [Clock, 'Not delivered, expired'], failed: [Clock, 'Failed'],
}

export function Chat({ active }: { active: boolean }) {
  const { s, d } = useStore()
  const { profile, guest } = useAuth()
  const [picked, setKey] = useState('general')
  const [pickedServer, setServer] = useState('hq')
  // live mode replaces the channel list after the first render: fall back to the first channel the server gave us
  const server = pickedServer === 'dm' || SERVERS.some((x) => x.id === pickedServer) ? pickedServer : SERVERS[0]?.id ?? 'hq'
  const srv = SERVERS.find((x) => x.id === server)
  const general = SERVERS.flatMap(x => x.channels).find(c => c.name === 'general')
  const channels = [...(srv?.channels ?? [])].sort((a, b) => Number(b.name === 'general') - Number(a.name === 'general'))
  const key = server === 'dm' ? (picked.startsWith('dm:') ? picked : '')
    : channels.find(c => c.id === picked)?.id ?? channels[0]?.id ?? ''
  const [inRoom, setInRoom] = useState(false) // phones show either the channel list or the room
  const [showMembers, setShowMembers] = useState(true)
  const open = (k: string) => { setKey(k); setInRoom(true) }
  const people = s.staff.filter((p) => p.id !== ME)
  const count = (k: string) => unread(s, k)
  const serverUnread = (id: string) => SERVERS.find((x) => x.id === id)!.channels.flatMap((c) => count(c.id))
  const dmUnread = people.flatMap((p) => count(`dm:${p.id}`))

  // reading a conversation marks it read, also as new messages arrive while it is open
  const shown = s.messages.filter((m) => keyOf(m) === key)
  const last = shown.at(-1)?.id
  useEffect(() => { if (active) d({ type: 'read', key }) }, [d, key, last, active])

  const channel = channelById(key)
  const peer = key.startsWith('dm:') ? s.staff.find((p) => `dm:${p.id}` === key) : undefined
  const readOnly = channel?.name === 'announcements' && profile.role !== 'admin'
  const canWrite = !!(channel || peer) && !readOnly && !(guest && API)
  return (
    <section className={`chat${inRoom ? ' in-room' : ''}${showMembers ? ' with-members' : ''}`} aria-label="Staff chat" hidden={!active}>
      <nav className="servers" aria-label="Servers">
        <ServerBtn label="Direct messages" on={server === 'dm'} badge={dmUnread} onClick={() => setServer('dm')}><MessageCircle size={20} /></ServerBtn>
        <hr />
        {SERVERS.map((x) => { const I = SERVER_ICON[x.id]; return (
          <ServerBtn key={x.id} label={x.name} on={server === x.id} badge={serverUnread(x.id)} onClick={() => { setServer(x.id); if (!x.channels.some((c) => c.id === key)) setKey(x.channels.find(c => c.name === 'general')?.id ?? x.channels[0].id) }}><I size={20} /></ServerBtn>
        ) })}
      </nav>

      <aside className="channels">
        <header><h2>{server === 'dm' ? 'Direct messages' : srv?.name ?? 'Channels'}</h2></header>
        <ul>
          {server !== 'dm' && general && !channels.some(c => c.id === general.id) && <Row on={false} n={count(general.id)} onClick={() => { setServer('hq'); open(general.id) }}><Hash size={16} />{general.name}</Row>}
          {server === 'dm' ? people.map((p) => <Row key={p.id} on={key === `dm:${p.id}`} n={count(`dm:${p.id}`)} onClick={() => open(`dm:${p.id}`)}><Avatar p={p} small status />{p.display_name}</Row>)
            : channels.map((c) => <Row key={c.id} on={key === c.id} n={count(c.id)} onClick={() => open(c.id)}><Hash size={16} />{c.name}</Row>)}
        </ul>
        {server !== 'dm' && !channels.length && <div className="chat-unavailable" role="status"><p>{s.error ?? 'Connect to the event hub to load your channels.'}</p><button className="btn" onClick={() => window.dispatchEvent(new Event('sentra:retry-transmission'))}>Reconnect</button></div>}
        {server === 'dm' && !people.length && <p className="chat-unavailable">No other staff are available yet.</p>}

      </aside>

      <main className="room">
        <header className="room-head">
          <button className="icon-btn room-back" onClick={() => setInRoom(false)} aria-label="Back to channels"><ArrowLeft size={18} /></button>
          {channel ? <><Hash size={18} /><b>{channel.name}</b><span>{channel.topic}</span></> : peer && <><Avatar p={peer} small status /><b>{peer.display_name}</b></>}
          {!s.live && <em className="sim-tag">Simulation</em>}
          <button className="icon-btn members-toggle" aria-pressed={showMembers} onClick={() => setShowMembers((v) => !v)} aria-label="Member list" title="Member list"><Users size={17} /></button>
        </header>
        {s.network !== 'hub_online' && <p className="room-net" role="status">Hub not reachable. Your messages wait in the queue and send when a path is back; nothing is marked delivered before that.</p>}
        <Messages list={shown} staff={s.staff} />
        {guest && API ? <p className="guest-note" role="status">Guest view is read-only. Sign in to write messages.</p>
          : readOnly && <p className="guest-note" role="status">Only event admins can post announcements. Use General to chat.</p>}
        <Composer key={key} disabled={!canWrite} onSend={(body, priority, onStored) => d({ type: 'send_message', to: peer ? { recipient: peer.id } : { channel: key }, body, priority, onStored })}
          placeholder={channel ? `Message #${channel.name}` : `Message ${peer?.display_name.split(' · ')[0] ?? ''}`} />
      </main>

      {showMembers && <aside className="members" aria-label="Members">
        <h3>{srv ? srv.name : 'Everyone'} · {s.staff.length} members</h3>
        {MEMBER_GROUPS.map((st) => { const g = s.staff.filter((p) => p.status === st); return g.length > 0 && (
          <section key={st}>
            <h4>{STAFF_STATUS_LABEL[st]} — {g.length}</h4>
            {g.map((p) => (
              <button key={p.id} className={`member member--${p.status}`} onClick={() => { if (p.id !== ME) { setServer('dm'); open(`dm:${p.id}`) } }} title={p.id === ME ? 'You' : `Message ${p.display_name}`}>
                <Avatar p={p} small status /><span><b style={{ color: ROLE_COLOR[p.roles[0]] }}>{p.display_name}{p.id === ME && ' (you)'}</b><small>{ROLE_LABEL[p.roles[0]]}</small></span>
              </button>
            ))}
          </section>
        ) })}
      </aside>}
    </section>
  )
}

function ServerBtn({ label, on, badge, onClick, children }: { label: string; on: boolean; badge: Message[]; onClick: () => void; children: React.ReactNode }) {
  const urgent = badge.filter((m) => m.priority === 'critical' || m.priority === 'urgent').length
  return (
    <button className={`server${on ? ' is-on' : ''}${badge.length ? ' has-new' : ''}`} onClick={onClick} aria-pressed={on} title={label} aria-label={`${label}${badge.length ? `, ${badge.length} unread` : ''}`}>
      {children}{urgent > 0 && <span className="badge badge--red">{urgent}</span>}
    </button>
  )
}

function Row({ on, n, onClick, children }: { on: boolean; n: Message[]; onClick: () => void; children: React.ReactNode }) {
  const hot = n.some((m) => m.priority === 'critical')
  return <li><button className={`ch${on ? ' is-on' : ''}${n.length ? ' has-new' : ''}`} onClick={onClick} aria-current={on || undefined}>
    {children}{n.length > 0 && <span className={`badge${hot ? ' badge--red' : ''}`}>{n.length}</span>}
  </button></li>
}

export function Avatar({ p, small, status }: { p?: Staff; small?: boolean; status?: boolean }) {
  const c = (p && ROLE_COLOR[p.roles[0]]) ?? '#8b908b'
  return <span className={`avatar${small ? ' avatar--sm' : ''}`} style={{ '--c': c } as React.CSSProperties} aria-hidden>
    {p ? initials(p.display_name) : '?'}{status && p && <i style={{ background: STAFF_COLOR[p.status] }} />}
  </span>
}

function Messages({ list, staff }: { list: Message[]; staff: Staff[] }) {
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [list.length])
  const who = useMemo(() => new Map(staff.map((p) => [p.id, p])), [staff])
  if (!list.length) return <div className="msgs"><p className="empty">No messages yet. Say what you see, where.</p></div>
  return (
    <div className="msgs" role="log" aria-live="polite">
      {list.map((m, i) => {
        const prev = list[i - 1]
        const grouped = prev && prev.sender_id === m.sender_id && Date.parse(m.created_at) - Date.parse(prev.created_at) < 5 * 60_000 && m.priority === prev.priority
        const p = who.get(m.sender_id), mine = m.sender_id === ME
        const [zone, text] = m.body.match(/^\[(.+?)\] ([\s\S]*)$/)?.slice(1) ?? [null, m.body]
        const [Icon, label] = STATE[m.delivery_state]
        return (
          <article key={m.id} className={`msg msg--${m.priority}${grouped ? ' is-grouped' : ''}${mine ? ' is-mine' : ''}`}>
            {!grouped && <Avatar p={p} />}
            <div className="msg-body">
              {!grouped && <header><b style={{ color: (p && ROLE_COLOR[p.roles[0]]) ?? undefined }}>{p?.display_name ?? 'Unknown'}</b><time>{time(m.created_at)}</time>
                {(m.priority === 'critical' || m.priority === 'urgent') && <span className={`prio prio--${m.priority}`}>{m.priority}</span>}</header>}
              <p>{zone && <span className="zone-tag"><MapPin size={11} />{zone}</span>}{text}</p>
              {mine && <span className={`dstate dstate--${m.delivery_state}`} title={label}><Icon size={13} />{m.delivery_state === 'delivered' || m.delivery_state === 'read' ? '' : label}</span>}
            </div>
          </article>
        )
      })}
      <div ref={end} />
    </div>
  )
}

function Composer({ onSend, placeholder, disabled = false }: { disabled?: boolean; onSend: (body: string, p: Priority, onStored: () => void) => void; placeholder: string }) {
  const [text, setText] = useState('')
  const [priority, setPriority] = useState<Priority>('normal')
  const [zone, setZone] = useState('')
  const [options, setOptions] = useState(false) // phones: priority and zone sit behind one button
  const send = (body = text) => {
    if (disabled || !body.trim()) return
    const z = ZONES.find((x) => x.id === zone)
    onSend(z ? `[${z.name}] ${body.trim()}` : body.trim(), priority, () => { setText(''); setPriority('normal') })
  }
  return (
    <form className="composer" onSubmit={(e) => { e.preventDefault(); send() }}>
      <div className="quick" role="group" aria-label="Quick replies">
        {QUICK.map((q) => <button type="button" key={q} className="chip" disabled={disabled} onClick={() => send(q)}>{q}</button>)}
      </div>
      <div className={`compose-box prio-${priority}${options || zone || priority !== 'normal' ? ' show-options' : ''}`}>
        <button type="button" className="compose-options" aria-label="Priority and zone" aria-expanded={options} onPointerDown={(e) => e.preventDefault()} onClick={() => setOptions((v) => !v)}><SlidersHorizontal size={18} /></button>
        <select value={priority} onChange={(e) => setPriority(e.target.value as Priority)} aria-label="Priority">
          <option value="low">Low</option><option value="normal">Normal</option><option value="urgent">Urgent</option><option value="critical">Critical</option>
        </select>
        <select value={zone} onChange={(e) => setZone(e.target.value)} aria-label="Attach zone" className="zone-pick">
          <option value="">No zone</option>
          {ZONES.map((z) => <option key={z.id} value={z.id}>{z.name}</option>)}
        </select>
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={placeholder} aria-label="Message" disabled={disabled} maxLength={2000} enterKeyHint="send" />
        <button className="send" aria-label="Send" disabled={disabled || !text.trim()}><Send size={18} /></button>
      </div>
    </form>
  )
}
