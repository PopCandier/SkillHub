import { defineStore } from 'pinia'

export interface SessionUser {
  username: string
  displayName: string
  role: string
  avatar?: string
}

const STORAGE_KEY = 'skillhub.session'

function readSession(): SessionUser | null {
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    return raw ? (JSON.parse(raw) as SessionUser) : null
  } catch {
    return null
  }
}

export const useAuthStore = defineStore('auth', {
  state: () => ({
    user: readSession(),
    loading: false,
    error: '',
  }),

  getters: {
    isAuthenticated: (s) => s.user !== null,
    initials: (s) =>
      (s.user?.displayName ?? 'U')
        .split(/\s+/)
        .map((w) => w[0])
        .join('')
        .slice(0, 2)
        .toUpperCase(),
  },

  actions: {
    /** Mock 登录：不接入真实认证服务 */
    async login(username: string, password: string, remember: boolean) {
      this.loading = true
      this.error = ''
      await new Promise((r) => setTimeout(r, 700))
      if (!username.trim() || !password.trim()) {
        this.error = '用户名和密码不能为空'
        this.loading = false
        return false
      }
      if (password.length < 4) {
        this.error = '密码长度至少 4 位（Mock 校验）'
        this.loading = false
        return false
      }
      const user: SessionUser = {
        username,
        displayName: username.charAt(0).toUpperCase() + username.slice(1),
        role: '平台管理员',
      }
      this.user = user
      if (remember) localStorage.setItem(STORAGE_KEY, JSON.stringify(user))
      this.loading = false
      return true
    },

    logout() {
      this.user = null
      localStorage.removeItem(STORAGE_KEY)
    },
  },
})
