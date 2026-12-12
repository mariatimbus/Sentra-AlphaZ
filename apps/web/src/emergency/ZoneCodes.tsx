import { useMemo } from 'react'
import qrcode from 'qrcode-generator'
import { ZONES } from '../data/venue'
import { zoneCode } from './zone'
import './emergency.css'

/** Printable sheet: one code per zone, with the short name to type when the camera cannot read it. */
export function ZoneCodes({ onClose }: { onClose: () => void }) {
  const codes = useMemo(() => ZONES.map((z) => {
    const q = qrcode(0, 'H') // highest error correction: posters get scratched and wet
    q.addData(zoneCode(z.short)); q.make()
    return { z, src: q.createDataURL(8, 32) }
  }), [])
  return (
    <div className="em-codes">
      <header>
        <h1>Zone codes</h1>
        <button type="button" className="em-btn" onClick={() => window.print()}>Print</button>
        <button type="button" className="em-btn" onClick={onClose}>Back</button>
      </header>
      <ul>{codes.map(({ z, src }) => <li key={z.id}><img src={src} alt={`QR code for ${z.name}`} /><b>{z.name}</b><span>{z.short}</span></li>)}</ul>
    </div>
  )
}
