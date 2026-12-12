// Phone UI = the web command center's components (apps/web/src) + a thin responder shell.
// Dependencies come from apps/web/node_modules (run `npm install` in apps/web first); nothing in apps/web is changed.
import { fileURLToPath } from 'node:url'
import { resolve } from 'node:path'
import react from '../../web/node_modules/@vitejs/plugin-react/dist/index.js'
import { defineConfig } from '../../web/node_modules/vite/dist/node/index.js'

const here = fileURLToPath(new URL('.', import.meta.url))
const web = resolve(here, '../../web')
const mods = resolve(web, 'node_modules')
const dep = (name: string) => resolve(mods, name)

export default defineConfig({
  root: here,
  // served by WebViewAssetLoader at https://appassets.androidplatform.net/assets/webui/
  base: '/assets/webui/',
  publicDir: resolve(web, 'public'),
  plugins: [react()],
  resolve: {
    alias: {
      '@web': resolve(web, 'src'),
      react: dep('react'),
      'react-dom': dep('react-dom'),
      'lucide-react': dep('lucide-react'),
      three: dep('three'),
    },
    dedupe: ['react', 'react-dom', 'three'],
  },
  server: { fs: { allow: [here, web] } },
  build: {
    outDir: resolve(here, '../app/src/main/assets/webui'),
    emptyOutDir: true,
    chunkSizeWarningLimit: 4000,
  },
})
