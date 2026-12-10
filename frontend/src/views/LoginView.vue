<script setup lang="ts">
import { ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  EyeIcon,
  EyeOffIcon,
  LockIcon,
  UserIcon,
} from '@lucide/vue'
import BrandMark from '@/components/common/BrandMark.vue'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Checkbox } from '@/components/ui/checkbox'
import { useAuthStore } from '@/stores/auth'
import { useSettingsStore } from '@/stores/settings'
import { toast } from 'vue-sonner'

const auth = useAuthStore()
const settings = useSettingsStore()
const router = useRouter()
const route = useRoute()

const username = ref('admin')
const password = ref('skillhub')
const remember = ref(true)
const showPassword = ref(false)
const errors = ref<{ username?: string; password?: string }>({})

async function submit() {
  errors.value = {}
  if (!username.value.trim()) errors.value.username = '请输入用户名'
  if (!password.value.trim()) errors.value.password = '请输入密码'
  if (errors.value.username || errors.value.password) return

  const ok = await auth.login(username.value, password.value, remember.value)
  if (ok) {
    toast.success('登录成功', { description: '欢迎回到 SkillHub' })
    router.replace((route.query.redirect as string) || '/dashboard')
  } else {
    toast.error('登录失败', { description: auth.error })
  }
}
</script>

<template>
  <div class="grid min-h-svh lg:grid-cols-2">
    <!-- 品牌区（流光背景） -->
    <div class="aurora relative hidden overflow-hidden lg:flex lg:flex-col lg:justify-between lg:p-10">
      <!-- 流动光斑 -->
      <div class="aurora-blob aurora-blob-1" />
      <div class="aurora-blob aurora-blob-2" />
      <div class="aurora-blob aurora-blob-3" />
      <div class="aurora-grid" />
      <div class="aurora-vignette" />

      <div class="relative z-10 flex items-center gap-2 text-white">
        <BrandMark :size="32" />
        <span class="text-sm font-medium">{{ settings.platformName }}</span>
      </div>

      <div class="relative z-10 max-w-sm text-white">
        <h1 class="text-2xl font-semibold leading-snug">连接你的 AI 项目，赋能你的 Agent</h1>
        <p class="mt-2 text-sm text-white/70">Connect your AI projects. Empower your agents.</p>
        <div class="mt-6 flex flex-wrap gap-1.5">
          <span
            v-for="tag in ['Adapter 接入', 'Skill 元数据', '环境隔离', '任务可追踪']"
            :key="tag"
            class="rounded-md border border-white/20 bg-white/5 px-2 py-1 text-xs text-white/80 backdrop-blur-sm"
          >
            {{ tag }}
          </span>
        </div>
      </div>

      <p class="relative z-10 font-mono text-[11px] tracking-[0.2em] text-white/35">v0.1.0</p>
    </div>

    <!-- 表单区 -->
    <div class="flex items-center justify-center bg-background px-6 py-12">
      <div class="w-full max-w-[340px]">
        <div class="mb-8 flex items-center gap-2 lg:hidden">
          <BrandMark :size="32" />
          <span class="text-sm font-medium">{{ settings.platformName }}</span>
        </div>

        <h2 class="text-xl font-semibold tracking-tight">欢迎回来</h2>
        <p class="mt-1 text-sm text-muted-foreground">登录 SkillHub，管理你的 AI 能力。</p>

        <form class="mt-6 space-y-4" @submit.prevent="submit">
          <div class="grid gap-2">
            <Label for="username">用户名</Label>
            <div class="relative">
              <UserIcon class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                id="username"
                v-model="username"
                placeholder="请输入用户名"
                class="h-9 pl-8"
                :aria-invalid="!!errors.username"
                autocomplete="username"
              />
            </div>
            <p v-if="errors.username" class="text-xs text-destructive">{{ errors.username }}</p>
          </div>

          <div class="grid gap-2">
            <Label for="password">密码</Label>
            <div class="relative">
              <LockIcon class="pointer-events-none absolute left-2.5 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
              <Input
                id="password"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                placeholder="请输入密码"
                class="h-9 pl-8 pr-9"
                :aria-invalid="!!errors.password"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 text-muted-foreground transition-colors hover:text-foreground"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <component :is="showPassword ? EyeOffIcon : EyeIcon" class="size-4" />
              </button>
            </div>
            <p v-if="errors.password" class="text-xs text-destructive">{{ errors.password }}</p>
          </div>

          <div class="flex items-center justify-between">
            <label class="flex cursor-pointer items-center gap-2 text-sm">
              <Checkbox v-model="remember" />
              记住我
            </label>
            <button
              type="button"
              class="text-xs text-muted-foreground transition-colors hover:text-foreground"
              @click="toast.info('当前阶段未接入真实认证服务')"
            >
              忘记密码？
            </button>
          </div>

          <Button type="submit" class="login-cta h-9 w-full" :disabled="auth.loading">
            {{ auth.loading ? '登录中…' : '登录' }}
          </Button>

          <p class="text-center text-xs text-muted-foreground">Mock 登录：任意用户名 + 4 位以上密码即可进入</p>
        </form>
      </div>
    </div>
  </div>
