/**
 * 轻量 Markdown → HTML 渲染器（零第三方依赖，仅服务于 SKILL.md 预览）
 *
 * 安全策略：所有文本一律先经过 `escapeHtml` 转义，再拼装成标签；
 * 因此渲染结果中不可能出现来自数据源的可执行 HTML/脚本。
 *
 * 支持：# / ## / ### 标题、段落、`>` 引用、`-` 无序列表、
 *       `| a | b |` 表格（含分隔行对齐）、``` 围栏代码块、
 *       `行内代码`、**粗体**。
 */

const ESCAPE_MAP: Record<string, string> = {
  '&': '&amp;',
  '<': '&lt;',
  '>': '&gt;',
  '"': '&quot;',
  "'": '&#39;',
}

/** HTML 转义（& < > " '）——任何进入模板的文本都必须先经过它 */
export function escapeHtml(value: string): string {
  return value.replace(/[&<>"']/g, (char) => ESCAPE_MAP[char] ?? char)
}

/** 粗体：**x** → <strong>x</strong>（入参必须是已转义文本） */
function renderBold(escaped: string): string {
  return escaped.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
}

/** 行内渲染：先转义，再处理 `行内代码`（内部不再解析粗体），最后处理粗体 */
function renderInline(text: string): string {
  const chunks: string[] = []
  const codePattern = /`([^`]+)`/g
  let cursor = 0
  let match = codePattern.exec(text)

  while (match) {
    chunks.push(renderBold(escapeHtml(text.slice(cursor, match.index))))
    chunks.push(`<code>${escapeHtml(match[1])}</code>`)
    cursor = match.index + match[0].length
    match = codePattern.exec(text)
  }
  chunks.push(renderBold(escapeHtml(text.slice(cursor))))

  return chunks.join('')
}

const FENCE_PATTERN = /^\s*(`{3,}|~{3,})\s*([A-Za-z0-9_+-]*)\s*$/
const HEADING_PATTERN = /^\s{0,3}(#{1,6})\s+(.*)$/
const LIST_PATTERN = /^\s{0,3}[-*+]\s+(.*)$/
const QUOTE_PATTERN = /^\s{0,3}>\s?(.*)$/
const TABLE_ROW_PATTERN = /^\s*\|.*\|\s*$/
const TABLE_DIVIDER_PATTERN = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/
const HR_PATTERN = /^\s{0,3}(-{3,}|\*{3,}|_{3,})\s*$/

/** 取第一个捕获组，避免调用处使用非空断言 */
function group1(line: string, pattern: RegExp): string {
  const matched = line.match(pattern)
  return matched ? matched[1] : ''
}

function isTableDivider(line: string | undefined): boolean {
  return line !== undefined && line.includes('-') && TABLE_DIVIDER_PATTERN.test(line)
}

/** 该行是否开启一个块级结构（段落收集时需要停下） */
function startsBlock(line: string): boolean {
  return (
    FENCE_PATTERN.test(line) ||
    HEADING_PATTERN.test(line) ||
    TABLE_ROW_PATTERN.test(line) ||
    LIST_PATTERN.test(line) ||
    QUOTE_PATTERN.test(line) ||
    HR_PATTERN.test(line)
  )
}

function splitTableRow(row: string): string[] {
  let body = row.trim()
  if (body.startsWith('|')) body = body.slice(1)
  if (body.endsWith('|')) body = body.slice(0, -1)
  return body.split('|').map((cell) => cell.trim())
}

/** 由分隔行推导每一列的对齐方式 */
function resolveAligns(divider: string): (string | null)[] {
  return splitTableRow(divider).map((cell) => {
    const left = cell.startsWith(':')
    const right = cell.endsWith(':')
    if (left && right) return 'center'
    if (right) return 'right'
    if (left) return 'left'
    return null
  })
}

function renderTable(headers: string[], aligns: (string | null)[], rows: string[][]): string {
  const style = (index: number) => {
    const align = aligns[index]
    return align ? ` style="text-align:${align}"` : ''
  }

  const head = headers.map((cell, index) => `<th${style(index)}>${renderInline(cell)}</th>`).join('')

  const body = rows
    .map((row) => {
      const cells: string[] = []
      for (let index = 0; index < headers.length; index += 1) {
        cells.push(`<td${style(index)}>${renderInline(row[index] ?? '')}</td>`)
      }
      return `<tr>${cells.join('')}</tr>`
    })
    .join('')

  return `<table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`
}

/**
 * Markdown → 安全 HTML
 * 空输入返回空字符串；未识别的行按段落处理，不会抛错。
 */
export function renderMarkdown(markdown: string): string {
  if (!markdown) return ''

  const lines = markdown.replace(/\r\n?/g, '\n').split('\n')
  const blocks: string[] = []
  let index = 0

  while (index < lines.length) {
    const line = lines[index]

    // 空行
    if (!line.trim()) {
      index += 1
      continue
    }

    // 围栏代码块
    const fence = line.match(FENCE_PATTERN)
    if (fence) {
      const marker = fence[1].charAt(0)
      const language = fence[2]
      const code: string[] = []
      index += 1
      while (index < lines.length && !lines[index].trim().startsWith(marker.repeat(3))) {
        code.push(lines[index])
        index += 1
      }
      index += 1 // 跳过收尾围栏
      const languageClass = language ? ` class="language-${escapeHtml(language)}"` : ''
      blocks.push(`<pre><code${languageClass}>${escapeHtml(code.join('\n'))}</code></pre>`)
      continue
    }

    // 表格：当前行是表格行，且下一行是分隔行
    if (TABLE_ROW_PATTERN.test(line) && isTableDivider(lines[index + 1])) {
      const headers = splitTableRow(line)
      const aligns = resolveAligns(lines[index + 1])
      index += 2
      const rows: string[][] = []
      while (index < lines.length && TABLE_ROW_PATTERN.test(lines[index])) {
        rows.push(splitTableRow(lines[index]))
        index += 1
      }
      blocks.push(renderTable(headers, aligns, rows))
      continue
    }

    // 标题
    if (HEADING_PATTERN.test(line)) {
      const level = Math.min(group1(line, HEADING_PATTERN).length, 6)
      const text = line.match(HEADING_PATTERN)?.[2] ?? ''
      blocks.push(`<h${level}>${renderInline(text)}</h${level}>`)
      index += 1
      continue
    }

    // 分隔线（.markdown-body 未定义 hr 样式，这里补充设计 token）
    if (HR_PATTERN.test(line)) {
      blocks.push('<hr class="mb-4 mt-4 border-t border-border">')
      index += 1
      continue
    }

    // 无序列表
    if (LIST_PATTERN.test(line)) {
      const items: string[] = []
      while (index < lines.length && LIST_PATTERN.test(lines[index])) {
        items.push(group1(lines[index], LIST_PATTERN))
        index += 1
      }
      blocks.push(`<ul>${items.map((item) => `<li>${renderInline(item)}</li>`).join('')}</ul>`)
      continue
    }

    // 引用块
    if (QUOTE_PATTERN.test(line)) {
      const quoted: string[] = []
      while (index < lines.length && QUOTE_PATTERN.test(lines[index])) {
        quoted.push(group1(lines[index], QUOTE_PATTERN))
        index += 1
      }
      blocks.push(
        `<blockquote class="mb-3 rounded-md border-l-2 border-border bg-secondary/60 px-3 py-2 text-xs leading-5 text-muted-foreground">${quoted
          .map((item) => renderInline(item))
          .join('<br>')}</blockquote>`,
      )
      continue
    }

    // 段落：吞掉连续的非空、非块起始行
    const paragraph: string[] = []
    while (index < lines.length && lines[index].trim() && !startsBlock(lines[index])) {
      paragraph.push(lines[index].trim())
      index += 1
    }
    if (!paragraph.length) {
      // 兜底：理论上不会命中，避免任何死循环
      index += 1
      continue
    }
    blocks.push(`<p>${renderInline(paragraph.join('\n'))}</p>`)
  }

  return blocks.join('\n')
}
