// Line-up risk estimate. Every number here is a planning assumption, not a measurement:
// there is no real incident history to calibrate against. Change the tables, not the code.
import { DISPUTED, genreOf, TIMETABLE, type Genre } from './lineup'

/** 0 (none) to 3 (high). */
export const PROFILE: Record<Genre, { energy: number; moshPit: number; alcohol: number }> = {
  rage: { energy: 3, moshPit: 3, alcohol: 2 },
  trap: { energy: 3, moshPit: 2, alcohol: 2 },
  hiphop: { energy: 2, moshPit: 1, alcohol: 2 },
  pop: { energy: 2, moshPit: 0, alcohol: 1 },
  manele: { energy: 2, moshPit: 0, alcohol: 3 },
  electronic: { energy: 2, moshPit: 1, alcohol: 2 },
  unknown: { energy: 2, moshPit: 1, alcohol: 2 },
}
/** Assumed full-house size of each stage area. Nibiru Arena is not on our venue map. */
export const STAGE_SIZE: Record<string, number> = { 'Main Stage': 25000, 'Essence Stage': 8000, 'Nibiru Arena': 3000 }
export const STAGES = Object.keys(STAGE_SIZE)

/** Minutes after midnight of the festival day; 00:00–11:59 counts as the night after. */
export const toMin = (t: string) => { const [h, m] = t.split(':').map(Number); return (h < 12 ? h + 24 : h) * 60 + m }
export const clock = (min: number) => `${String(Math.floor(min / 60) % 24).padStart(2, '0')}:${String(min % 60).padStart(2, '0')}`

/** How full the area gets, and how much worse the same crowd is late at night. */
export const fill = (min: number) => (min < 20 * 60 ? 0.35 : min < 22 * 60 ? 0.6 : min < 27 * 60 ? 1 : 0.6)
export const fatigue = (min: number) => (min < 23 * 60 ? 1 : min < 27 * 60 ? 1.25 : 1.1)

/** One person per this much load (expected people × genre weight × late-night factor), never below the minimum. */
export const STAFFING = { loadPerMedic: 10000, loadPerGuard: 1500, minMedics: 2, minSecurity: 4 }

/** `from` is the multiple of that stage's own median half hour. */
export const LEVELS = [
  { level: 'Very high', from: 1.4 },
  { level: 'High', from: 1.15 },
  { level: 'Normal', from: 0.8 },
  { level: 'Low', from: 0 },
] as const

export interface Slot {
  day: number; stage: string; start: number; artist: string; genre: Genre; note?: string
  medical: number; security: number // multiples of the stage's median half hour
  medics: number; guards: number
  level: (typeof LEVELS)[number]['level']
}

export const sets = TIMETABLE.flatMap(([day, stage, line]) => {
  const parts = line.split('; ')
  return parts.slice(0, -1).map((p, i) => ({
    day, stage, artist: p.slice(6), start: toMin(p.slice(0, 5)),
    end: toMin((parts[i + 1] ?? '').slice(0, 5)),
  }))
})

const median = (v: number[]) => [...v].sort((a, b) => a - b)[Math.floor(v.length / 2)]

export function riskSlots(): Slot[] {
  const raw = sets.flatMap((s) => {
    const genre = genreOf(s.artist, s.stage), p = PROFILE[genre]
    const out = []
    // half-hour grid: a set owns the half hours it covers at their midpoint
    for (let t = Math.ceil((s.start - 15) / 30) * 30; t + 15 < s.end; t += 30) {
      const base = STAGE_SIZE[s.stage] * fill(t) * fatigue(t)
      out.push({
        day: s.day, stage: s.stage, start: t, artist: s.artist, genre, note: DISPUTED[`${s.day} ${s.artist}`],
        medical: base * (1 + 0.25 * p.energy + 0.3 * p.alcohol + 0.2 * p.moshPit),
        security: base * (1 + 0.1 * p.energy + 0.3 * p.alcohol + 0.35 * p.moshPit),
      })
    }
    return out
  })
  const usual = new Map(STAGES.map((st) => {
    const mine = raw.filter((r) => r.stage === st)
    return [st, { medical: median(mine.map((r) => r.medical)), security: median(mine.map((r) => r.security)) }]
  }))
  return raw.map((r) => {
    const u = usual.get(r.stage)!, medical = r.medical / u.medical, security = r.security / u.security
    return {
      ...r, medical, security,
      medics: Math.max(STAFFING.minMedics, Math.ceil(r.medical / STAFFING.loadPerMedic)),
      guards: Math.max(STAFFING.minSecurity, Math.ceil(r.security / STAFFING.loadPerGuard)),
      level: LEVELS.find((l) => Math.max(medical, security) >= l.from)!.level,
    }
  })
}

/** Consecutive half hours at High or above on one stage, biggest medical need first. */
export function peaks(slots: Slot[]) {
  const out: { stage: string; start: number; end: number; medical: number; security: number; medics: number; guards: number; level: 'High' | 'Very high'; artists: string[] }[] = []
  for (const s of [...slots].sort((a, b) => a.stage.localeCompare(b.stage) || a.start - b.start)) {
    if (s.level !== 'High' && s.level !== 'Very high') continue
    const last = out.at(-1)
    if (last && last.stage === s.stage && last.end === s.start) {
      last.end += 30
      for (const k of ['medical', 'security', 'medics', 'guards'] as const) last[k] = Math.max(last[k], s[k])
      if (s.level === 'Very high') last.level = s.level
      if (!last.artists.includes(s.artist)) last.artists.push(s.artist)
    } else out.push({ stage: s.stage, start: s.start, end: s.start + 30, medical: s.medical, security: s.security, medics: s.medics, guards: s.guards, level: s.level, artists: [s.artist] })
  }
  return out.sort((a, b) => b.medics - a.medics || b.medical - a.medical)
}
