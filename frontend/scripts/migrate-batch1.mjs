#!/usr/bin/env node
/** 批次1 机械替换：去「管理」字样、删 Runtime 菜单与路由、移除 projectType */
import { readFileSync, writeFileSync, existsSync } from 'node:fs'
import path from 'node:path'

const SRC = path.resolve(import.meta.dirname, '..', 'src')
const log = []

function edit(rel, fn) {
  const file = path.join(SRC, rel)
  if (!existsSync(file)) return log.push(`SKIP ${rel} (不存在)`)
  const before = readFileSync(file, 'utf8')
  const after = fn(before)
  if (after === before) return log.push(`NOOP ${rel}`)
  writeFileSync(file, after, 'utf8')
  log.push(`OK   ${rel}`)
}

function replaceAll(text, pairs, rel) {
  let out = text
  for (const [from, to] of pairs) {
    if (!out.includes(from)) throw new Error(`${rel}: 未找到片段 -> ${from.slice(0, 60)}`)
    out = out.split(from).join(to)
  }
  return out
}

/* ── nav.ts：去「管理」、删 Runtime 菜单 ── */
edit('config/nav.ts', (t) => {
  t = replaceAll(t, [['  Workflow,\n', '']], 'config/nav.ts')
  t = replaceAll(
    t,
    [
      ["{ label: 'Adapter 管理', to: '/adapters', icon: Blocks }", "{ label: 'Adapter', to: '/adapters', icon: Blocks }"],
      ["{ label: 'Skill 管理', to: '/skills', icon: Sparkles }", "{ label: 'Skill', to: '/skills', icon: Sparkles }"],
      [
        "      { label: 'Environment 管理', to: '/environments', icon: Boxes },\n      { label: 'Runtime 管理', to: '/runtimes', icon: Workflow },",
        "      { label: 'Environment', to: '/environments', icon: Boxes },",
      ],
    ],
    'config/nav.ts',
  )
  return t
})

/* ── router：删 3 条 runtime 路由 + 标题去「管理」 ── */
edit('router/index.ts', (t) => {
  t = replaceAll(
    t,
    [
      [
        `        {
          path: 'runtimes',
          name: 'runtimes',
          component: () => import('@/views/runtimes/RuntimeListView.vue'),
          meta: { title: 'Runtime 管理', breadcrumb: ['运行环境', 'Runtime 管理'] },
        },
        {
          path: 'runtimes/create',
          name: 'runtime-create',
          component: () => import('@/views/runtimes/RuntimeCreateView.vue'),
          meta: { title: '创建 Runtime', breadcrumb: ['运行环境', 'Runtime 管理', '创建'] },
        },
        {
          path: 'runtimes/:id',
          name: 'runtime-detail',
          component: () => import('@/views/runtimes/RuntimeDetailView.vue'),
          meta: { title: 'Runtime 详情', breadcrumb: ['运行环境', 'Runtime 管理', '详情'] },
        },
`,
        '',
      ],
      ["title: 'Adapter 管理', breadcrumb: ['能力管理', 'Adapter 管理']", "title: 'Adapter', breadcrumb: ['能力管理', 'Adapter']"],
      ["breadcrumb: ['能力管理', 'Adapter 管理', '新建']", "breadcrumb: ['能力管理', 'Adapter', '新建']"],
      ["breadcrumb: ['能力管理', 'Adapter 管理', '详情']", "breadcrumb: ['能力管理', 'Adapter', '详情']"],
      ["title: 'Skill 管理', breadcrumb: ['能力管理', 'Skill 管理']", "title: 'Skill', breadcrumb: ['能力管理', 'Skill']"],
      ["breadcrumb: ['能力管理', 'Skill 管理', '创建']", "breadcrumb: ['能力管理', 'Skill', '创建']"],
      ["breadcrumb: ['能力管理', 'Skill 管理', '详情']", "breadcrumb: ['能力管理', 'Skill', '详情']"],
      ["title: 'Environment 管理', breadcrumb: ['运行环境', 'Environment 管理']", "title: 'Environment', breadcrumb: ['运行环境', 'Environment']"],
      ["breadcrumb: ['运行环境', 'Environment 管理', '创建']", "breadcrumb: ['运行环境', 'Environment', '创建']"],
      ["breadcrumb: ['运行环境', 'Environment 管理', '详情']", "breadcrumb: ['运行环境', 'Environment', '详情']"],
    ],
    'router/index.ts',
  )
  return t
})

