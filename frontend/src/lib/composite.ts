/**
 * 组合 Skill 的绑定与校验工具。
 *
 * 绑定表达式只允许三种形式：
 *  1. 字面量          "ch" / 1080x1920 / true
 *  2. 组合入参        $input.image_path
 *  3. 前序步骤输出    $steps.s0.data.text
 */
import type { CompositeReturnField, CompositeStep, Skill, SkillParameter } from '@/types'

const INPUT_PREFIX = '$input.'
const STEP_PREFIX = '$steps.'

export type BindingKind = 'literal' | 'input' | 'step' | 'unknown'

export interface ParsedBinding {
  kind: BindingKind
  /** input 时为参数名；step 时为 `${stepId}.${字段}` */
  ref?: string
  stepId?: string
  field?: string
  raw: string
}

export function parseBinding(value: string): ParsedBinding {
  const raw = String(value ?? '')
  if (raw.startsWith(INPUT_PREFIX)) {
    return { kind: 'input', ref: raw.slice(INPUT_PREFIX.length), raw }
  }
  if (raw.startsWith(STEP_PREFIX)) {
    const rest = raw.slice(STEP_PREFIX.length)
    // s0.data.text
    const m = rest.match(/^([^.]+)\.data\.(.+)$/)
    if (m) return { kind: 'step', ref: rest, stepId: m[1], field: m[2], raw }
    return { kind: 'unknown', raw }
  }
  return { kind: 'literal', raw }
}

/** 某个步骤可用的输出（来自它的 skill outputs） */
export function stepOutputs(step: CompositeStep, allSkills: Skill[]): string[] {
  const skill = allSkills.find((s) => s.id === step.skillId)
  return (skill?.outputs ?? []).map((o) => o.name)
}

/** 供选择绑定的候选列表：入参 + 各前序步骤的输出 */
export interface BindingCandidate {
  label: string
  value: string
  /** 来源类型，用于类型匹配提示 */
  type?: string
}

export function bindingCandidates(
  inputParams: SkillParameter[],
  steps: CompositeStep[],
  uptoIndex: number,
  allSkills: Skill[],
): BindingCandidate[] {
  const list: BindingCandidate[] = inputParams.map((p) => ({
    label: `输入 · ${p.name}（${p.type}）`,
    value: `${INPUT_PREFIX}${p.name}`,
    type: p.type,
  }))

  steps.slice(0, uptoIndex).forEach((step, i) => {
    const skill = allSkills.find((s) => s.id === step.skillId)
    for (const out of skill?.outputs ?? []) {
      list.push({
        label: `第 ${i + 1} 步 · ${skill?.name ?? step.skillId} → ${out.name}（${out.type}）`,
        value: `${STEP_PREFIX}${step.id}.data.${out.name}`,
        type: out.type,
      })
    }
  })

  return list
}

/** 组合 Skill 的静态校验，返回错误信息列表（空数组=通过） */
export function validateComposite(skill: {
  key: string
  name: string
  parameters: SkillParameter[]
  steps: CompositeStep[]
  returns: CompositeReturnField[]
}, allSkills: Skill[]): string[] {
  const errors: string[] = []

  if (!skill.name.trim()) errors.push('请填写 Skill 名称')
  if (!/^[a-z][a-z0-9_]*$/.test(skill.key)) errors.push('唯一标识需为小写字母开头的字母/数字/下划线')
  if (!skill.steps.length) errors.push('至少需要 1 个编排步骤')

  const seen = new Set<string>()
  skill.steps.forEach((step, i) => {
    const no = i + 1
    if (!step.skillId) {
      errors.push(`第 ${no} 步：未选择 Skill`)
      return
    }
    const target = allSkills.find((s) => s.id === step.skillId)
    if (!target) {
      errors.push(`第 ${no} 步：Skill 不存在`)
      return
    }
    if (target.type === 'composite') errors.push(`第 ${no} 步：不能嵌套组合 Skill（${target.name}）`)
    if (seen.has(step.skillId)) errors.push(`第 ${no} 步：重复选择了同一个 Skill（${target.name}），请检查是否需要拆成两步`)
    seen.add(step.skillId)

    for (const param of target.parameters) {
      const bound = step.bindings[param.name]
      if (param.required && (bound === undefined || bound === '')) {
        errors.push(`第 ${no} 步：必填参数 ${param.name} 未绑定`)
        continue
      }
      if (!bound) continue

      const parsed = parseBinding(bound)
      if (parsed.kind === 'unknown') {
        errors.push(`第 ${no} 步：参数 ${param.name} 的绑定格式非法（${bound}）`)
      } else if (parsed.kind === 'input') {
        if (!skill.parameters.some((p) => p.name === parsed.ref)) {
          errors.push(`第 ${no} 步：参数 ${param.name} 引用了不存在的入参 $input.${parsed.ref}`)
        }
      } else if (parsed.kind === 'step') {
        const idx = skill.steps.findIndex((s) => s.id === parsed.stepId)
        if (idx === -1) {
          errors.push(`第 ${no} 步：参数 ${param.name} 引用了不存在的步骤 ${parsed.stepId}`)
        } else if (idx >= i) {
          errors.push(`第 ${no} 步：参数 ${param.name} 只能引用前面步骤的输出（当前引用了第 ${idx + 1} 步）`)
        } else {
          const outs = stepOutputs(skill.steps[idx]!, allSkills)
          if (!outs.includes(parsed.field!)) {
            errors.push(`第 ${no} 步：第 ${idx + 1} 步没有输出字段 ${parsed.field}`)
          }
        }
      }
    }
  })

  if (!skill.returns.length) errors.push('至少需要定义 1 个返回字段')
  skill.returns.forEach((ret, i) => {
    const no = i + 1
    if (!ret.name.trim()) errors.push(`返回字段 ${no}：名称不能为空`)
    if (!ret.from) {
      errors.push(`返回字段 ${no}：未指定来源`)
      return
    }
    const parsed = parseBinding(ret.from)
    if (parsed.kind === 'step') {
      const idx = skill.steps.findIndex((s) => s.id === parsed.stepId)
      if (idx === -1) errors.push(`返回字段 ${no}：引用了不存在的步骤`)
      else {
        const outs = stepOutputs(skill.steps[idx]!, allSkills)
        if (!outs.includes(parsed.field!)) errors.push(`返回字段 ${no}：第 ${idx + 1} 步没有输出 ${parsed.field}`)
      }
    } else if (parsed.kind === 'input') {
      if (!skill.parameters.some((p) => p.name === parsed.ref)) errors.push(`返回字段 ${no}：引用了不存在的入参`)
    }
  })

  return errors
}
