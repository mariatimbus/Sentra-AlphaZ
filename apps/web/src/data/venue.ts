// Beach Please at Nibiru, Costinești, rebuilt in 3D from the festival's official (isometric) map.
// Everything is picked in that map's pixels and un-projected to the ground: +x runs along str. Henri Coandă,
// +z along str. Emil Costinescu. The official map is an illustration, so metres are approximate.

export const EVENT_ID = '00000000-0000-0000-0000-000000000001'
const ORIGIN = { lat: 44.2468, lon: 28.6362 }
const M_PER_DEG_LAT = 111_320
const M_PER_DEG_LON = 111_320 * Math.cos((ORIGIN.lat * Math.PI) / 180)

export const toLatLon = (x: number, z: number) => ({
  latitude: +(ORIGIN.lat - z / M_PER_DEG_LAT).toFixed(6),
  longitude: +(ORIGIN.lon + x / M_PER_DEG_LON).toFixed(6),
})
export const toXZ = (c: { latitude: number; longitude: number }): [number, number] => [
  (c.longitude - ORIGIN.lon) * M_PER_DEG_LON,
  (ORIGIN.lat - c.latitude) * M_PER_DEG_LAT,
]

type P = [number, number]
// The map's ground axes, measured on the roads: Henri Coandă (864, 490) and Emil Costinescu (-870, 460) px.
const U = [0.87, 0.493], V = [-0.884, 0.467], DET = U[0] * V[1] - U[1] * V[0]
const O: P = [882, 868] // map pixel that becomes the scene origin
export const S = 0.55 // metres per map unit
/** Official map pixel → ground [x, z] in metres. */
export const iso = ([px, py]: P): P => {
  const dx = px - O[0], dy = py - O[1]
  return [((dx * V[1] - dy * V[0]) / DET) * S, ((U[0] * dy - U[1] * dx) / DET) * S]
}
const m = iso

export type ZoneKind = 'stage' | 'gate' | 'service' | 'camp' | 'hospitality' | 'parking'
export interface Zone {
  id: string
  name: string
  short: string
  kind: ZoneKind
  poly: P[] // metres
  x: number // centroid
  z: number
  r: number // rough inner radius, for scattering
  capacity: number
}

const zid = (n: number) => `00000000-0000-0000-0000-0000000002${String(n).padStart(2, '0')}`
function zone(n: number, name: string, short: string, kind: ZoneKind, pts: P[], capacity: number): Zone {
  const p = pts.map(m)
  const x = p.reduce((a, q) => a + q[0], 0) / p.length
  const z = p.reduce((a, q) => a + q[1], 0) / p.length
  const r = Math.min(...p.map((q) => Math.hypot(q[0] - x, q[1] - z))) * 0.6
  return { id: zid(n), name, short, kind, poly: p, x, z, r, capacity }
}

/** The zone containing ground point (x, z), else the one whose centre is nearest. */
export function zoneAt(x: number, z: number): Zone {
  const inside = (p: P[]) => p.reduce((c, a, i) => { const b = p[(i + 1) % p.length]; return (a[1] > z) !== (b[1] > z) && x < a[0] + ((z - a[1]) / (b[1] - a[1])) * (b[0] - a[0]) ? !c : c }, false)
  return ZONES.find((zn) => inside(zn.poly)) ?? ZONES.reduce((best, zn) => (Math.hypot(zn.x - x, zn.z - z) < Math.hypot(best.x - x, best.z - z) ? zn : best))
}

export const ZONES: Zone[] = [
  zone(1, 'Main Stage', 'MAIN', 'stage', [[930, 690], [1125, 575], [1340, 700], [1150, 830]], 25000),
  zone(2, 'Essence Stage', 'ESSENCE', 'stage', [[610, 560], [745, 480], [860, 560], [720, 640]], 8000),
  zone(3, 'Restaurants', 'FOOD', 'hospitality', [[470, 740], [520, 705], [730, 835], [680, 875]], 4000),
  zone(4, 'Check-in · beach', 'CHECK-IN', 'gate', [[760, 90], [960, 0], [1020, 40], [820, 135]], 3000),
  zone(5, 'VIP platform', 'VIP', 'hospitality', [[1180, 845], [1345, 752], [1410, 790], [1238, 883]], 1200),
  zone(6, 'Hospital', 'MED', 'service', [[1100, 925], [1150, 895], [1200, 945], [1150, 975]], 80),
  zone(7, 'Staff HQ (assumed)', 'HQ', 'service', [[1150, 480], [1215, 445], [1265, 500], [1200, 535]], 60),
  zone(8, 'Camping', 'CAMP', 'camp', [[-55, 697], [137, 607], [200, 690], [895, 1128], [802, 1175]], 12000),
  zone(9, 'Camping check-in', 'CAMP IN', 'gate', [[0, 570], [55, 545], [95, 620], [30, 650]], 800),
  zone(10, 'Ferris wheel', 'FUN', 'hospitality', [[720, 930], [790, 885], [865, 945], [795, 990]], 1500),
  zone(11, 'Tram Stage', 'TRAM', 'stage', [[295, 560], [370, 515], [445, 580], [365, 630]], 3000),
  zone(12, 'Parking', 'PARK', 'parking', [[650, 1390], [1010, 1190], [1764, 1600], [1450, 1735]], 3000),
  zone(13, 'Entrance from Costinești', 'ENTRY', 'gate', [[770, 250], [860, 210], [925, 290], [830, 340]], 2500),
]

export const zoneById = (id: string | null) => ZONES.find((z) => z.id === id)

export interface MeshNode { id: string; label: string; x: number; z: number; hub?: boolean }
const node = (id: string, label: string, p: P, hub = false): MeshNode => { const [x, z] = m(p); return { id, label, x, z, hub } }
// Gateway phones and relays. Positions are synthetic.
export const MESH_NODES: MeshNode[] = [
  node('hub', 'Edge Hub', [1205, 490], true),
  node('n1', 'Check-in', [900, 70]),
  node('n2', 'Entrance', [845, 280]),
  node('n3', 'Essence FOH', [735, 560]),
  node('n4', 'Tram stage', [370, 575]),
  node('n5', 'Restaurants', [600, 790]),
  node('n6', 'Main FOH', [1030, 700]),
  node('n7', 'Main pit', [1230, 650]),
  node('n8', 'VIP', [1300, 820]),
  node('n9', 'Hospital', [1150, 935]),
  node('n10', 'Ferris wheel', [790, 940]),
  node('n11', 'Camp W', [200, 720]),
  node('n12', 'Camp E', [650, 980]),
  node('n13', 'Parking', [1150, 1300]),
]
export const MESH_LINKS: [string, string][] = [
  ['hub', 'n7'], ['hub', 'n6'], ['n6', 'n7'], ['n7', 'n8'], ['n8', 'n9'], ['n9', 'n10'], ['n10', 'n5'], ['n5', 'n3'],
  ['n3', 'n2'], ['n2', 'n1'], ['n3', 'n4'], ['n4', 'n11'], ['n11', 'n12'], ['n12', 'n10'], ['n9', 'n13'], ['n6', 'n3'],
]