/* ── types：删 projectType 与 PROJECT_TYPES ── */
edit('types/index.ts', (t) => {
  t = replaceAll(
    t,
    [
      ['  /** 项目类型：OCR / 语音识别 / 语音合成 / 图像生成 ... */\n  projectType: string\n', ''],
      ['\nexport const PROJECT_TYPES = [\'OCR\', \'语音识别\', \'语音合成\', \'图像生成\', \'图像理解\', \'视频生成\', \'其他\']\n', ''],
    ],
    'types/index.ts',
  )
  return t
})

/* ── seed：删 6 处 projectType ── */
edit('stores/mock/seed.ts', (t) => t.replace(/^ {4}projectType: '[^']*',\n/gm, ''))

/* ── AdapterListView：删类型列与筛选项 ── */
edit('views/adapters/AdapterListView.vue', (t) => {
  t = replaceAll(
    t,
    [
      ["const filters = ref({ projectType: '', runtimeType: '', environmentId: '', status: '' })", "const filters = ref({ runtimeType: '', environmentId: '', status: '' })"],
      ["  { key: 'projectType', label: '类型', sortable: true },\n", ''],
      ["      if (kw && !`${a.name} ${a.projectType} ${a.description}`.toLowerCase().includes(kw)) return false", "      if (kw && !`${a.name} ${a.description}`.toLowerCase().includes(kw)) return false"],
      ["      if (filters.value.projectType && a.projectType !== filters.value.projectType) return false\n", ''],
      ["  filters.value = { projectType: '', runtimeType: '', environmentId: '', status: '' }", "  filters.value = { runtimeType: '', environmentId: '', status: '' }"],
      ['      <template #cell-projectType="{ row }">\n        <Badge variant="secondary">{{ row.projectType }}</Badge>\n      </template>\n\n', ''],
      ["title=\"Adapter 管理\"", "title=\"Adapter\""],
    ],
    'views/adapters/AdapterListView.vue',
  )
  // 删掉项目类型筛选块
  t = t.replace(/  \{\n {4}key: 'projectType',[\s\S]*?\n {2}\},\n/, '')
  return t
})

/* ── DashboardView：项目类型 → Runtime 名称 ── */
edit('views/DashboardView.vue', (t) => {
  t = replaceAll(
    t,
    [['{{ a.projectType }} · {{ catalog.environmentById(a.environmentId)?.name ?? \'未绑定环境\' }}', "{{ catalog.runtimeById(a.runtimeId)?.name ?? '—' }} · {{ catalog.environmentById(a.environmentId)?.name ?? '未绑定环境' }}"]],
    'views/DashboardView.vue',
  )
  return t
})

/* ── SkillCreateView：Adapter 下拉不带类型 ── */
edit('views/skills/SkillCreateView.vue', (t) =>
  replaceAll(t, [['`${item.name}（${item.projectType}）`', 'item.name']], 'views/skills/SkillCreateView.vue'),
)

/* ── EnvironmentDetailView：Adapter 卡片描述改用 Runtime 名称 ── */
edit('views/environments/EnvironmentDetailView.vue', (t) =>
  replaceAll(
    t,
    [['`${a.projectType} · ${ADAPTER_STATUS_META[a.status].label}`', '`${catalog.runtimeById(a.runtimeId)?.name ?? \'—\'} · ${ADAPTER_STATUS_META[a.status].label}`']],
    'views/environments/EnvironmentDetailView.vue',
  ),
)

console.log(log.join('\n'))
