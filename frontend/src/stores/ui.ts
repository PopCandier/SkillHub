import { defineStore } from 'pinia'

export const useUiStore = defineStore('ui', {
  state: () => ({
    /** 页面级刷新计数，供顶部“刷新”按钮触发列表重取 */
    refreshTick: 0,
  }),
  actions: {
    refresh() {
      this.refreshTick += 1
    },
  },
})
