// Public landing at / (also /about). The console lives at /app.
// Public and static; it loads none of the console (no map, no auth).
import { ArrowRight, MonitorSmartphone, RadioTower, Server, ShieldCheck, Smartphone } from 'lucide-react'
import './landing.css'

const PATH = [
  { icon: Smartphone, name: 'Staff phone', text: 'A report or SOS, signed on the device.' },
  { icon: RadioTower, name: 'Mesh & gateway', text: 'Bluetooth to a Raspberry Pi gateway, or the venue’s local Wi‑Fi.' },
  { icon: Server, name: 'Edge hub', text: 'Keeps every incident and message on the venue’s own network.' },
  { icon: MonitorSmartphone, name: 'Command center', text: 'A supervisor confirms, dispatches and escalates.' },
]

const FEATURES: [string, string][] = [
  ['Photo → incident', 'On-device photo analysis suggests fire, a fight, a person down or a spill. Detected faces are obscured locally; staff review and send only the text report.'],
  ['Live venue map', 'Incidents, responders, crowd forecast and mesh links on a 3D map of the grounds, with walking routes that keep to the paths.'],
  ['Alerts that stay put', 'Critical alerts remain on screen through every filter until someone acknowledges them.'],
  ['Dispatch', 'Responders ranked by role, availability and distance, with the reason each one was or was not suggested.'],
  ['Team chat', 'Department channels and direct messages, relayed through the hub.'],
  ['Wristband sign-in', 'Staff confirm who they are with an NFC wristband before they can act.'],
  ['Insights and black box', 'Response times from the audit log, and every change replayable with who made it.'],
  ['What-if', 'Try a closure or a surge on a copy of the situation; the real data is never touched.'],
  ['Verifiable export', 'Reports carry a SHA-256 of their own contents, so a changed file fails the check.'],
]

const TESTED = [
  'Automated tests for the console and the backend.',
  'On one local network: a report filed through the API appears live on the console, and is assigned and escalated there.',
  'Walking routes are checked never to cross buildings, lawns or seating islands.',
  'Exported reports are checked to fail verification after any edit.',
]
const NOT_YET = [
  'SENTRA has not been used at a real event.',
  'Crowd figures, incidents and staff positions in the demo are simulated.',
  'The venue map is our own approximation of the festival’s public map, not a site plan.',
  'Bluetooth range and mesh behaviour have not been measured at festival scale.',
  'Phones, hub, AI engine and console have not yet been run together end to end.',
]

export function Landing() {
  return (
    <div className="landing">
      <header className="l-top">
        <a className="brand" href="/" aria-label="SENTRA, about"><span className="brand-mark">SENTRA</span><span className="brand-event">Beach, Please!</span></a>
        <a className="btn btn--primary" href="/app">Open the console<ArrowRight size={16} /></a>
      </header>

      <main>
        <section className="l-hero">
          <h1>Emergency coordination built for when the network drops.</h1>
          <p className="l-lead">
            SENTRA links festival staff phones to a hub on site over Bluetooth and local Wi‑Fi, so supervisors can follow incidents,
            send responders and reach their teams without the public internet. It is a hackathon prototype, shown here on
            Beach, Please! at Nibiru, Costinești, with simulated data.
          </p>
          <p className="l-actions">
            <a className="btn btn--primary btn--big" href="/app">Open the console<ArrowRight size={18} /></a>
            <a className="btn btn--big" href="#evidence">What has been tested</a>
          </p>
          <figure className="l-shot">
            <picture>
              <source media="(max-width: 640px)" srcSet="/landing/console-map.jpg" width={1000} height={880} />
              <img src="/landing/console.jpg" width={1920} height={1146} alt="The SENTRA command center: a 3D map of the festival grounds with incident beacons, and a side panel with the incident queue, an AI proposal awaiting confirmation and ranked responders." />
            </picture>
            <figcaption>The command center with simulated incidents. Every demo screen is labelled <b>SIMULATION</b>.</figcaption>
          </figure>
        </section>

        <section className="l-demo" aria-labelledby="demo-h">
          <h2 id="demo-h">SENTRA on two phones</h2>
          <p>Watch the venue map, incident details and team chat in the mobile interface. Recorded from the app in read-only guest mode, with simulated data.</p>
          <video controls playsInline preload="none" poster="/demo/two-phones-poster.png" width={1920} height={1080} aria-label="SENTRA demo with two phone screens">
            <source src="/demo/sentra-two-phones.mp4" type="video/mp4" />
            <a href="/demo/sentra-two-phones.mp4">Download the demo video</a>
          </video>
          <p className="l-note">A browser recording in phone frames. This does not demonstrate Bluetooth or message transmission between physical devices.</p>
        </section>

        <section className="l-path" aria-labelledby="path-h">
          <h2 id="path-h">How a report reaches the supervisor</h2>
          <ol className="l-flow">
            {PATH.map(({ icon: Icon, name, text }) => (
              <li key={name}><span className="l-node"><Icon size={22} strokeWidth={1.75} /></span><h3>{name}</h3><p>{text}</p></li>
            ))}
          </ol>
          <p className="l-note">Nothing on this path needs the public internet. When the hub is out of reach, phones keep reports in an outbox and retry.</p>
        </section>

        <section className="l-ai" aria-labelledby="ai-h">
          <div>
            <h2 id="ai-h">The AI proposes. A person decides.</h2>
            <p>
              An AI engine on the hub reads each report and suggests a category, a priority and who to send. The console shows how
              sure it is and what information is missing. Nothing it suggests takes effect until a supervisor confirms or overrides it.
            </p>
          </div>
          <div className="l-never">
            <h3>It never</h3>
            <ul>
              <li>assigns a responder on its own</li>
              <li>closes an incident</li>
              <li>hides the original message</li>
              <li>stands in the way of a manual report or an SOS</li>
            </ul>
          </div>
        </section>

        <section className="l-features" aria-labelledby="feat-h">
          <h2 id="feat-h">In the console</h2>
          <dl>{FEATURES.map(([t, d]) => <div key={t}><dt>{t}</dt><dd>{d}</dd></div>)}</dl>
        </section>

        <section className="l-evidence" id="evidence" aria-labelledby="ev-h">
          <h2 id="ev-h">What has been tested, and what has not</h2>
          <div className="l-cols">
            <div className="is-yes"><h3><ShieldCheck size={18} />Tested by the team</h3><ul>{TESTED.map((t) => <li key={t}>{t}</li>)}</ul></div>
            <div className="is-no"><h3>Not yet</h3><ul>{NOT_YET.map((t) => <li key={t}>{t}</li>)}</ul></div>
          </div>
        </section>
      </main>

      <footer className="l-foot">
        <p>SENTRA is an independent hackathon project, not an official Beach, Please! service. The venue layout and all data shown are for demonstration.</p>
        <a className="btn" href="/app">Open the console<ArrowRight size={16} /></a>
      </footer>
    </div>
  )
}
