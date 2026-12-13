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
// In the app iOS must never rescale the page around the keyboard; the web keeps pinch-zoom.
if (Capacitor.getPlatform() === 'ios') document.querySelector('meta[name=viewport]')?.setAttribute('content', 'width=device-width, initial-scale=1, minimum-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover')

// The iOS keyboard covers the page without resizing it: publish its height so CSS can lift what sits at the bottom.
const vv = window.visualViewport
const keyboard = () => {
  const height = Math.round(window.innerHeight - vv!.height - vv!.offsetTop)
  document.documentElement.classList.toggle('kb-open', height > 100) // smaller gaps are browser toolbars
  document.documentElement.style.setProperty('--kb', `${height}px`)
}
vv?.addEventListener('resize', keyboard)
vv?.addEventListener('scroll', keyboard)

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={<p role="status" style={{ padding: 24 }}>Loading SENTRA…</p>}>{landing ? <Landing /> : <Console />}</Suspense>
  </StrictMode>,
)
