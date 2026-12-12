import type { CameraControls } from '@react-three/drei'
import { iso } from '../data/venue'
import { PX, VIEW_DIR } from './geo'

/** A long lens: close to the official map's parallel projection, while still a camera you can fly. */
export const FOV = 5

/** Look at a ground point from the official map's angle, with `span` metres of height in view; `turn` orbits (rad). */
export function flyTo(c: CameraControls | null, x: number, z: number, span: number, turn = 0, smooth = true) {
  const d = span / 2 / Math.tan((FOV * Math.PI) / 360), r = Math.hypot(VIEW_DIR.x, VIEW_DIR.z) * d, a = Math.PI / 4 + turn
  void c?.setLookAt(x + Math.sin(a) * r, VIEW_DIR.y * d, z + Math.cos(a) * r, x, 0, z, smooth)
}

/** Opening view: the official map framed across the panel, top edge up. */
export function home(c: CameraControls | null, el: HTMLElement | null, smooth: boolean) {
  const aspect = el ? el.clientWidth / el.clientHeight : 1.2
  // phones: just the festival grounds; wider screens: the whole official map, top edge up
  const narrow = !!el && el.clientWidth < 700, wide = narrow ? 1250 : 1764
  const tall = Math.min(narrow ? 1100 : 1768, wide / aspect)
  const [x, z] = iso(narrow ? [900, 690] : [882, tall / 2])
  flyTo(c, x, z, tall / PX, 0, smooth)
}
