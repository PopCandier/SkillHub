import type { Skill, Adapter, Environment } from '@/types'

/**
 * SKILL.md 由 Skill 元数据生成 —— 与后端 Skill Generator 对齐：
 * 元数据是唯一可信来源，Markdown 只是产物，不允许反向维护。
 */
export interface SkillMdContext {
  skill: Skill
  adapter?: Adapter
  environment?: Environment
  /** 组合 Skill 需要它来展示每一步调用的 Skill 名称 */
  allSkills?: Skill[]
  generatedAt?: Date
}

const typeLabel: Record<string, string> = {
  string: 'string',
  number: 'number',
  boolean: 'boolean',
  object: 'object',
  array: 'array',
  file: 'string (工作区文件路径)',
  image: 'string (工作区图片路径)',
}

function paramTable(skill: Skill): string {
  if (!skill.parameters.length) return '_该 Skill 没有输入参数。_'
  const rows = skill.parameters.map((p) => {
    const def = p.defaultValue === null || p.defaultValue === '' ? '—' : `\`${p.defaultValue}\``
    return `| \`${p.name}\` | ${typeLabel[p.type] ?? p.type} | ${p.required ? '是' : '否'} | ${def} | ${p.description} |`
  })
  return [
    '| 参数 | 类型 | 必填 | 默认值 | 说明 |',
    '| --- | --- | --- | --- | --- |',
    ...rows,
  ].join('\n')
}

function outputTable(skill: Skill): string {
  if (!skill.outputs.length) return '_该 Skill 没有声明输出。_'
  const rows = skill.outputs.map(
    (o) => `| \`${o.name}\` | ${typeLabel[o.type] ?? o.type} | ${o.description} |`,
  )
  return ['| 输出 | 类型 | 说明 |', '| --- | --- | --- |', ...rows].join('\n')
}

export function buildSkillMd({
  skill,
  adapter,
  environment,
  allSkills,
  generatedAt = new Date(),
}: SkillMdContext): string {
  const reqExample: Record<string, unknown> = {}
  for (const p of skill.parameters) {
    if (p.defaultValue !== null && p.defaultValue !== '') {
      const n = Number(p.defaultValue)
      reqExample[p.name] =
        p.type === 'number' && !Number.isNaN(n)
          ? n
          : p.defaultValue === 'true'
            ? true
            : p.defaultValue === 'false'
              ? false
              : p.defaultValue
    } else {
      reqExample[p.name] = p.type === 'boolean' ? false : p.type === 'number' ? 0 : `<${
        p.type === 'file' ? '文件路径' : p.type === 'image' ? '图片路径' : '文本'
      }>`
    }
  }

  const example = skill.examples[0]
  const isComposite = skill.type === 'composite'

  /** 组合 Skill 的编排链路（对 Agent 只读展示，帮助其理解前置/输出关系） */
  const compositeSection = isComposite
    ? `
## 编排链路

本 Skill 由平台按以下顺序自动执行，调用方无需关心中间步骤。

${(skill.steps ?? [])
  .map((step, i) => {
    const target = allSkills?.find((s) => s.id === step.skillId)
    const binds = Object.entries(step.bindings)
      .map(([k, v]) => `\`${k}\` ← \`${v}\``)
      .join('，')
    return `| 第 ${i + 1} 步 | ${target?.name ?? step.skillId} | ${binds || '无参数'} | ${step.note || '—'} |`
  })
  .join('\n')
  .replace(/^\|/m, '| 步骤 | 调用的 Skill | 参数绑定 | 说明 |\n| --- | --- | --- | --- |\n|')}

## 返回字段来源

${(skill.returns ?? []).map((r) => `- \`${r.name}\`（${r.type}）← \`${r.from}\`${r.description ? `：${r.description}` : ''}`).join('\n')}
`
    : ''

  return `# ${skill.name}

> ⚠️ 本文件由 SkillHub 根据 Skill 元数据自动生成，请勿手动编辑。
> 生成时间：${generatedAt.toISOString()}
> 类型：${isComposite ? '组合 Skill（平台编排，无独立 Adapter）' : '单点 Skill（由 Adapter 实现）'}

## 能力说明

${skill.description}

## 归属

| 项 | 值 |
| --- | --- |
| Skill ID | \`${skill.key}\` |
| 所属 Adapter | ${adapter ? `${adapter.name}（\`${adapter.id}\`）` : isComposite ? '平台编排（无 Adapter）' : '—'} |
| 分类 | ${skill.category} |
| 版本 | ${skill.version} |
| 执行模式 | ${skill.execution.mode === 'async' ? '异步任务（返回 task_id）' : '同步调用（直接返回结果）'} |
| 超时 | ${skill.execution.timeoutSeconds}s |
| 最大并发 | ${skill.execution.maxConcurrency} |
| 运行环境 | ${environment ? `${environment.name}（Python ${environment.pythonVersion}）` : isComposite ? '由各步骤的 Adapter 决定' : '沿用接入配置'} |

## 参数

${paramTable(skill)}

## 返回值

${outputTable(skill)}
${compositeSection}
## 调用方式

\`\`\`http
POST /v1/skills/${skill.key}/execute
Content-Type: application/json
\`\`\`

请求体：

\`\`\`json
${JSON.stringify({ request_id: 'req_20261130_0001', params: reqExample }, null, 2)}
\`\`\`

${example ? `## 示例\n\n${example.title}\n\n\`\`\`json\n${JSON.stringify(example.params, null, 2)}\n\`\`\`` : ''}

## 约束

- 参数会在 Adapter 端按 Schema 再次校验，Markdown 描述不具备校验效力。
- 所有路径必须位于 SkillHub 工作区内，禁止路径穿越。
- 失败时返回标准错误对象（\`INVALID_INPUT\` / \`RUNTIME_NOT_READY\` / \`EXECUTION_TIMEOUT\` 等），不返回堆栈。
${isComposite ? '- 组合 Skill 的任一步失败即整体失败，并返回失败步骤编号。\n' : ''}`
}
