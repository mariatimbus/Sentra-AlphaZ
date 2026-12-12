import { useEffect, useRef, useState, type ReactNode } from 'react'
import './hold.css'

const HOLD_MS = 2000

/** An alarm button: fires after a 2 s hold, so a pocket or a stray tap cannot send it. */
export function HoldButton({ onHeld, ask, className, children, hint }: { onHeld: () => void; ask: string; className: string; children: ReactNode; hint: string }) {
  const [holding, setHolding] = useState(false)
  const timer = useRef(0)
  useEffect(() => () => clearTimeout(timer.current), [])
  const press = () => {
    if (holding) return
    setHolding(true)
    timer.current = window.setTimeout(() => { setHolding(false); onHeld() }, HOLD_MS)
  }
  const release = () => { clearTimeout(timer.current); setHolding(false) }
  return (
    <button type="button" className={`hold ${className}${holding ? ' is-holding' : ''}`}
      onPointerDown={press} onPointerUp={release} onPointerLeave={release} onPointerCancel={release} onContextMenu={(e) => e.preventDefault()}
      onKeyDown={(e) => { if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) { e.preventDefault(); press() } }} onKeyUp={release} onBlur={release}
      // a screen reader activates without press and release: ask instead of holding
      onClick={(e) => { if (e.detail === 0 && !holding && window.confirm(ask)) onHeld() }}>
      {children}<small>{holding ? 'Keep holding…' : hint}</small>
    </button>
  )
}
