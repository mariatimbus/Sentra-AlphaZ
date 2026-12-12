import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'
import { Capacitor } from '@capacitor/core'

// Keep auth, the map and live data out of the public landing page's initial load.
const Console = lazy(() => Promise.all([import('./App.tsx'), import('./auth/AuthGate')])
  .then(([{ default: App }, { AuthGate }]) => ({ default: () => <AuthGate><App /></AuthGate> })))
const Landing = lazy(() => import('./ui/Landing.tsx').then((m) => ({ default: m.Landing })))
const path = location.pathname.replace(/\/+$/, '') || '/'
const landing = !Capacitor.isNativePlatform() && path !== '/app'
document.documentElement.classList.toggle('native-ios', Capacitor.getPlatform() === 'ios')

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<p role="status" style={{ padding: 24 }}>Loading SENTRA…</p>}>{landing ? <Landing /> : <Console />}</Suspense>
  </StrictMode>,
)
