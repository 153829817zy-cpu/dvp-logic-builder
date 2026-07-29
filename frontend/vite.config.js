import { defineConfig } from 'vite'
import vue from '@vitejs/plugin-vue'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const apiPort = process.env.API_PORT || '59288'
const frontendPort = Number(process.env.FRONTEND_PORT || 59289)
const srcDir = path.dirname(fileURLToPath(new URL('./src/main.js', import.meta.url)))
const localDefaults = path.join(srcDir, 'localHardcodedDefaults.js')
const exampleDefaults = path.join(srcDir, 'localHardcodedDefaults.example.js')
const defaultsFile = fs.existsSync(localDefaults) ? localDefaults : exampleDefaults

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      // 无本地密钥文件时回退到 example，避免构建失败
      [path.resolve(srcDir, 'localHardcodedDefaults.js')]: defaultsFile,
    },
  },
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
