export { cn } from 'cn'

import { toRaw } from 'vue'

/**
 * 深拷贝。
 * structuredClone 无法克隆 Vue 的 reactive Proxy（抛 DataCloneError），
 * Store 里的对象必须先 toRaw 再克隆。禁止在业务代码里直接调用 structuredClone。
 */
export function clone<T>(value: T): T {
  const raw = toRaw(value as object)
  try {
    return structuredClone(raw) as T
  } catch {
    return JSON.parse(JSON.stringify(raw)) as T
  }
}

export function uid(prefix = 'id'): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 8)}`
}

/** 读取时间格式偏好（设置页可切换 24h / 12h） */
function timeFormat(): '24h' | '12h' {
  try {
    const raw = localStorage.getItem('skillhub.settings')
    if (!raw) return '24h'
    return (JSON.parse(raw)?.timeFormat as '24h' | '12h') || '24h'
  } catch {
    return '24h'
  }
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return '—'
  const pad = (n: number) => String(n).padStart(2, '0')
  const date = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  if (timeFormat() === '12h') {
    const hour = d.getHours() % 12 || 12
    const suffix = d.getHours() < 12 ? 'AM' : 'PM'
    return `${date} ${pad(hour)}:${pad(d.getMinutes())} ${suffix}`
  }
  return `${date} ${pad(d.getHours())}:${pad(d.getMinutes())}`
}

export function formatFromNow(iso: string | null | undefined): string {
  if (!iso) return '—'
  const diff = Date.now() - new Date(iso).getTime()
  if (Number.isNaN(diff)) return '—'
  const min = Math.floor(diff / 60000)
  if (min < 1) return '刚刚'
  if (min < 60) return `${min} 分钟前`
  const hour = Math.floor(min / 60)
  if (hour < 24) return `${hour} 小时前`
  const day = Math.floor(hour / 24)
  if (day < 30) return `${day} 天前`
  return formatDateTime(iso).slice(0, 10)
}

export function formatDuration(ms: number | null | undefined): string {
  if (ms == null) return '—'
  if (ms < 1000) return `${Math.round(ms)}ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)}s`
  const m = Math.floor(ms / 60000)
  const s = Math.round((ms % 60000) / 1000)
  return `${m}m ${s}s`
}

export function prettyJson(value: unknown): string {
  try {
    return JSON.stringify(value, null, 2)
  } catch {
    return String(value)
  }
}

export function downloadText(filename: string, content: string) {
  const blob = new Blob([content], { type: 'text/markdown;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  a.click()
  URL.revokeObjectURL(url)
}

/** File → base64（不含 data: 前缀），用于上传到工作区 */
export function fileToBase64(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => {
      const result = String(reader.result ?? '')
      resolve(result.includes(',') ? result.slice(result.indexOf(',') + 1) : result)
    }
    reader.onerror = () => reject(reader.error ?? new Error('读取文件失败'))
    reader.readAsDataURL(file)
  })
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}
