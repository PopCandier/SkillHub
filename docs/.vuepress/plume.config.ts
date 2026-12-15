import { defineThemeConfig } from 'vuepress-theme-plume'
import collections from './collections'
import navbar from './navbar'

export default defineThemeConfig({
  logo: '/images/logo.svg',

  social: [{ icon: 'github', link: 'https://github.com/PopCandier/SkillHub' }],

  // 页脚署名
  footer: { message: 'Powered by ManyManyAI' },

  navbar,
  collections,
})
