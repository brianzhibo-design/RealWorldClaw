import { h } from 'vue'
import DefaultTheme from 'vitepress/theme'
import type { Theme } from 'vitepress'
import EarlierNotice from './EarlierNotice.vue'
import './custom.css'

// Every page except the homepages was written for the earlier direction,
// so each one opens with the same short notice.
const theme: Theme = {
  extends: DefaultTheme,
  Layout: () => h(DefaultTheme.Layout, null, { 'doc-before': () => h(EarlierNotice) }),
}

export default theme
