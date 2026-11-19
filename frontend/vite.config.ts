import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Optional extra hostnames for tunneled previews, e.g. VITE_ALLOWED_HOSTS=abc.example.dev
const forwardedHosts = (process.env.VITE_ALLOWED_HOSTS ?? '')
  .split(',')
  .map((host) => host.trim())
  .filter((host) => host.length > 0)

export default defineConfig({
  plugins: [react()],
  server: {
    host: '0.0.0.0',
    port: 3000,
    allowedHosts: forwardedHosts.length > 0 ? forwardedHosts : undefined,
  },
  preview: {
    host: '0.0.0.0',
    port: 3000,
    allowedHosts: forwardedHosts.length > 0 ? forwardedHosts : undefined,
  },
  build: {
    rollupOptions: {
      output: {
        manualChunks: {
          charts: ['recharts'],
          maps: ['leaflet', 'react-leaflet'],
          motion: ['framer-motion'],
        },
      },
    },
  },
})
