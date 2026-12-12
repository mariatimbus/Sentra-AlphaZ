// M4-22 verifiable export. A report is plain JSON that carries the SHA-256 of its own body and of the incidents CSV
// exported with it, so anyone can check later that neither file was changed.
import type { Incident, TimelineEntry } from './types'

/** SHA-256 hex of a UTF-8 string. Synchronous and dependency-free: crypto.subtle is missing on plain http://<lan-ip> pages. */
export function sha256(text: string): string {
  const K = Uint32Array.from([...Array(64)].map((_, i) => {
    const prime = [...Array(312)].map((_, n) => n).filter((n) => n > 1 && [...Array(n)].every((_, d) => d < 2 || n % d))[i]
    return (Math.cbrt(prime) % 1) * 2 ** 32
  }))
  const H = Uint32Array.from([2, 3, 5, 7, 11, 13, 17, 19].map((p) => (Math.sqrt(p) % 1) * 2 ** 32))
  const bytes = new TextEncoder().encode(text)
  const len = Math.ceil((bytes.length + 9) / 64) * 64
  const m = new Uint8Array(len); m.set(bytes); m[bytes.length] = 0x80
  const dv = new DataView(m.buffer)
  dv.setUint32(len - 8, Math.floor((bytes.length * 8) / 2 ** 32)); dv.setUint32(len - 4, (bytes.length * 8) >>> 0)
  const w = new Uint32Array(64), r = (x: number, n: number) => (x >>> n) | (x << (32 - n))
  for (let o = 0; o < len; o += 64) {
    for (let t = 0; t < 64; t++) w[t] = t < 16 ? dv.getUint32(o + t * 4)
      : (r(w[t - 2], 17) ^ r(w[t - 2], 19) ^ (w[t - 2] >>> 10)) + w[t - 7] + (r(w[t - 15], 7) ^ r(w[t - 15], 18) ^ (w[t - 15] >>> 3)) + w[t - 16]
    let [a, b, c, d, e, f, g, h] = H
    for (let t = 0; t < 64; t++) {
      const t1 = (h + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[t] + w[t]) >>> 0
      const t2 = ((r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c))) >>> 0
      ;[h, g, f, e, d, c, b, a] = [g, f, e, (d + t1) >>> 0, c, b, a, (t1 + t2) >>> 0]
    }
    ;[a, b, c, d, e, f, g, h].forEach((v, i) => { H[i] = H[i] + v })
  }
  return [...H].map((v) => v.toString(16).padStart(8, '0')).join('')
}

const CSV_COLS = ['id', 'created_at', 'updated_at', 'category', 'priority', 'status', 'zone_id', 'latitude', 'longitude', 'location_source', 'accuracy_m', 'reporter_id', 'assignee_id', 'version', 'description'] as const
const cell = (v: unknown) => { const s = v === null || v === undefined ? '' : String(v); return /[",\n\r]/.test(s) || /^[=+\-@]/.test(s) ? `"${(/^[=+\-@]/.test(s) ? "'" : '') + s.replace(/"/g, '""')}"` : s }

/** One row per incident; text that a spreadsheet would run as a formula is quoted and prefixed with '. */
export function incidentsCsv(incidents: Incident[]): string {
  const rows = incidents.map((i) => [i.id, i.created_at, i.updated_at, i.category, i.priority, i.status, i.location.zone_id, i.location.coordinates?.latitude, i.location.coordinates?.longitude, i.location.source, i.location.accuracy_m, i.reporter_id, i.assignee_id, i.version, i.description])
  return [CSV_COLS.join(','), ...rows.map((r) => r.map(cell).join(','))].join('\r\n') + '\r\n'
}

export interface ReportBody {
  kind: 'sentra.incident-report'
  version: 1
  event_id: string
  generated_at: string
  data_source: 'live' | 'simulation' // simulation reports describe synthetic demo data, never a real event
  analytics: unknown // the backend's audit-log analytics, or null when there is none
  incidents: Incident[]
  timeline: TimelineEntry[]
  files: { 'incidents.csv': string } // SHA-256 of the CSV exported alongside
}
export type Report = ReportBody & { sha256: string }

/** The report and its CSV, with every hash filled in. */
export function buildReport(body: Omit<ReportBody, 'kind' | 'version' | 'files'>): { json: string; csv: string; report: Report } {
  const csv = incidentsCsv(body.incidents)
  const full: ReportBody = { kind: 'sentra.incident-report', version: 1, ...body, files: { 'incidents.csv': sha256(csv) } }
  const report: Report = { ...full, sha256: sha256(JSON.stringify(full)) }
  return { json: JSON.stringify(report, null, 2), csv, report }
}

export type Verdict = { ok: true; report: Report } | { ok: false; reason: string }

/** Checks a report file (and optionally its CSV) against the hashes it carries. */
export function verifyReport(json: string, csv?: string): Verdict {
  let parsed: Report
  try { parsed = JSON.parse(json) } catch { return { ok: false, reason: 'This is not a JSON file.' } }
  if (parsed?.kind !== 'sentra.incident-report' || typeof parsed.sha256 !== 'string') return { ok: false, reason: 'This is not a SENTRA report.' }
  const { sha256: claimed, ...body } = parsed
  if (sha256(JSON.stringify(body)) !== claimed) return { ok: false, reason: 'The report was changed after it was exported.' }
  if (csv !== undefined && sha256(csv) !== parsed.files?.['incidents.csv']) return { ok: false, reason: 'The CSV does not belong to this report, or it was changed.' }
  return { ok: true, report: parsed }
}
