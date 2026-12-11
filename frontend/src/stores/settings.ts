import { defineStore } from 'pinia'
import type { AppSettings } from '@/types'
import { clone } from '@/lib/utils'

/**
 * 前端偏好（主题、语言、表格习惯等）存浏览器；平台级限制（附件/预览上限、
 * 任务保留期、工作区配额）在后端 config/platform.json，由设置页「平台限制」维护。
 */
const DEFAULT_SETTINGS: AppSettings = {
  platformName: 'SkillHub',
  language: 'zh-CN',
  theme: 'light',
  timeFormat: '24h',
  skillOutputDir: '',
  autoGenerateSkillMd: true,
  agentScanDirs: [],
  defaultTimeoutSeconds: 120,
  idleTimeoutSeconds: 600,
  logLevel: 'info',
  maxConcurrency: 4,
  apiKeys: [],
  maskSecrets: true,
  allowLocalLogin: true,
}

const STORAGE_KEY = 'skillhub.settings'

function load(): AppSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return clone(DEFAULT_SETTINGS)
    return { ...clone(DEFAULT_SETTINGS), ...(JSON.parse(raw) as Partial<AppSettings>) }
  } catch {
    return clone(DEFAULT_SETTINGS)
  }
}

export const useSettingsStore = defineStore('settings', {
  state: () => ({
    settings: load(),
  }),

  getters: {
    platformName: (s) => s.settings.platformName,
    theme: (s) => s.settings.theme,
  },

  actions: {
    update(patch: Partial<AppSettings>) {
      this.settings = { ...this.settings, ...patch }
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.settings))
    },
    reset() {
      this.settings = clone(DEFAULT_SETTINGS)
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.settings))
    },
  },
})

export { DEFAULT_SETTINGS }
