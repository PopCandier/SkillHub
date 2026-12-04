/** 组合 Skill 绑定与校验的单元测试（纯逻辑，可无浏览器运行） */
import { describe, expect, it } from 'vitest'
import { bindingCandidates, parseBinding, validateComposite, stepOutputs } from '@/lib/composite'
import type { CompositeStep, Skill } from '@/types'

const skill = (id: string, over: Partial<Skill> = {}): Skill =>
  ({
    id,
    key: id,
    name: id,
    description: '',
    type: 'single',
    adapterId: 'adp_1',
    category: 'OCR',
    version: '1.0.0',
    enabled: true,
    parameters: [],
    outputs: [],
    execution: { mode: 'sync', timeoutSeconds: 60, maxConcurrency: 1, queueEnabled: true },
    examples: [],
    createdAt: '',
    updatedAt: '',
    ...over,
  }) as Skill

const ocr = skill('skl_ocr', {
  parameters: [{ id: 'p1', name: 'image', type: 'image', required: true, defaultValue: null, description: '' }],
  outputs: [{ id: 'o1', name: 'text', type: 'string', description: '', example: '' }],
})

const layout = skill('skl_layout', {
  parameters: [{ id: 'p2', name: 'text', type: 'string', required: true, defaultValue: null, description: '' }],
  outputs: [{ id: 'o2', name: 'poster', type: 'file', description: '', example: '' }],
})

const allSkills = [ocr, layout]

describe('parseBinding', () => {
  it('识别字面量 / 入参 / 步骤输出', () => {
    expect(parseBinding('ch').kind).toBe('literal')
    expect(parseBinding('$input.image')).toMatchObject({ kind: 'input', ref: 'image' })
    expect(parseBinding('$steps.s0.data.text')).toMatchObject({
      kind: 'step',
      stepId: 's0',
      field: 'text',
    })
    expect(parseBinding('$steps.bad').kind).toBe('unknown')
  })
})

describe('stepOutputs / bindingCandidates', () => {
  const steps: CompositeStep[] = [{ id: 's0', skillId: 'skl_ocr', note: '', bindings: {} }]

  it('取到该步骤的输出字段', () => {
    expect(stepOutputs(steps[0]!, allSkills)).toEqual(['text'])
  })

  it('候选包含入参与前序步骤输出，且不含未来步骤', () => {
    const cands = bindingCandidates([{ id: 'p0', name: 'image', type: 'image', required: true, defaultValue: null, description: '' }], steps, 1, allSkills)
    const values = cands.map((c) => c.value)
    expect(values).toContain('$input.image')
    expect(values).toContain('$steps.s0.data.text')
  })
})

describe('validateComposite', () => {
  const base = {
    key: 'poster_from_image',
    name: '海报',
    parameters: [
      { id: 'p0', name: 'image', type: 'image' as const, required: true, defaultValue: null, description: '' },
    ],
  }

  it('正确的两步编排应通过', () => {
    const errors = validateComposite(
      {
        ...base,
        steps: [
          { id: 's0', skillId: 'skl_ocr', note: '', bindings: { image: '$input.image' } },
          { id: 's1', skillId: 'skl_layout', note: '', bindings: { text: '$steps.s0.data.text' } },
        ],
        returns: [{ name: 'poster', type: 'file', description: '', from: '$steps.s1.data.poster' }],
      },
      allSkills,
    )
    expect(errors).toEqual([])
  })

  it('必填参数未绑定要报错', () => {
    const errors = validateComposite(
      {
        ...base,
        steps: [{ id: 's0', skillId: 'skl_ocr', note: '', bindings: {} }],
        returns: [{ name: 'poster', type: 'file', description: '', from: '' }],
      },
      allSkills,
    )
    expect(errors.join('|')).toContain('必填参数 image 未绑定')
  })

  it('引用未来步骤要报错', () => {
    const errors = validateComposite(
      {
        ...base,
        steps: [
          { id: 's0', skillId: 'skl_layout', note: '', bindings: { text: '$steps.s1.data.text' } },
          { id: 's1', skillId: 'skl_ocr', note: '', bindings: { image: '$input.image' } },
        ],
        returns: [{ name: 'poster', type: 'file', description: '', from: '$steps.s0.data.poster' }],
      },
      allSkills,
    )
    expect(errors.join('|')).toContain('只能引用前面步骤的输出')
  })

  it('禁止嵌套组合 Skill', () => {
    const composite = { ...layout, id: 'skl_comp', type: 'composite' as const }
    const errors = validateComposite(
      {
        ...base,
        steps: [{ id: 's0', skillId: 'skl_comp', note: '', bindings: {} }],
        returns: [{ name: 'x', type: 'string', description: '', from: '' }],
      },
      [...allSkills, composite],
    )
    expect(errors.join('|')).toContain('不能嵌套组合 Skill')
  })
})
