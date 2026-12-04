import { fileURLToPath, URL } from 'node:url'
import { getRequestListener } from '@hono/node-server'
import tailwindcss from '@tailwindcss/vite'
import vue from '@vitejs/plugin-vue'
import { defineConfig } from 'vite'

/**
 * 开发期把 Host API 挂到 Vite 中间件上 —— 复用 server/host-api.mjs 的同一份实现，
 * 生产期由 server/index.mjs 提供同样的路由，两处零重复。
 */
function hostApiPlugin() {
  return {
    name: 'skillhub-host-api',
    async configureServer(server: any) {
      const { default: app } = await import('./server/host-api.mjs')
      const listener = getRequestListener(app.fetch)
      server.middlewares.use((req: any, res: any, next: any) => {
        if (req.url?.startsWith('/api/host')) return listener(req, res)
        next()
      })
    },
  }
}

export default defineConfig({
  plugins: [vue(), tailwindcss(), hostApiPlugin()],
  server: {
    // Python Controller（backend/）——启动命令：python backend/run.py
    proxy: {
      '/api/backend': 'http://127.0.0.1:8300',
    },
  },
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
    },
  },
})
