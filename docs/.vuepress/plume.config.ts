import { defineThemeConfig } from 'vuepress-theme-plume'
import collections from './collections'
import navbar from './navbar'

export default defineThemeConfig({
  logo: '/images/logo.svg',

  social: [{ icon: 'github', link: 'https://github.com/PopCandier/SkillHub' }],

  navbar,
  collections,
})
