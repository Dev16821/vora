import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Local declaration so the config does not need @types/node.
declare const process: { env: Record<string, string | undefined> }

// VORA frontend: talks to the FastAPI backend on :8000.
export default defineConfig({
  plugins: [react()],
  server: {
    host: '127.0.0.1',
    port: 3000,
    strictPort: true,
    allowedHosts: true,
    proxy: {
      '/api': {
        target: process.env.VITE_API_PROXY_TARGET ?? 'http://127.0.0.1:8000',
        changeOrigin: true,
        ws: true,
      },
      '/ws': {
        target: process.env.VITE_WS_PROXY_TARGET ?? 'ws://127.0.0.1:8000',
        changeOrigin: true,
        ws: true,
      },
    },
  },
  build: {
    target: 'es2020',
    sourcemap: false,
  },
})
