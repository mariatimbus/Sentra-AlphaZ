import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import '@web/index.css'
import './phone.css'
import { AuthCtx } from '@web/auth/AuthGate'
import App from './App'
import { readState } from './bridge'

// The site's components read the signed-in account from AuthCtx. On the phone the identity is the one
// chosen in the app's Settings (native), so it is provided here instead of the web sign-in.
const me = readState().me
const auth = {
  profile: { id: me.id, email: '', display_name: me.name, role: 'volunteer' as const },
  signOut: async () => {},
  guest: false,
}

createRoot(document.getElementById('root')!).render(
  <StrictMode><AuthCtx.Provider value={auth}><App /></AuthCtx.Provider></StrictMode>,
)
