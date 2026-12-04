#!/usr/bin/env node
/**
 * 同步 shadcn-vue 官方组件源码（等价于 `shadcn-vue add`，绕过 CLI 的 undici/zstd 崩溃）。
 * 读取本项目 components.json 的 style / aliases。
 *
 * 用法：node scripts/sync-shadcn-vue.mjs [组件名...]
 */
import { mkdir, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'

const ROOT = path.resolve(import.meta.dirname, '..')
const ALIAS_ROOT = path.join(ROOT, 'src')

const DEFAULT_COMPONENTS = [
  'alert-dialog',
  'avatar',
  'badge',
  'breadcrumb',
  'button',
  'card',
  'checkbox',
  'collapsible',
  'dialog',
  'dropdown-menu',
  'empty',
  'input',
  'item',
  'kbd',
  'label',
  'pagination',
  'progress',
  'select',
  'separator',
  'sheet',
  'sidebar',
  'skeleton',
  'sonner',
  'spinner',
  'switch',
  'table',
  'tabs',
  'textarea',
  'tooltip',
]

const config = JSON.parse(await readFile(path.join(ROOT, 'components.json'), 'utf8'))
const STYLE = config.style
const BASE = `https://www.shadcn-vue.com/r/styles/${STYLE}`
const UI_DIR = (config.aliases?.ui ?? '@/components/ui').replace(/^@\//, '')

const targets = process.argv.slice(2).length ? process.argv.slice(2) : DEFAULT_COMPONENTS
const written = []
const visited = new Set()
const extraDeps = new Set()

async function pull(name) {
  if (visited.has(name)) return
  visited.add(name)

  let entry
  try {
    const res = await fetch(`${BASE}/${name}.json`)
    if (!res.ok) throw new Error(`HTTP ${res.status}`)
    entry = await res.json()
  } catch (error) {
    console.warn(`! 跳过 ${name}: ${error.message}`)
    return
  }

  for (const dep of entry.registryDependencies ?? []) {
    await pull(String(dep).split('/').pop().replace(/\.json$/, ''))
  }

  for (const dep of entry.dependencies ?? []) {
    if (!['reka-ui', 'class-variance-authority', 'clsx', 'tailwind-merge', 'cn', '@vueuse/core', 'vue-sonner'].includes(dep)) {
      extraDeps.add(dep)
    }
  }

  for (const file of entry.files ?? []) {
    if (!file.path || typeof file.content !== 'string') continue
    // registry 里的 path 形如 `styles/reka-nova/ui/button/Button.vue`，取 `ui/` 之后的部分
    const rel = file.path.includes('/ui/') ? file.path.split('/ui/').pop() : file.path.replace(/^ui\//, '')
    const dest = path.join(ALIAS_ROOT, UI_DIR, rel)
    await mkdir(path.dirname(dest), { recursive: true })
    await writeFile(dest, file.content, 'utf8')
    written.push(path.relative(ROOT, dest).replace(/\\/g, '/'))
  }
}

for (const name of targets) await pull(name)

console.log(`✔ 写入 ${written.length} 个文件（style: ${STYLE}）`)
for (const file of written) console.log('  ' + file)
if (extraDeps.size) console.log(`\n⚠ 额外依赖：${[...extraDeps].join(', ')}`)
