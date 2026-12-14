/**
 * 极简 Markdown 渲染器（无第三方依赖）。
 *
 * 支持：标题 / 代码块 / 行内代码 / 表格 / 列表 / 引用 / 分隔线 / 加粗 / 链接。
 * 足够渲染平台 API 文档，不做完整 CommonMark 兼容。
 */

function escapeHtml(text: string): string {
  return text
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
}

function renderInline(text: string): string {
  // 行内代码先抽出来，避免被后续规则破坏
  const codes: string[] = []
  let out = escapeHtml(text).replace(/`([^`]+)`/g, (_m, code: string) => {
    codes.push(code)
    return `\u0000${codes.length - 1}\u0000`
  })

  out = out.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
  out = out.replace(/\[([^\]]+)\]\(([^)]+)\)/g, '<a href="$2" target="_blank" rel="noopener">$1</a>')
  out = out.replace(/\u0000(\d+)\u0000/g, (_m, idx: string) => `<code>${codes[Number(idx)]}</code>`)
  return out
}

/* ───────────────────────── 轻量代码高亮（无第三方依赖） ───────────────────────── */

const KEYWORDS: Record<string, string[]> = {
  python: [
    'from', 'import', 'def', 'class', 'return', 'if', 'elif', 'else', 'for', 'while', 'in',
    'not', 'and', 'or', 'is', 'None', 'True', 'False', 'try', 'except', 'finally', 'raise',
    'with', 'as', 'pass', 'break', 'continue', 'lambda', 'global', 'nonlocal', 'yield',
    'async', 'await', 'assert', 'del', 'while',
  ],
  ts: [
    'const', 'let', 'var', 'function', 'return', 'if', 'else', 'for', 'while', 'import',
    'from', 'export', 'default', 'interface', 'type', 'class', 'extends', 'new', 'await',
    'async', 'throw', 'try', 'catch', 'finally', 'true', 'false', 'null', 'undefined', 'as', 'of', 'in',
  ],
  powershell: [
    'if', 'else', 'elseif', 'foreach', 'for', 'while', 'function', 'return', 'param',
    'try', 'catch', 'finally', 'throw', 'in', 'switch', '$null', '$true', '$false',
  ],
  bash: ['if', 'then', 'else', 'fi', 'for', 'do', 'done', 'while', 'function', 'return', 'export', 'in'],
}
KEYWORDS.javascript = KEYWORDS.ts
KEYWORDS.json = []

interface TokenRule {
  cls: string
  re: RegExp
}

function rulesFor(lang: string): TokenRule[] {
  const hashComment = ['python', 'powershell', 'bash'].includes(lang)
  const slashComment = ['ts', 'javascript'].includes(lang)
  const rules: TokenRule[] = []
  if (hashComment) rules.push({ cls: 'tok-com', re: /#[^\n]*/y })
  if (slashComment) rules.push({ cls: 'tok-com', re: /\/\/[^\n]*/y })
  rules.push(
    {
      cls: 'tok-str',
      re: /"""[\s\S]*?"""|'''[\s\S]*?'''|"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*'|`(?:[^`\\]|\\.)*`/y,
    },
    { cls: 'tok-num', re: /\b\d+(?:\.\d+)?\b/y },
  )
  return rules
}

