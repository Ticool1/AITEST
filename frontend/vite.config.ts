import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, loadEnv } from 'vite'
import vue from '@vitejs/plugin-vue'

const __dirname = path.dirname(fileURLToPath(import.meta.url))
const rootEnvDir = path.resolve(__dirname, '..')

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, rootEnvDir, '')
  // 代理目标始终指向 Django；空的 VITE_API_BASE_URL 表示前端走同源 /api，不直连后端
  const apiTarget = (env.VITE_API_BASE_URL?.trim() || 'http://127.0.0.1:8000').replace(/\/$/, '')

  return {
    plugins: [vue()],
    build: {
      chunkSizeWarningLimit: 350,
      rollupOptions: {
        output: {
          manualChunks: {
            vue: ['vue', 'vue-router'],
            http: ['axios'],
          },
        },
      },
    },
    envDir: rootEnvDir,
    server: {
      // true：便于用局域网 IP 打开页面
      host: true,
      port: 5173,
      strictPort: true,
      proxy: {
        '/api': {
          target: apiTarget,
          changeOrigin: true,
          timeout: 1_800_000,
          proxyTimeout: 1_800_000,
        },
      },
    },
  }
})
