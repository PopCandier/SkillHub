/** Markdown 渲染与代码高亮（纯函数，无浏览器依赖） */
import { describe, expect, it } from 'vitest'
import { highlightCode, renderMarkdown } from '@/lib/markdown'

describe('highlightCode', () => {
  it('标记 Python 关键字、字符串与注释', () => {
    const html = highlightCode('def f():\n    return "hi"  # note', 'python')
    expect(html).toContain('tok-kw')
    expect(html).toContain('tok-str')
    expect(html).toContain('tok-com')
    expect(html).toContain('&quot;hi&quot;')
  })

  it('JSON 键单独着色', () => {
    const html = highlightCode('{"name": "x", "count": 2}', 'json')
    expect(html).toContain('tok-key')
    expect(html).toContain('tok-num')
  })

  it('转义 HTML，不产生可执行标签', () => {
    const html = highlightCode('<script>alert(1)</script>', 'ts')
    expect(html).not.toContain('<script>')
    expect(html).toContain('&lt;script&gt;')
  })

  it('未知语言原样输出', () => {
    expect(highlightCode('plain text', '')).toContain('plain text')
  })
})

describe('renderMarkdown', () => {
  it('代码块带语言标记与高亮', () => {
    const html = renderMarkdown(['```python', 'def f():', '    return 1', '```'].join('\n'))
    expect(html).toContain('data-lang="python"')
    expect(html).toContain('tok-kw')
  })

  it('表格与行内代码', () => {
    const html = renderMarkdown(['| a | b |', '|---|---|', '| 1 | `x` |'].join('\n'))
    expect(html).toContain('md-table')
    expect(html).toContain('<code>x</code>')
  })
})
