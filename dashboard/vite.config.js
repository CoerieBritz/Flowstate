import process from 'node:process'
import { defineConfig, loadEnv } from 'vite'
import react from '@vitejs/plugin-react'

/** Fail a release build that contains something only the dev server may have. */
function keepOutOfRelease(token) {
  return {
    name: 'keep-out-of-release',
    apply: 'build',
    generateBundle(_options, bundle) {
      for (const file of Object.values(bundle)) {
        if (token && String(file.code ?? file.source).includes(token))
          this.error(`${file.fileName} contains VITE_WS_TOKEN. Read it only through DEV_TOKEN in src/lib/ws.js.`)
        for (const [id, module] of Object.entries(file.modules ?? {}))
          if (/[\\/]net[\\/]demo\.js$/.test(id) && module.renderedLength > 0)
            this.error(`${file.fileName} contains FlowState-NET demo data. Reach it only through DEMO in src/net/useNet.js.`)
      }
    },
  }
}

// https://vite.dev/config/
export default defineConfig(({ mode }) => ({
  plugins: [
    react(),
    mode === 'production' && keepOutOfRelease(loadEnv(mode, process.cwd(), 'VITE_').VITE_WS_TOKEN),
  ],
}))
