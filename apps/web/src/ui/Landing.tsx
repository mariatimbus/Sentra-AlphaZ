// Public landing at / (also /about). The console lives at /app.
// Public and static; it loads none of the console (no map, no auth).
// All copy is the team's pitch deck (SENTRA vs. radios), translated. Do not add claims that are not in it.
import { ArrowRight, MonitorSmartphone, RadioTower, Server, Smartphone } from 'lucide-react'
import type { CSSProperties } from 'react'
import './landing.css'

type Card = { tag: string; title: string; text: string; bad?: boolean }

const WHY: Card[] = [
  { tag: 'The problem', title: 'Signal drops when it is needed', text: 'In a crowd the mobile network jams. Messages sent over the internet stop arriving.', bad: true },
  { tag: 'The solution', title: 'The staff’s own network', text: 'Phones and endpoints that send alerts directly, without the internet.' },
  { tag: 'The result', title: 'The whole team knows within seconds', text: 'What happened, where, and who is responding, however crowded it is.' },
]

const NUMBERS: [string, string][] = [
  ['~14×', 'cheaper'], ['~40 s', 'per incident, against ~90 s'], ['~€30k', 'for 5 days, against ~€425k'], ['~5 h', 'gained every day'],
]

// third value: the bar length, as a share of the larger of the two
const VERSUS: { what: string; rows: [string, string, number][]; note?: string }[] = [
  { what: 'Cost, 5 days', rows: [['Standard', '~€425k', 1], ['SENTRA', '~€30k', 30 / 425]], note: 'Standard: GPS radios, dispatch and staff. SENTRA: endpoints, servers and laptops.' },
  { what: 'Time per incident', rows: [['Standard', '~90 s', 1], ['SENTRA', '~40 s', 40 / 90]], note: '~90 s is the most that is possible with radios alone.' },
  { what: 'People connected', rows: [['Standard', '4,500', 1], ['SENTRA', '4,500+', 1]] },
]

const RADIO_COSTS: [string, string][] = [
  ['4,500 radios', '€90k'], ['Multi-slot chargers (750 × 6)', '€67k'], ['Losses and breakage (~2%)', '€40k'], ['Dispatchers and charging point', '€30k'],
  ['Repeaters, trunking, engineers', '€25k'], ['Headsets and microphones', '€22k'], ['ANCOM licences and transport', '€3k'],
]
const RADIO_UPGRADE: [string, string][] = [
  ['Doubled channels (repeaters, dispatchers)', '€55k'], ['Radios with GPS', '€45k'], ['GPS dispatch software', '€30k'], ['Incident software and operators', '€15k'],
]
const SENTRA_COSTS: [string, string][] = [
  ['8 dispatch laptops × ~€2k', '€16k'], ['200 ESP32 / Raspberry Pi endpoints × ~€25', '€5k'], ['Event licence', '€5k'], ['Edge hub (2 servers and UPS)', '€3k'],
  ['Installation', '€1k'], ['Staff phones (their own)', '€0'],
]

const Costs = ({ rows }: { rows: [string, string][] }) => <ul>{rows.map(([what, sum]) => <li key={what}><span>{what}</span><b>{sum === '€0' ? sum : `~${sum}`}</b></li>)}</ul>

const SCENARIOS: [string, string, string][] = [
  ['Medical emergency, network jammed', 'The volunteer reports it. The nearest crew is alerted within seconds.', '~40 s, against ~90 s with radios'],
  ['A zone loses its link', 'Phones in the zone carry on locally, through a Zone Hub, and sync when the link returns.', 'No incident lost'],
  ['A long queue at a bar', 'SENTRA sees the queues from festival-goers’ location and sends staff to refill.', 'Refill decided by SENTRA, in time'],
]

const STEPS = [
  ['Report', 'Volunteers send the incident from the app.'],
  ['Live alert', 'All users are warned within seconds.'],
  ['Respond', 'An available responder in the zone takes the incident.'],
  ['Resolved', 'The status updates for the whole team.'],
]

// the signal goes out along the chain and the answer comes back the same way
const PATH = [
  { icon: Smartphone, name: 'Staff phone', text: 'The incident is sent from the app.' },
  { icon: RadioTower, name: 'Endpoint', text: 'Carries alerts directly, without the internet.' },
  { icon: Server, name: 'Edge Hub', text: 'The server on site.' },
  { icon: MonitorSmartphone, name: 'Dispatch laptop', text: 'A responder in the zone takes the incident.' },
]

const FACTS = [
  ['Within seconds', 'from message to delivery'],
  ['Everyone signed in', 'warned in real time'],
  ['Several types', 'of incidents, each with its own alert'],
]

const NETWORK: Card[] = [
  { tag: 'Who it is for', title: 'Volunteers and response crews', text: 'Incidents, assignments and statuses, not conversations between friends.' },
  { tag: 'Without internet', title: 'Autonomous Zone Mode', text: 'Phones in the zone pick a Zone Hub over Bluetooth and handle incidents locally.' },
  { tag: 'Nothing lost', title: 'Sync on return', text: 'When the connection returns, everything created offline reaches the centre, without duplicates.' },
]

const Cards = ({ cards }: { cards: Card[] }) => (
  <div className="l-cards">{cards.map(({ tag, title, text, bad }) => <div key={title}><em className={bad ? 'is-bad' : undefined}>{tag}</em><h3>{title}</h3><p>{text}</p></div>)}</div>
)

