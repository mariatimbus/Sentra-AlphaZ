// Beach, Please! 2026 timetable (8–12 July, Costinești), copied on 2026-12-12 from the primary source.
// Times are local; anything before 12:00 is the night after the festival day.
export const SOURCES = {
  primary: 'https://festivawl.com/festivals/beach-please/2026-set-times-bpf/',
  crossCheck: ['https://www.iconcert.ro/event/beach-please-festival-2026', 'https://www.radioimpuls.ro/miercuri-8-iulie-incepe-beach-please-2026-cine-sunt-artistii-care-vor-face-show-pe-scenele-de-la-costinesti-programul-pe-zile-si-ore-20536340'],
}

/** Where the sources disagree in a way that matters for staffing. Keyed by "day artist". */
export const DISPUTED: Record<string, string> = {
  '9 Playboi Carti': 'iConcert marks this set cancelled and lists the artist on 10 Jul around 04:10.',
}

// [day of July, stage, "start artist; start artist; …; end of last set"] (sets are back to back)
export const TIMETABLE: [number, string, string][] = [
  [8, 'Essence Stage', '18:00 Dulka; 18:40 Iorga; 19:30 Vanilla; 20:10 DJ Nano; 20:55 Lazy Ed; 21:35 DJ Lucian; 22:20 Killa Fonic; 23:15 Șatra B.E.N.Z.; 00:10 Albert NBN; 01:05 DJ Lucky; 02:05 Petre Ștefan; 02:55 Rava & Friends; 03:55'],
  [9, 'Main Stage', '18:00 Vanilla; 18:40 ApolloRed1; 19:30 Prettifun; 20:30 Xaviersobased; 21:10 Surprise Performance; 21:35 Erika Isac; 22:00 Surprise Performance; 22:25 Alex Velea; 23:20 Nemzzz; 01:20 Playboi Carti; 02:40 Albert NBN; 03:20 Badd G; 03:40 YNY Sebi; 04:20 IDK; 05:20'],
  [9, 'Essence Stage', '17:00 Hriscu; 17:45 DJ Oldskull; 18:55 Roza; 19:40 Ryaa; 20:25 Gheboasă; 21:20 DZWS & Lucawts; 22:15 Vanilla; 23:05 Petre Ștefan; 00:15 DJ Cash; 01:30 Tussin; 02:30 La Familia; 03:45 OG Eastbull; 04:45'],
  [9, 'Nibiru Arena', '20:00 DJ Woody; 21:10 U-Gin; 22:20 Mentol; 23:30 Serr; 00:40 Arias; 01:50 Nano; 03:00 Moonsound; 04:10 DJ Andi; 05:10'],
  [10, 'Main Stage', '18:00 Calinacho; 18:30 DJ Nano; 19:15 Marko Glass & Bvcovia; 20:15 Rich Amiri; 21:15 Jeleel; 21:55 Surprise Performance; 22:25 Puya; 23:35 Ski Mask the Slump God; 01:00 Yeat; 02:30 Ian x Azteca; 03:30 Oscar; 04:20 Rava; 05:20'],
  [10, 'Essence Stage', '17:00 Bad&Boujee; 18:30 Dizo; 19:10 Serotone; 19:55 Churo & Farcaș; 20:35 Arkanian; 21:20 Badd G; 22:25 Calinacho; 23:20 DJ Nano; 00:20 Remy Lewbel; 01:00 Robi; 02:00 IDK; 03:10 Killa Fonic; 04:20 New Era; 04:45 Close Vibe; 05:45'],
  [10, 'Nibiru Arena', '20:00 Hip-Hop Takeovers; 21:00'],
  [11, 'Main Stage', '18:00 Adelinmm; 18:50 Amuly; 19:40 Babasha; 21:00 INNA; 22:05 B.U.G. Mafia; 23:25 Quavo; 01:20 Future; 02:50 Che; 03:50 Nine Vicious; 04:35 Azteca; 05:35'],
  [11, 'Essence Stage', '17:00 Balkan; 17:30 Deyu; 18:40 DJ Kasa; 19:40 Cezar Gună; 20:20 Tomi Marfă; 21:10 Deliric x Silent Strike; 22:15 Vlad Flueraru; 23:15 Vlad Dobrescu; 00:15 DOC; 01:25 Maximilian; 02:40 Ian; 04:00 Tony One; 05:00'],
  [11, 'Nibiru Arena', '20:00 Lucas; 21:10 Sebbastian; 22:20 Manuel Riva; 23:30 N\'Amour DJ; 00:40 Dansen; 01:50 Lucian Bărbulescu; 03:00 Andrew Maze; 04:10 DJ Vndrei; 05:10'],
  [12, 'Main Stage', '18:00 Ursaru & Madatorricelli; 18:40 M.G.L.; 19:25 DJ Moon (Ken Carson DJ); 20:10 Surprise Performance; 20:40 Noua Unspe; 21:30 SoFaygo; 23:05 Tyla; 01:05 Don Toliver; 02:35 Homixide Gang; 03:35 Petre Ștefan; 04:15 Surprise Performance; 04:35 Azteca; 05:35'],
  [12, 'Essence Stage', '17:00 DJ Undoo; 18:40 Supernova; 20:20 Tania; 21:20 HVNDS; 22:20 M.G.L.; 23:10 Adelinmm; 23:55 Ursaru & Madatorricelli; 00:35 Blanco; 01:20 Candyboii; 02:10 Ian; 03:10 Rava & Friends; 04:10 Albert NBN; 05:10'],
  [12, 'Nibiru Arena', '20:00 Bergh C; 21:10 Lexi; 22:20 Andrew Dum; 23:30 AlbWho; 01:40 Hrișq; 03:20 Daniel Lupas; 04:25 Tania Nova; 05:25'],
]

export type Genre = 'rage' | 'trap' | 'hiphop' | 'pop' | 'manele' | 'electronic' | 'unknown'

// Assigned by the team from general knowledge of each act, not measured and not verified. Anyone not listed is "unknown".
const BY_GENRE: Record<Exclude<Genre, 'unknown'>, string> = {
  rage: 'Playboi Carti; Yeat; Ski Mask the Slump God; Homixide Gang; Che; Nine Vicious; Jeleel; Xaviersobased; Prettifun',
  trap: 'Future; Quavo; Don Toliver; SoFaygo; Rich Amiri; Ian; Azteca; Ian x Azteca; Rava; Amuly; Oscar',
  hiphop: 'Nemzzz; IDK; B.U.G. Mafia; La Familia; Puya; Șatra B.E.N.Z.; Killa Fonic; Albert NBN; Petre Ștefan; DOC; Maximilian; Deliric x Silent Strike; Vlad Dobrescu; Rava & Friends; Marko Glass & Bvcovia; Gheboasă',
  pop: 'INNA; Tyla; Alex Velea; Erika Isac',
  manele: 'Babasha',
  electronic: 'Manuel Riva; Lucian Bărbulescu; Andrew Maze; DJ Vndrei; DJ Andi; DJ Woody',
}
const GENRES = new Map(Object.entries(BY_GENRE).flatMap(([g, names]) => names.split('; ').map((n) => [n, g as Genre])))

export const genreOf = (artist: string, stage: string): Genre =>
  GENRES.get(artist) ?? (stage === 'Nibiru Arena' || artist.startsWith('DJ ') ? 'electronic' : 'unknown')
