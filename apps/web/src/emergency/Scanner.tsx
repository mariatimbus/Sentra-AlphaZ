import { useEffect, useRef, useState } from 'react'
import jsQR from 'jsqr'
import { parseZoneCode } from './zone'
import type { Zone } from '../data/venue'

// missing on plain http (except localhost)
const canUseCamera = () => !!navigator.mediaDevices && 'getUserMedia' in navigator.mediaDevices

/** Camera scan of a zone code, with the typed short name always available. */
export function Scanner({ onZone, onClose }: { onZone: (z: Zone) => void; onClose: () => void }) {
  const video = useRef<HTMLVideoElement>(null)
  const found = useRef(onZone)
  useEffect(() => { found.current = onZone })
  const [camera, setCamera] = useState<'starting' | 'on' | 'off'>(canUseCamera() ? 'starting' : 'off')
  const [typed, setTyped] = useState('')
  const [err, setErr] = useState('')

  useEffect(() => {
    if (!canUseCamera()) return
    let stream: MediaStream | null = null, timer = 0, stopped = false
    const canvas = document.createElement('canvas')
    const look = () => {
      const v = video.current
      if (v && v.videoWidth) {
        const scale = Math.min(1, 640 / v.videoWidth)
        canvas.width = v.videoWidth * scale; canvas.height = v.videoHeight * scale
        const g = canvas.getContext('2d', { willReadFrequently: true })!
        g.drawImage(v, 0, 0, canvas.width, canvas.height)
        const code = jsQR(g.getImageData(0, 0, canvas.width, canvas.height).data, canvas.width, canvas.height)
        const z = code && parseZoneCode(code.data)
        if (z) return found.current(z)
        if (code) setErr('That QR code is not a SENTRA zone code.')
      }
      timer = window.setTimeout(look, 200)
    }
    navigator.mediaDevices.getUserMedia({ video: { facingMode: 'environment' } }).then(async (s) => {
      if (stopped) return s.getTracks().forEach((t) => t.stop())
      stream = s
      video.current!.srcObject = s
      await video.current!.play()
      setCamera('on'); look()
    }).catch(() => setCamera('off'))
    return () => { stopped = true; clearTimeout(timer); stream?.getTracks().forEach((t) => t.stop()) }
  }, [])

  return (
    <div className="em-scan" role="dialog" aria-label="Scan the zone code">
      <h2>Scan the zone code</h2>
      {camera === 'off'
        ? <p className="em-note">Camera not available (it needs permission, and HTTPS). Type the name printed under the code.</p>
        : <video ref={video} muted playsInline aria-label="Camera preview" />}
      <form onSubmit={(e) => { e.preventDefault(); const z = parseZoneCode(typed); if (z) onZone(z); else setErr(`No zone is called “${typed.trim()}”.`) }}>
        <label>Name under the code<input value={typed} onChange={(e) => { setTyped(e.target.value); setErr('') }} autoCapitalize="characters" autoComplete="off" placeholder="MAIN" /></label>
        <button className="em-btn" disabled={!typed.trim()}>Set zone</button>
      </form>
      {err && <p className="em-err" role="alert">{err}</p>}
      <button type="button" className="em-btn" onClick={onClose}>Cancel</button>
    </div>
  )
}
