// Canvas textures: lettering painted on the ground, and the atlas of round symbols, sponsor signs and road signs.
import * as THREE from 'three'
import { ICONS } from './icons'

export const loadFonts = () => Promise.all([document.fonts.load('60px Anton', 'BEACH Ăă'), document.fonts.load('800 60px Montserrat', '0123')])

const canvas = (w: number, h: number) => { const c = document.createElement('canvas'); c.width = w; c.height = h; return [c, c.getContext('2d')!] as const }
const texture = (c: HTMLCanvasElement) => { const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t }

/** Text stretched to fill its box edge to edge, as painted on the official map. */
export function textTexture(text: string, aspect: number, color: string, bg?: string) {
  const h = 128, [c, g] = canvas(Math.min(2048, Math.round(h * aspect)), h)
  if (bg) { g.fillStyle = bg; g.fillRect(0, 0, c.width, h) }
  g.font = '120px Anton'; g.fillStyle = color; g.textBaseline = 'alphabetic'
  const m = g.measureText(text), pad = bg ? 0.12 : 0.02
  const tall = m.actualBoundingBoxAscent + m.actualBoundingBoxDescent
  g.setTransform((c.width * (1 - 2 * pad * (bg ? 1 : 0))) / m.width, 0, 0, (h * (1 - 2 * pad)) / tall, bg ? c.width * pad : 0, h * pad + (m.actualBoundingBoxAscent * h * (1 - 2 * pad)) / tall)
  g.fillText(text, 0, 0)
  return texture(c)
}

const CELL = 128, COLS = 16
const LIME = '#9be83c', DARK = '#25241f'
const NUM: Record<string, [string, string]> = { stage: ['#e815ad', '#8ee53f'], restaurant: [DARK, '#22d3c5'], experience: ['#2a1b2e', '#a81bc9'], fun: [DARK, '#f2e94b'] }

function drawSymbol(g: CanvasRenderingContext2D, key: string) {
  const disc = (color: string, r = 62) => { g.fillStyle = color; g.beginPath(); g.arc(64, 64, r, 0, 7); g.fill() }
  const label = (t: string, font: string, color: string, y = 66, max = 100) => { g.font = font; g.fillStyle = color; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(t, 64, y, max) }
  const [kind, num] = key.split(':')
  if (num) { disc(NUM[kind][0]); return label(num, '800 74px Montserrat', NUM[kind][1], 68) }
  switch (key) {
    case 'toilet': disc(DARK); g.fillStyle = LIME
      for (const x of [43, 85]) { g.beginPath(); g.arc(x, 36, 9, 0, 7); g.fill(); g.beginPath(); if (x < 64) g.roundRect(x - 12, 48, 24, 28, 6); else { g.moveTo(x - 8, 48); g.lineTo(x + 8, 48); g.lineTo(x + 17, 80); g.lineTo(x - 17, 80) } g.fill(); g.fillRect(x - 8, 74, 7, 26); g.fillRect(x + 1, 74, 7, 26) }
      return
    case 'anpc': disc(DARK); return label('A.N.P.C.', '800 30px Montserrat', LIME)
    case 'VIP': disc(DARK); return label('VIP', '800 52px Montserrat', LIME)
    case 'L': disc(DARK); return label('L', '800 84px Montserrat', LIME)
    case 'gate': disc(DARK); g.strokeStyle = '#f0c04a'; g.lineWidth = 12; g.beginPath(); g.arc(64, 64, 40, 0, 7); return g.stroke()
    case 'safe': disc(DARK); [['#2fb3e8', 28], ['#f0c04a', 54], ['#2fb3e8', 80]].forEach(([c, y]) => { g.fillStyle = c as string; for (let i = 0; i < 4; i++) g.fillRect(26 + i * 20, y as number, 16, 20) }); return
    case 'lidl': disc('#e3262e'); disc('#fff000', 57); return label('LIDL', '800 46px Montserrat', '#0a3a8c', 68)
    case 'bt': disc('#f4f2ee'); g.strokeStyle = '#123a5c'; g.lineWidth = 7; g.beginPath(); g.moveTo(30, 34); g.lineTo(98, 34); g.lineTo(98, 70); g.quadraticCurveTo(94, 94, 64, 106); g.quadraticCurveTo(34, 94, 30, 70); g.closePath(); g.stroke(); return label('BT', '800 40px Montserrat', '#1b1b1b', 64)
    case 'coca': disc('#e8141c'); return label('Coca-Cola', 'italic 700 27px Georgia, serif', '#fff')
    case 'takis': disc('#f2d23c'); disc('#57309a', 58); return label('Takis', '38px Anton', '#f2e02c')
    case 'tuborg': disc('#1c8a4a'); disc('#fff', 57); return label('TUBORG', '800 22px Montserrat', '#1c8a4a')
    case 'rowdy': disc('#fff'); return label('✕', '800 50px Montserrat', '#1b1b1b')
    case 'noentry': disc('#fff'); disc('#e3262e', 56); g.fillStyle = '#fff'; return g.fillRect(24, 54, 80, 20)
    case 'nobus': disc('#fff'); g.strokeStyle = '#c8202a'; g.lineWidth = 13; g.beginPath(); g.arc(64, 64, 52, 0, 7); g.stroke(); g.fillStyle = '#222'; g.beginPath(); g.roundRect(42, 38, 44, 48, 6); g.fill(); g.fillStyle = '#fff'; return g.fillRect(48, 46, 32, 18)
    case 'way': g.fillStyle = '#fff'; g.beginPath(); g.roundRect(6, 6, 116, 116, 10); g.fill(); g.fillStyle = '#2f62d0'; g.beginPath(); g.roundRect(13, 13, 102, 102, 6); g.fill(); g.fillStyle = '#fff'; g.beginPath(); for (const [x, y] of [[64, 26], [92, 60], [74, 60], [74, 100], [54, 100], [54, 60], [36, 60]]) g.lineTo(x, y); return g.fill()
    case 'walker': g.strokeStyle = '#fff'; g.fillStyle = '#fff'; g.lineWidth = 12; g.lineCap = 'round'; g.lineJoin = 'round'; g.beginPath(); g.arc(68, 15, 11, 0, 7); g.fill()
      for (const l of [[[64, 34], [62, 70]], [[62, 70], [82, 92], [86, 120]], [[62, 70], [52, 96], [32, 116]], [[64, 38], [84, 52], [98, 62]], [[64, 38], [46, 48], [38, 68]]]) { g.beginPath(); l.forEach(([x, y]) => g.lineTo(x, y)); g.stroke() }
      return
  }
  disc(DARK)
  if (key === 'aid') { g.fillStyle = '#ff4a3d'; g.fillRect(28, 53, 72, 22); return g.fillRect(53, 28, 22, 72) }
  g.strokeStyle = LIME; g.lineWidth = 2.8; g.lineCap = g.lineJoin = 'round'
  g.translate(24, 24); g.scale(80 / 24, 80 / 24); if (key === 'shirt' || key === 'bar') { g.globalAlpha = 0.45; g.fillStyle = LIME; g.fill(new Path2D(ICONS[key])); g.globalAlpha = 1 }
  g.stroke(new Path2D(ICONS[key]))
}

