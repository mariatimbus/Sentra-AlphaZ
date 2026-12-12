import { StrictMode, Suspense, lazy } from 'react'
import { createRoot } from 'react-dom/client'
import './index.css'

// the console (auth, 3D map, live data) is its own chunk, so the public /about page loads without any of it
const Console = lazy(() => Promise.all([import('./App.tsx'), import('./auth/AuthGate')])
  .then(([{ default: App }, { AuthGate }]) => ({ default: () => <AuthGate><App /></AuthGate> })))
const Landing = lazy(() => import('./ui/Landing.tsx').then((m) => ({ default: m.Landing })))
const about = location.pathname.replace(/\/+$/, '') === '/about'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <Suspense fallback={null}>{about ? <Landing /> : <Console />}</Suspense>
  </StrictMode>,
)
