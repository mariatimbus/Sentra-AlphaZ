import { useEffect, useRef, useState } from 'react'
import { Camera, Download, ShieldCheck, Trash2 } from 'lucide-react'
import { maskMore, redact, type RedactedPhoto } from '../photo/privacy'
import type { Suggestion } from '../photo/policy'

export function PhotoReport({ onSuggestion, onBlocked }: { onSuggestion: (value: Suggestion) => void; onBlocked: (blocked: boolean) => void }) {
  const [photo, setPhoto] = useState<RedactedPhoto | null>(null)
  const [status, setStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const [maskingBusy, setMaskingBusy] = useState(false)
  const [reviewed, setReviewed] = useState(false)
  const [error, setError] = useState('')
  const worker = useRef<Worker | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const job = useRef(0)
  const masking = useRef(false)
  const stop = () => { worker.current?.terminate(); worker.current = null; if (timer.current) clearTimeout(timer.current) }
  useEffect(() => () => { job.current++; stop() }, [])
  const remove = () => { job.current++; stop(); setPhoto(null); setStatus(''); setError(''); setBusy(false); setMaskingBusy(false); setReviewed(false); onBlocked(false) }

  const choose = async (file: File) => {
    stop()
    const id = ++job.current
    setPhoto(null); setError(''); setReviewed(false); setBusy(true); setMaskingBusy(false); onBlocked(true)
    setStatus('Finding and obscuring faces on this device…')
    try {
      const safe = await redact(file)
      if (id !== job.current) return
      setPhoto(safe)
      if (safe.fullBlur) {
        setStatus('Face detection was unavailable, so the entire image was obscured. Complete the report manually.')
        setBusy(false); return
      }
      setStatus('Preparing on-device model… first download may take several minutes.')
      const w = new Worker(new URL('../photo/classify.worker.ts', import.meta.url), { type: 'module' })
      worker.current = w
      const fail = (message: string) => {
        if (id !== job.current) return
        stop(); setBusy(false); setError(message); setStatus('Photo protected. Complete the report manually.')
      }
      const keepAlive = () => {
        if (timer.current) clearTimeout(timer.current)
        timer.current = setTimeout(() => fail('The local model stopped responding. Retry on Wi-Fi, or complete the report manually.'), 3 * 60_000)
      }
      w.onerror = () => fail('Photo analysis could not start on this device. You can still file a manual report.')
      keepAlive()
      w.onmessage = (event: MessageEvent<{ type: string; text?: string; suggestion?: Suggestion | null }>) => {
        if (id !== job.current) return
        if (event.data.type === 'progress') { keepAlive(); return setStatus(event.data.text ?? 'Analysing…') }
        if (event.data.type === 'error') return fail(event.data.text ?? 'Analysis failed. Complete the report manually.')
        const result = event.data.suggestion
        if (result && !result.reviewOnly) {
          onSuggestion(result)
          setStatus(`Suggested: ${result.type} · ${result.priority}. Model score ${Math.round(result.score * 100)}% (not a probability). Review and edit the report.`)
        } else setStatus('No reliable incident type recognised. Choose category and priority manually; a normal-looking photo does not rule out an emergency.')
        stop(); setBusy(false)
      }
      w.postMessage({ image: safe.url })
    } catch (e) {
      if (id !== job.current) return
      setError(e instanceof Error ? e.message : 'This image could not be processed. Try JPEG or PNG.')
      setBusy(false); onBlocked(false)
    }
  }

  const addMask = async (x?: number, y?: number) => {
    if (!photo || busy || masking.current) return
    masking.current = true
    setMaskingBusy(true)
    setReviewed(false); onBlocked(true)
    const id = job.current
    try {
      const next = await maskMore(photo, x === undefined || y === undefined ? undefined : { x: x - 65, y: y - 65, width: 130, height: 130 })
      if (id === job.current) setPhoto(next)
    } catch { setError('Could not add a mask. Remove the photo and continue manually.') }
    finally { masking.current = false; if (id === job.current) setMaskingBusy(false) }
  }

  return (
    <section className="photo-report" aria-label="Photo to incident">
      <h4><Camera size={17} />Photo → incident</h4>
      <p className="hint">Take a photo to suggest fire, a fight, a person down or a leak. Analysis stays on this device. First use downloads the model; keep the app open.</p>
      <label className="btn photo-pick"><Camera size={16} />{photo || busy ? 'Replace photo' : 'Take or choose photo'}
        <input type="file" accept="image/jpeg,image/png,image/webp,image/heic,image/heif" capture="environment" aria-label="Incident photo" onChange={e => { const file = e.target.files?.[0]; e.target.value = ''; if (file) void choose(file) }} />
      </label>
      {status && <p className="hint" role="status">{status}</p>}
      {error && <p className="form-err" role="alert">{error}</p>}
      {photo && <>
        <button type="button" className="photo-preview" disabled={busy || maskingBusy} aria-label="Obscure another area of the photo" onClick={e => {
          const r = e.currentTarget.getBoundingClientRect()
          void addMask(e.detail === 0 ? photo.width / 2 : (e.clientX - r.left) / r.width * photo.width, e.detail === 0 ? photo.height / 2 : (e.clientY - r.top) / r.height * photo.height)
        }}><img src={photo.url} width={photo.width} height={photo.height} data-face-regions={photo.faces} alt="Local photo after automatic face obscuring" /></button>
        <p className="hint"><ShieldCheck size={14} />Faces detected are obscured; metadata is removed. Detection can miss people. Tap any missed face to obscure it, or obscure the entire image.</p>
        <div className="row">
          <button type="button" className="btn" disabled={busy || maskingBusy} onClick={() => void addMask()}>Obscure entire photo</button>
          <button type="button" className="btn" onClick={remove}><Trash2 size={14} />Remove</button>
        </div>
        <label className="photo-review"><input type="checkbox" checked={reviewed} disabled={busy || maskingBusy} onChange={e => { setReviewed(e.target.checked); onBlocked(!e.target.checked) }} />I checked the photo for missed faces and reviewed the report.</label>
        {reviewed && <a className="btn" href={photo.url} download="sentra-redacted-photo.jpg"><Download size={14} />Save protected copy</a>}
      </>}
      {busy && <button type="button" className="btn" onClick={remove}>Cancel photo analysis · report manually</button>}
      <p className="hint">Only the confirmed text report is sent. The photo is not attached or uploaded. Face obscuring alone does not guarantee GDPR compliance.</p>
    </section>
  )
}