export function Landing() {
  return (
    <div className="landing">
      <header className="l-top">
        <a className="brand" href="/" aria-label="SENTRA, about"><span className="brand-mark">SENTRA</span><span className="brand-event">Beach, Please!</span></a>
        <a className="btn btn--primary" href="/app">Open the console<ArrowRight size={16} /></a>
      </header>

      <main>
        <section className="l-hero">
          <figure className="l-map">
            <picture>
              <source media="(max-width: 860px)" srcSet="/landing/console-map.jpg" width={1000} height={880} />
              <img src="/landing/console.jpg" width={1920} height={1146} alt="The SENTRA console with a 3D map of the festival grounds." />
            </picture>
          </figure>
          <div className="l-pitch">
            <h1>SENTRA<span>.</span></h1>
            <p className="l-lead">The festival’s safety and response network, built for volunteers and response crews.</p>
            <p className="l-actions">
              <a className="btn btn--primary btn--big" href="/app">Open the console<ArrowRight size={18} /></a>
              <a className="btn btn--big" href="#cost-h">SENTRA vs. radios</a>
            </p>
            <p className="l-team">HackStage.AI · Team AlphaZ</p>
          </div>
        </section>

        <section className="l-strip" aria-label="SENTRA in numbers">
          <dl className="l-numbers">
            {NUMBERS.map(([value, label]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}
          </dl>
          <p>Estimates · 5-day rental for the whole staff · times to be validated by testing</p>
        </section>

        <section aria-labelledby="why-h">
          <h2 id="why-h">Safety cannot depend on signal.</h2>
          <Cards cards={WHY} />
          <p className="l-banner"><b>In an emergency, every second counts</b>SENTRA makes sure information always reaches the right person.</p>
        </section>

        <section aria-labelledby="cost-h">
          <h2 id="cost-h">The full traditional setup vs. SENTRA</h2>
          <div className="l-bars">
            {VERSUS.map(({ what, rows, note }) => (
              <div key={what}>
                <h3>{what}</h3>
                {rows.map(([who, value, share]) => (
                  <p key={who} className={who === 'SENTRA' ? 'is-us' : undefined}><span>{who}</span><i style={{ '--share': share } as CSSProperties} /><b>{value}</b></p>
                ))}
                {note && <small>{note}</small>}
              </div>
            ))}
          </div>
          <p className="l-banner"><b>~5 hours gained every day</b>Even against the best standard setup: 50 s × 359 medical cases in one day (2026).</p>
        </section>

        <section aria-labelledby="break-h">
          <h2 id="break-h">Cost breakdown</h2>
          <div className="l-cols">
            <div><h3>Standard setup · ~€425k</h3><Costs rows={RADIO_COSTS} /><h4>Upgrade to reach ~90 s per incident</h4><Costs rows={RADIO_UPGRADE} /></div>
            <div className="is-us"><h3>SENTRA · ~€30k</h3><Costs rows={SENTRA_COSTS} /></div>
          </div>
          <p className="l-banner"><b>~14× cheaper</b>And ~2× faster · ~€24k of hardware reusable at later events.</p>
          <p className="l-note">Estimates · 5-day rental · endpoints: median between ~400 (empty festival) and ~2 (full mesh between phones)</p>
        </section>

        <section aria-labelledby="steps-h">
          <h2 id="steps-h">From incident to intervention, in real time</h2>
          <ol className="l-steps">{STEPS.map(([title, text]) => <li key={title}><h3>{title}</h3><p>{text}</p></li>)}</ol>
          <dl className="l-facts">{FACTS.map(([value, label]) => <div key={value}><dt>{value}</dt><dd>{label}</dd></div>)}</dl>
        </section>

        <section aria-labelledby="path-h">
          <h2 id="path-h">From the phone to the server, and back</h2>
          <p className="l-legend"><span>Report →</span><span>← Alert and status</span></p>
          <ol className="l-flow">
            {PATH.map(({ icon: Icon, name, text }, i) => (
              <li key={name} style={{ '--i': i } as CSSProperties}>
                <span className="l-node"><Icon size={24} strokeWidth={1.75} /></span>
                {i < PATH.length - 1 && <span className="l-link" aria-hidden><i /><i /></span>}
                <h3>{name}</h3><p>{text}</p>
              </li>
            ))}
          </ol>
        </section>

        <section aria-labelledby="not-chat-h">
          <h2 id="not-chat-h">Not a chat. A response network.</h2>
          <Cards cards={NETWORK} />
          <p className="l-banner"><b>Phones + endpoints + Edge Hub</b>A network that does not go down with the festival’s internet.</p>
        </section>

        <section aria-labelledby="bp-h">
          <h2 id="bp-h">Ready to set up at Beach, Please!</h2>
          <div className="l-cards">{SCENARIOS.map(([title, text, outcome], i) => <div key={title}><span className="l-num">{i + 1}</span><h3>{title}</h3><p>{text}</p><p className="l-outcome">{outcome}</p></div>)}</div>
          <p className="l-note"><b>On the ground:</b> ~200 ESP32 endpoints · Edge Hub and dispatch laptops · the staff’s phones · reused all NIBIRU season</p>
        </section>

        <section className="l-cta" aria-labelledby="cta-h">
          <h2 id="cta-h">The festival’s safety, even without signal.</h2>
          <a className="btn btn--big" href="/app">Open the console<ArrowRight size={18} /></a>
        </section>
      </main>

      <footer className="l-foot">
        <p>Team AlphaZ · HackStage.AI</p>
      </footer>
    </div>
  )
}