export function symbolAtlas(keys: string[]) {
  const rows = Math.ceil(keys.length / COLS), [c, g] = canvas(CELL * COLS, CELL * rows)
  const uv: Record<string, [number, number, number, number]> = {}
  keys.forEach((k, i) => {
    const x = i % COLS, y = Math.floor(i / COLS)
    g.save(); g.translate(x * CELL, y * CELL); drawSymbol(g, k); g.restore()
    uv[k] = [x / COLS, 1 - (y + 1) / rows, (x + 1) / COLS, 1 - y / rows]
  })
  return { map: texture(c), uv }
}

/** The event wordmark on its green triangle, for the entrance and the map title. */
export function wordmark(title: boolean) {
  const [c, g] = canvas(1024, title ? 1088 : 768), y0 = title ? 320 : 0
  g.textAlign = 'center'; g.textBaseline = 'alphabetic'
  if (title) { g.fillStyle = '#fff'; g.font = '230px Anton'; g.fillText('FESTIVAL MAP', 512, 240, 960) }
  g.fillStyle = '#77f03c'; g.beginPath(); g.moveTo(90, y0 + 10); g.lineTo(934, y0 + 10); g.lineTo(512, y0 + 750); g.fill()
  g.translate(512, y0 + 300); g.rotate(-0.06); g.lineJoin = 'round'
  for (const [t, y, s] of [['BEACH,', 0, 250], ['PLEASE!', 230, 270]] as const) {
    g.font = `${s}px Anton`
    for (const d of [44, 30, 16]) { g.strokeStyle = g.fillStyle = '#0b1026'; g.lineWidth = 46; g.strokeText(t, d * 0.6, y + d, 960); g.fillText(t, d * 0.6, y + d, 960) }
    g.strokeStyle = '#0b1026'; g.lineWidth = 46; g.strokeText(t, 0, y, 960)
  }
  for (const [t, y, s] of [['BEACH,', 0, 250], ['PLEASE!', 230, 270]] as const) { g.font = `${s}px Anton`; g.fillStyle = '#fff'; g.fillText(t, 0, y, 960) }
  return texture(c)
}
