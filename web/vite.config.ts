/// <reference types="vitest/config" />
import tailwindcss from '@tailwindcss/vite'
import react from '@vitejs/plugin-react'
import { defineConfig, type Plugin } from 'vite'

// The static site can be served without response headers (plain S3), so its Content Security
// Policy is in the page: scripts and requests only from the site itself.
const CSP =
  "default-src 'self'; img-src 'self' data:; font-src 'self' data:; style-src 'self' 'unsafe-inline'; " +
  "connect-src 'self'; object-src 'none'; base-uri 'self'; form-action 'none'"
const csp: Plugin = {
  name: 'static-site-csp',
  transformIndexHtml: () =>
    process.env.VITE_STATIC === '1'
      ? [{ tag: 'meta', attrs: { 'http-equiv': 'Content-Security-Policy', content: CSP }, injectTo: 'head-prepend' }]
      : [],
}

// In development the UI calls /api/..., and Vite forwards it to the FastAPI server, so the
// browser sees one origin and the API needs no CORS. A deployed build calls VITE_API_BASE.
export default defineConfig({
  plugins: [react(), tailwindcss(), csp],
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/api/, ''),
      },
    },
  },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
