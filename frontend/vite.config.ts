import { fileURLToPath } from 'node:url'
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

// https://vite.dev/config/
export default defineConfig(({ mode }) => {
  // The same .env as the Python server.
  const env = loadEnv(mode, fileURLToPath(new URL('..', import.meta.url)), 'BACHATAA_')
  const scheme = env.BACHATAA_TLS_CERT ? 'https' : 'http'
  return {
    plugins: [react(), tailwindcss()],
    resolve: {
      alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) },
    },
    server: {
      // The Python server, started with `uv run --package bachataa-whatsapp bachataa-whatsapp`.
      proxy: {
        '/api': {
          target: `${scheme}://127.0.0.1:${env.BACHATAA_PORT || 8000}`,
          // Node does not know the local certificate authority. This never leaves the computer.
          secure: false,
        },
      },
    },
  }
})
