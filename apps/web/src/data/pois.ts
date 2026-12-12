// Every numbered place and facility symbol picked off the official FESTIVAL MAP (pixel positions, then iso()).
// Nothing here is surveyed: positions come from an illustrated map, so all are estimates (about ±10 m).
import { iso } from './venue'

type P = [number, number]
export type PoiCategory = 'stage' | 'restaurant' | 'experience' | 'fun' | 'facility' | 'emergency' | 'access' | 'transport'

export interface Poi {
  id: string
  num?: number // number in the official map legend
  name: string
  category: PoiCategory
  px: P // official map pixel
  x: number // ground metres
  z: number
  size: [number, number] // footprint w × d, metres
  estimated: true // no surveyed position exists for any of these
}

export const CATEGORY: Record<PoiCategory, { label: string; color: string; about: string; size: [number, number] }> = {
  stage: { label: 'Stages & music spots', color: '#e24cf8', about: 'Stage or music spot.', size: [14, 10] },
  restaurant: { label: 'Restaurants', color: '#3fd4ff', about: 'Food vendor.', size: [7, 4] },
  experience: { label: 'Experiences', color: '#c084fc', about: 'Branded experience booth.', size: [6, 6] },
  fun: { label: 'Fun', color: '#ffd23f', about: 'Attraction.', size: [12, 12] },
  facility: { label: 'Facilities', color: '#7bd148', about: 'Festival facility.', size: [4, 4] },
  emergency: { label: 'Emergency', color: '#ff453a', about: 'First aid, medical or emergency exit.', size: [6, 6] },
  access: { label: 'Entrances & check-in', color: '#00ff00', about: 'Entrance, gate or check-in.', size: [12, 6] },
  transport: { label: 'Transport & parking', color: '#f3f1f7', about: 'Transport, parking or landing area.', size: [20, 12] },
}

