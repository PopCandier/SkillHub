/** 主题：light / dark / system（跟随系统），写入 <html class="dark"> */
export type ThemeMode = 'light' | 'dark' | 'system'

const MEDIA = '(prefers-color-scheme: dark)'
let stopWatching: (() => void) | null = null

function prefersDark(): boolean {
  return typeof window !== 'undefined' && window.matchMedia(MEDIA).matches
}

function paint(mode: ThemeMode): void {
  if (typeof document === 'undefined') return
  const dark = mode === 'dark' || (mode === 'system' && prefersDark())
  document.documentElement.classList.toggle('dark', dark)
  document.documentElement.style.colorScheme = dark ? 'dark' : 'light'
}

/** 应用主题；system 模式会监听系统切换 */
export function applyTheme(mode: ThemeMode): void {
  stopWatching?.()
  stopWatching = null
  paint(mode)

  if (mode !== 'system' || typeof window === 'undefined') return
  const media = window.matchMedia(MEDIA)
  const onChange = () => paint('system')
  media.addEventListener('change', onChange)
  stopWatching = () => media.removeEventListener('change', onChange)
}