/// <reference types="node" />
/**
 * 保护性测试：模板里用到的 PascalCase 组件必须已经 import（或本地注册）。
 *
 * 漏 import 时 Vue 只会打一条 warning，组件被当成未知标签渲染，
 * 表现为弹窗内容整块散落在页面上（任务记录的日期弹窗就踩过这个坑）。
 * vue-tsc 不会报错，所以这里用静态扫描兜底。
 */
import { readdirSync, readFileSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { describe, expect, it } from 'vitest'

const SRC = resolve(dirname(fileURLToPath(import.meta.url)), '..')

/** 框架内置 / 路由自动注册，不需要 import */
const BUILTIN = new Set([
  'RouterView',
  'RouterLink',
  'Transition',
  'TransitionGroup',
  'Teleport',
  'KeepAlive',
  'Suspense',
  'Component',
])

const TAG = /<([A-Z][A-Za-z0-9]+)(?=[\s/>])/g
const IMPORT_NAMED = /import\s+(?:type\s+)?\{([^}]*)\}\s+from/gs
const IMPORT_DEFAULT = /import\s+([A-Za-z_$][\w$]*)\s*(?:,|from)/g
const COMPONENTS_OPT = /components\s*:\s*\{([^}]*)\}/gs

function vueFiles(dir: string): string[] {
  const out: string[] = []
  for (const entry of readdirSync(dir, { withFileTypes: true })) {
    const full = join(dir, entry.name)
    if (entry.isDirectory()) out.push(...vueFiles(full))
    else if (entry.name.endsWith('.vue')) out.push(full)
  }
  return out
}

function section(text: string, name: string): string {
  const match = new RegExp(`<${name}\\b[^>]*>([\\s\\S]*)</${name}>`).exec(text)
  return match ? match[1] : ''
}

function importedNames(script: string): Set<string> {
  const names = new Set<string>()
  for (const match of script.matchAll(IMPORT_NAMED)) {
    for (const raw of match[1].split(',')) {
      const part = raw.trim()
      if (!part) continue
      const local = part.split(/\s+as\s+/).pop()!.trim()
      names.add(local.split(':')[0].trim())
    }
  }
  for (const match of script.matchAll(IMPORT_DEFAULT)) names.add(match[1])
  for (const match of script.matchAll(COMPONENTS_OPT)) {
    for (const raw of match[1].split(',')) {
      const value = raw.split(':').pop()!.trim()
      if (value) names.add(value)
    }
  }
  return names
}

function unresolvedComponents(source: string): string[] {
  const text = source.replace(/<!--[\s\S]*?-->/g, '')
  const template = section(text, 'template')
  const script = section(text, 'script')
  if (!template) return []
  const known = importedNames(script)
  const used = new Set<string>()
  for (const match of template.matchAll(TAG)) {
    if (!BUILTIN.has(match[1])) used.add(match[1])
  }
  return [...used].filter((name) => !known.has(name)).sort()
}

describe('SFC 组件引用', () => {
  it('所有模板组件都已 import', () => {
    const problems = vueFiles(SRC)
      .map((file) => ({ file, missing: unresolvedComponents(readFileSync(file, 'utf8')) }))
      .filter((entry) => entry.missing.length > 0)
      .map((entry) => `${relative(SRC, entry.file)}: ${entry.missing.join(', ')}`)

    expect(problems).toEqual([])
  })
})