const list: [PoiCategory, string, P, number?][] = [
  // stages (pink circles)
  ['stage', 'Main Stage', [1278, 665], 1], ['stage', 'Essence Stage', [774, 572], 2], ['stage', 'Tram Stage', [378, 588], 3],
  ['stage', 'Nuba Music Spot', [710, 686], 4], ['stage', 'Pananarama Music Spot by Kiss FM', [564, 492], 5],
  ['stage', 'Jägermeister Music Spot', [789, 690], 6], ['stage', 'Red Bull Music Spot', [887, 849], 7],
  ['stage', 'Porc Music Spot', [749, 767], 8], ['stage', 'Mafia Food Familia Music Spot', [727, 758], 9],
  ['stage', 'Domeniile Mitroi Music Spot', [746, 849], 10],
  // restaurants (cyan numbers)
  // 1-9: the official map floats these ~34 px out on the ground; here they sit at the front of their stall
  ['restaurant', 'Bao House', [501, 738], 1], ['restaurant', 'Treevi Pizza', [529, 753], 2], ['restaurant', 'La Mici', [554, 768], 3],
  ['restaurant', 'Cartofisserie', [577, 782], 4], ['restaurant', 'Splendid Chicken', [601, 796], 5], ['restaurant', 'August Rumenit', [630, 811], 6],
  ['restaurant', 'Burgr Factory', [657, 828], 7], ['restaurant', 'Noodle Pack', [680, 841], 8], ['restaurant', 'Burgerati', [702, 854], 9],
  ['restaurant', "Domino's Pizza", [816, 891], 10], ['restaurant', 'Burger Mafia', [695, 752], 11], ['restaurant', 'Pizza Mafia', [714, 741], 12],
  ['restaurant', 'Shaormeria Băneasa', [692, 727], 13], ['restaurant', 'Burgeria Cotroceni', [664, 689], 14],
  ['restaurant', 'Pescăria lui Matei', [637, 677], 15], ['restaurant', 'Texas BBQ', [614, 665], 16], ['restaurant', 'Famous Waffles', [591, 650], 17],
  ['restaurant', 'The Grillery Burger', [588, 623], 18], ['restaurant', 'MeatInc.', [761, 670], 19], ['restaurant', 'Eat Here Donuts', [920, 656], 20],
  ['restaurant', 'Pokka Churros', [540, 577], 21], ['restaurant', 'Eat Here Donuts', [374, 564], 22],
  // experiences (magenta numbers)
  ['experience', 'Oriflame', [954, 924], 1], ['experience', 'Takis', [1039, 913], 2], ['experience', 'Kent', [1000, 933], 3],
  ['experience', 'Lidl TikTok Corner', [1031, 867], 4], ['experience', 'Lidl Fresh Bar', [1021, 828], 5], ['experience', 'Coca-Cola', [1065, 867], 6],
  ['experience', 'Banca Transilvania', [991, 786], 7], ['experience', 'Studio Kiss FM', [947, 754], 8], ['experience', 'Hype by Kiddo', [817, 459], 9],
  ['experience', 'Head & Shoulders', [859, 837], 10], ['experience', 'Old Spice', [836, 825], 11], ['experience', 'Hama', [794, 834], 12],
  ['experience', 'Durex', [774, 822], 13], ['experience', 'Sprite', [755, 809], 14], ['experience', 'Corso', [773, 870], 15],
  ['experience', 'Beach Please Livestream Corner', [900, 795], 16], ['experience', 'Tuborg', [857, 746], 17], ['experience', 'glo BelleView', [1111, 592], 18],
  ['experience', 'Alka', [982, 565], 19], ['experience', 'Super Arena', [1096, 484], 20], ['experience', 'Velo', [528, 689], 21], ['experience', 'Fanta', [388, 630], 22],
  ['experience', 'Henkel', [462, 517], 23], ['experience', 'Skullcandy', [590, 485], 24], ['experience', 'Soundwave Tattoo', [637, 462], 25],
  ['experience', 'Unfazed', [658, 449], 26], ['experience', 'Southside Label Clothing', [680, 437], 27], ['experience', 'Contakt', [494, 474], 28],
  ['experience', 'Nazrawit', [511, 449], 29], ['experience', 'Alessio Barber Shop', [533, 434], 30], ['experience', 'Flash Tattoo', [556, 422], 31],
  ['experience', 'Spitale Publice din Bani Privați', [580, 410], 32], ['experience', 'Global Records Academy', [1014, 543], 33],
  ['experience', 'Capo Mafia', [737, 731], 34], ['experience', 'Beach Please Official Merch by Porc', [733, 796], 35], ['experience', 'Voyo', [910, 861], 36],
  // fun (yellow numbers)
  ['fun', 'Ferris wheel', [831, 974], 1], ['fun', 'Box', [758, 936], 2], ['fun', 'Box · Elite lounge', [1043, 584], 2], ['fun', 'Basketball court', [836, 800], 3], ['fun', 'Skate park', [814, 790], 4],
  // facilities
  ['facility', 'Toilets · Tram', [468, 686]], ['facility', 'Toilets · Essence', [955, 498]], ['facility', 'Toilets · south', [1045, 982]], ['facility', 'Toilets · VIP', [1289, 875]],
  ['facility', 'Cash point · Tram', [451, 635]], ['facility', 'Cash point · plaza', [588, 513]], ['facility', 'Cash point · entrance', [793, 394]],
  ['facility', 'Cash point · Elite lounge', [892, 687]], ['facility', 'Cash point · south gate', [859, 960]], ['facility', 'Cash point · hospital', [1149, 878]],
  ['facility', 'Cash point · VIP', [1327, 835]],
  ['facility', 'Help desk', [452, 490]], ['facility', 'Protecția Consumatorului (ANPC)', [472, 477]], ['facility', 'Lidl store', [341, 492]],
  ['facility', 'Lidl bakery', [378, 530]], ['facility', 'Coffee point · Five to Go', [572, 563]],
  ['facility', 'The Safe Zone · hydrate, relax, care', [670, 362]], ['facility', 'Free Wi-Fi', [705, 368]], ['facility', 'Free water', [698, 394]],
  ['facility', 'Free phone calls', [724, 384]], ['facility', 'Artist lounge', [1143, 503]], ['facility', 'Press area', [1185, 520]],
  ['facility', 'Fashion corner', [1064, 533]], ['facility', 'Elite lounge', [1023, 666]], ['facility', 'Golden Circle', [1300, 714]],
  ['facility', 'Golden Circle gate', [1175, 863]], ['facility', 'VIP platform', [1286, 818]],
  // emergency
  ['emergency', 'Hospital', [1148, 936]], ['emergency', 'Emergency services', [1183, 898]],
  ['emergency', 'First aid · Tram', [377, 657]], ['emergency', 'First aid · entrance', [790, 465]], ['emergency', 'First aid · Elite lounge', [868, 687]],
  ['emergency', 'First aid · hospital', [1104, 955]],
  ['emergency', 'Emergency exit · north', [695, 335]], ['emergency', 'Emergency exit · Essence', [682, 612]],
  ['emergency', 'Emergency exit · Main west', [964, 598]], ['emergency', 'Emergency exit · Main north', [1105, 566]],
  ['emergency', 'Emergency exit · VIP', [1455, 765]],
  // access
  ['access', 'Check-in · beach', [880, 70]], ['access', 'Beach Please entrance', [835, 300]], ['access', 'Access from Costinești', [720, 190]],
  ['access', 'Fast lane access · north', [768, 357]], ['access', 'Fast lane access · south', [975, 1035]], ['access', 'Camping check-in', [40, 600]],
  ['access', 'Access from camping', [930, 1080]], ['access', 'Access from parking lot', [1130, 1130]], ['access', 'Check-in · parking', [1070, 1190]],
  ['access', 'Access VIP', [1560, 700]],
  // transport
  ['transport', 'Railway crossing', [1040, 1080]], ['transport', 'Bus station', [1110, 1225]], ['transport', 'Bar & food parking', [980, 1230]],
  ['transport', 'Parking', [1220, 1600]], ['transport', 'Parking VIP', [1620, 740]], ['transport', 'Helicopter landing area', [1370, 1350]],
  ['transport', 'Camping', [400, 850]], ['transport', 'Teepee camping', [660, 1035]],
]

export const POIS: Poi[] = list.map(([category, name, px, num], i) => {
  const [x, z] = iso(px)
  return { id: `poi-${i + 1}`, num, name, category, px, x, z, size: CATEGORY[category].size, estimated: true }
})

export const poiById = (id: string | null) => POIS.find((p) => p.id === id)

/** Case- and accent-insensitive search on name, category and legend number. */
export function searchPois(q: string, cats?: Set<PoiCategory>): Poi[] {
  const norm = (s: string) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase()
  const n = norm(q.trim())
  return POIS.filter((p) => (!cats || cats.has(p.category)) &&
    (!n || norm(p.name).includes(n) || norm(CATEGORY[p.category].label).includes(n) || String(p.num ?? '') === n))
}
