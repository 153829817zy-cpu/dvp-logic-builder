import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'

const apiPort = process.env.API_PORT || '59288'
const frontendPort = Number(process.env.FRONTEND_PORT || 59289)

export default defineConfig({
  plugins: [vue()],
  server: {
    host: true,
    port: frontendPort,
    proxy: {
      '/api': {
        target: `http://127.0.0.1:${apiPort}`,
        changeOrigin: true,
      },
    },
  },
})
