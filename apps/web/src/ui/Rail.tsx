import { useState } from 'react'
import { ChartColumnBig, Beer, FileCheck2, GitCompareArrows, LayoutGrid, ListChecks, Nfc, Send, Siren, Square, Users, X } from 'lucide-react'
import './rail.css'

export type AdminTab = 'incidents' | 'people' | 'insights' | 'risk' | 'twin' | 'refill'
export type Place = 'map' | 'chat' | 'nfc' | 'transmit' | `admin:${AdminTab}`

/** The console's functions, one icon and one word each. Map and Chat stay in the top bar. */
export function Rail({ place, onGo, admin, guest, redOpen }: { place: Place; onGo: (p: Place) => void; admin: boolean; guest: boolean; redOpen: boolean }) {
  const [open, setOpen] = useState(false) // phones: the list is a sheet behind the Tools button
  const items: [Place, typeof Siren, string][] = [
    // guests see the functions that run on simulated data
    ...(admin || guest ? [
      ['admin:risk', ChartColumnBig, 'Risk'],
      ['admin:refill', Beer, 'Refill'],
      ['admin:twin', GitCompareArrows, 'What-if'],
      ['admin:incidents', ListChecks, 'Log'],
      ['admin:insights', FileCheck2, 'Reports'],
      ['admin:people', Users, 'Teams'],
    ] as [Place, typeof Siren, string][] : []),
    ...(guest ? [] : [['nfc', Nfc, 'Wristbands'], ['transmit', Send, 'Transmission']] as [Place, typeof Siren, string][]),
  ]
  return (
    <>
      <button type="button" className="rail-toggle" onClick={() => setOpen(true)} aria-expanded={open}><LayoutGrid size={20} />Tools</button>
      <nav className={`rail${open ? ' is-open' : ''}`} aria-label="Functions">
        <button type="button" className="rail-close" onClick={() => setOpen(false)}><X size={20} />Close</button>
        <a className="rail-sos" href="#emergency" aria-label="Emergency mode" onClick={() => setOpen(false)}><Siren size={22} />SOS</a>
        <a className={`rail-red${redOpen ? ' is-open-card' : ''}`} href="#red-card" onClick={() => setOpen(false)}><Square size={20} fill="currentColor" />Red card</a>
        {items.map(([to, Icon, name]) => (
          <button key={to} type="button" aria-current={place === to ? 'page' : undefined} onClick={() => { setOpen(false); onGo(to) }}>
            <Icon size={20} />{name}
          </button>
        ))}
      </nav>
    </>
  )
}