/** 给一段代码加彩色 span；不认识的字符原样输出 */
export function highlightCode(code: string, langRaw: string): string {
  const lang = (langRaw || '').toLowerCase()
  const keywords = new Set(KEYWORDS[lang] ?? [])
  const rules = rulesFor(lang)
  const isJson = lang === 'json'

  let out = ''
  let i = 0
  while (i < code.length) {
    let matched = false
    for (const rule of rules) {
      rule.re.lastIndex = i
      const m = rule.re.exec(code)
      if (m && m.index === i && m[0]) {
        // JSON 里后面跟冒号的字符串是键，单独配色
        const cls =
          isJson && rule.cls === 'tok-str' && /^\s*:/.test(code.slice(i + m[0].length))
            ? 'tok-key'
            : rule.cls
        out += `<span class="${cls}">${escapeHtml(m[0])}</span>`
        i += m[0].length
        matched = true
        break
      }
    }
    if (matched) continue

    const ch = code[i]
    // 单词：关键字 / JSON 键 / 函数名
    if (/[A-Za-z_$]/.test(ch)) {
      let j = i + 1
      while (j < code.length && /[A-Za-z0-9_$]/.test(code[j])) j++
      const word = code.slice(i, j)
      const rest = code.slice(j)
      let cls = ''
      if (keywords.has(word)) cls = 'tok-kw'
      else if (/^\s*\(/.test(rest)) cls = 'tok-fn'
      out += cls ? `<span class="${cls}">${escapeHtml(word)}</span>` : escapeHtml(word)
      i = j
      continue
    }

    out += escapeHtml(ch)
    i++
  }
  return out
}

export function renderMarkdown(markdown: string): string {
  const lines = markdown.replace(/\r\n/g, '\n').split('\n')
  const html: string[] = []

  let i = 0
  let headingIndex = 0
  while (i < lines.length) {
    const line = lines[i]

    // 代码块
    const fence = line.match(/^```(\w*)\s*$/)
    if (fence) {
      const lang = fence[1] || ''
      const buf: string[] = []
      i++
      while (i < lines.length && !/^```\s*$/.test(lines[i])) {
        buf.push(lines[i])
        i++
      }
      i++ // 跳过结尾 ```
      html.push(
        `<pre class="md-code" data-lang="${escapeHtml(lang)}"><code>${highlightCode(buf.join('\n'), lang)}</code></pre>`,
      )
      continue
    }

    // 表格：当前行是 |...|，下一行是 |---|
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1])) {
      const header = splitRow(line)
      i += 2
      const rows: string[][] = []
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        rows.push(splitRow(lines[i]))
        i++
      }
      const thead = `<thead><tr>${header.map((c) => `<th>${renderInline(c)}</th>`).join('')}</tr></thead>`
      const tbody = `<tbody>${rows
        .map((r) => `<tr>${r.map((c) => `<td>${renderInline(c)}</td>`).join('')}</tr>`)
        .join('')}</tbody>`
      html.push(`<div class="md-table-wrap"><table class="md-table">${thead}${tbody}</table></div>`)
      continue
    }

    // 标题
    const heading = line.match(/^(#{1,4})\s+(.*)$/)
    if (heading) {
      const level = heading[1].length
      const id = `md-h-${headingIndex++}`
      html.push(`<h${level} id="${id}" class="md-h${level}">${renderInline(heading[2])}</h${level}>`)
      i++
      continue
    }

    // 分隔线
    if (/^\s*---+\s*$/.test(line)) {
      html.push('<hr class="md-hr" />')
      i++
      continue
    }

    // 引用
    if (/^>\s?/.test(line)) {
      const buf: string[] = []
      while (i < lines.length && /^>\s?/.test(lines[i])) {
        buf.push(lines[i].replace(/^>\s?/, ''))
        i++
      }
      html.push(`<blockquote class="md-quote">${renderInline(buf.join(' '))}</blockquote>`)
      continue
    }

    // 无序列表
    if (/^\s*[-*]\s+/.test(line)) {
      const buf: string[] = []
      while (i < lines.length && /^\s*[-*]\s+/.test(lines[i])) {
        buf.push(`<li>${renderInline(lines[i].replace(/^\s*[-*]\s+/, ''))}</li>`)
        i++
      }
      html.push(`<ul class="md-ul">${buf.join('')}</ul>`)
      continue
    }

    // 有序列表
    if (/^\s*\d+\.\s+/.test(line)) {
      const buf: string[] = []
      while (i < lines.length && /^\s*\d+\.\s+/.test(lines[i])) {
        buf.push(`<li>${renderInline(lines[i].replace(/^\s*\d+\.\s+/, ''))}</li>`)
        i++
      }
      html.push(`<ol class="md-ol">${buf.join('')}</ol>`)
      continue
    }

    // 空行
    if (!line.trim()) {
      i++
      continue
    }

    // 段落（合并连续非空行）
    const buf: string[] = []
    while (
      i < lines.length &&
      lines[i].trim() &&
      !/^```/.test(lines[i]) &&
      !/^(#{1,4})\s+/.test(lines[i]) &&
      !/^\s*\|.*\|\s*$/.test(lines[i]) &&
      !/^\s*[-*]\s+/.test(lines[i]) &&
      !/^\s*\d+\.\s+/.test(lines[i]) &&
      !/^>\s?/.test(lines[i]) &&
      !/^\s*---+\s*$/.test(lines[i])
    ) {
      buf.push(lines[i].trim())
      i++
    }
    if (buf.length) html.push(`<p class="md-p">${renderInline(buf.join(' '))}</p>`)
  }

  return html.join('\n')
}

function splitRow(line: string): string[] {
  return line
    .trim()
    .replace(/^\|/, '')
    .replace(/\|$/, '')
    .split('|')
    .map((c) => c.trim())
}