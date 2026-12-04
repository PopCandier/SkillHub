/**
 * 生产入口：托管 dist/ 静态文件 + 挂载 Host API（同一个 host-api.mjs，与 dev 完全一致）
 * 运行：node server/index.mjs   （默认 http://127.0.0.1:5275）
 */
import { serve } from '@hono/node-server'
import { serveStatic } from '@hono/node-server/serve-static'
import { Hono } from 'hono'
import { promises as fsp } from 'node:fs'
import path from 'node:path'
import hostApi from './host-api.mjs'

const PORT = Number(process.env.PORT ?? 5275)
const DIST = path.resolve(import.meta.dirname, '../dist')

const app = new Hono()

// 1) Host API
app.route('/', hostApi)

// 2) 静态资源
app.use('/assets/*', serveStatic({ root: DIST }))
app.use('/favicon.svg', serveStatic({ root: DIST }))

// 3) SPA fallback：非 /api 请求一律回 index.html
app.get('*', async (c) => {
  try {
    const html = await fsp.readFile(path.join(DIST, 'index.html'), 'utf8')
    return c.html(html)
  } catch {
    return c.text('dist/ 不存在，请先执行 npm run build', 503)
  }
})

serve({ fetch: app.fetch, port: PORT, hostname: '127.0.0.1' }, (info) => {
  console.log(`SkillHub ready: http://127.0.0.1:${info.port}`)
  console.log(`  host api: http://127.0.0.1:${info.port}/api/host/health`)
  console.log(`  dist:     ${DIST}`)
})
