import { defineStore } from 'pinia'
import type { AppSettings } from '@/types'
import { seedSettings } from '@/stores/mock/seed'
import { clone } from '@/lib/utils'

const STORAGE_KEY = 'skillhub.settings'

function load(): AppSettings {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (!raw) return clone(seedSettings)
    return { ...clone(seedSettings), ...(JSON.parse(raw) as Partial<AppSettings>) }
  } catch {
    return clone(seedSettings)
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
      this.settings = clone(seedSettings)
      localStorage.setItem(STORAGE_KEY, JSON.stringify(this.settings))
    },
  },
})