</template>

<style scoped>
/* ───────── 流光背景（仅登录页） ───────── */
.aurora {
  background:
    radial-gradient(120% 120% at 0% 0%, #1e1b4b 0%, #0b1020 48%, #05060d 100%);
  color: #fff;
}

.aurora-blob {
  position: absolute;
  border-radius: 9999px;
  filter: blur(70px);
  opacity: 0.55;
  will-change: transform;
}

.aurora-blob-1 {
  width: 34rem;
  height: 34rem;
  left: -8rem;
  top: -8rem;
  background: #2563eb;
  animation: aurora-drift-1 24s ease-in-out infinite alternate;
}

.aurora-blob-2 {
  width: 28rem;
  height: 28rem;
  right: -6rem;
  top: 12%;
  background: #8b5cf6;
  animation: aurora-drift-2 28s ease-in-out infinite alternate;
}

.aurora-blob-3 {
  width: 26rem;
  height: 26rem;
  left: 18%;
  bottom: -10rem;
  background: #06b6d4;
  opacity: 0.4;
  animation: aurora-drift-3 32s ease-in-out infinite alternate;
}

@keyframes aurora-drift-1 {
  from { transform: translate3d(0, 0, 0) scale(1); }
  to { transform: translate3d(5rem, 4rem, 0) scale(1.15); }
}

@keyframes aurora-drift-2 {
  from { transform: translate3d(0, 0, 0) scale(1.05); }
  to { transform: translate3d(-4rem, 5rem, 0) scale(0.95); }
}

@keyframes aurora-drift-3 {
  from { transform: translate3d(0, 0, 0) scale(0.95); }
  to { transform: translate3d(4rem, -3rem, 0) scale(1.2); }
}

.aurora-grid {
  position: absolute;
  inset: 0;
  background-image:
    linear-gradient(to right, rgb(255 255 255 / 0.06) 1px, transparent 1px),
    linear-gradient(to bottom, rgb(255 255 255 / 0.06) 1px, transparent 1px);
  background-size: 48px 48px;
  mask-image: radial-gradient(ellipse at 30% 20%, black 20%, transparent 72%);
}

.aurora-vignette {
  position: absolute;
  inset: 0;
  background: radial-gradient(100% 100% at 50% 40%, transparent 35%, rgb(0 0 0 / 0.55) 100%);
}

@media (prefers-reduced-motion: reduce) {
  .aurora-blob { animation: none; }
}

/* 登录按钮：与左侧流光区呼应的渐变 */
.login-cta {
  position: relative;
  overflow: hidden;
  border: 0;
  color: #fff;
  background-image: linear-gradient(120deg, #2563eb 0%, #6366f1 45%, #8b5cf6 75%, #06b6d4 100%);
  background-size: 220% 100%;
  box-shadow: 0 8px 24px -12px rgb(99 102 241 / 0.8);
  transition: background-position 600ms ease, box-shadow 300ms ease, transform 150ms ease;
}

.login-cta:hover:not(:disabled) {
  background-position: 100% 0;
  box-shadow: 0 10px 28px -10px rgb(139 92 246 / 0.85);
}

.login-cta:active:not(:disabled) {
  transform: translateY(1px);
}

.login-cta:disabled {
  opacity: 0.7;
}

@media (prefers-reduced-motion: reduce) {
  .login-cta { transition: none; }
}

</style>
