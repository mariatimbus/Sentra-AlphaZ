// Walk-mode collision, derived from the same traced structures the scenery draws.
import { BOOTHS, BOXES, CASH, HALLS } from './layout'
import { S, iso } from './venue'

type Reach = [number, number, number, number] // nearest corner x, y, reach left, reach right (map px)
const VIP: Reach = [1238, 883, 60, 172], MAIN: Reach = [1447, 735, 226, 30], ESSENCE: Reach = [790, 618, 36, 42]
const rects = [...BOXES.map((b): Reach => [b[0], b[1], b[2], b[3]]), ...HALLS.map((h) => h.at), ...[...CASH, ...BOOTHS].map(([x, y]): Reach => [x, y, 12, 12]), VIP, MAIN, ESSENCE]
  .map(([x, y, l, r]) => { const [x1, z1] = iso([x, y]); return { x0: x1 - (l * S) / 0.87, x1, z0: z1 - (r * S) / 0.884, z1 } })

/** True when a walker of radius r at ground point (x, z) would overlap a solid structure. */
export const blocked = (x: number, z: number, r = 0.4) => rects.some((b) => x > b.x0 - r && x < b.x1 + r && z > b.z0 - r && z < b.z1 + r)
