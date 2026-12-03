/**
 * 全局设置 store（主题、能力 toggles 等）
 */
import { defineStore } from 'pinia'
import { ref, watch } from 'vue'

export type Theme = 'light' | 'dark'

const STORAGE_KEY = 'eol-settings-v1'

interface Settings {
  theme: Theme
  deepThinking: boolean
  webSearch: boolean
  sidebarCollapsed: boolean
  currentKbId: string
}

const defaultSettings: Settings = {
  theme: 'light',
  deepThinking: false,
  webSearch: false,
  sidebarCollapsed: false,
  currentKbId: 'default'
}

export const useSettingsStore = defineStore('settings', () => {
  // 从 localStorage 恢复
  let initial: Settings = defaultSettings
  try {
    const raw = localStorage.getItem(STORAGE_KEY)
    if (raw) initial = { ...defaultSettings, ...JSON.parse(raw) }
  } catch {
    /* ignore */
  }

  const theme = ref<Theme>(initial.theme)
  const deepThinking = ref<boolean>(initial.deepThinking)
  const webSearch = ref<boolean>(initial.webSearch)
  const sidebarCollapsed = ref<boolean>(initial.sidebarCollapsed)
  const currentKbId = ref<string>(initial.currentKbId)

  // 应用主题到 data-theme
  function applyTheme(t: Theme) {
    document.documentElement.setAttribute('data-theme', t)
  }
  applyTheme(theme.value)

  function toggleTheme() {
    theme.value = theme.value === 'light' ? 'dark' : 'light'
    applyTheme(theme.value)
  }

  function toggleSidebar() {
    sidebarCollapsed.value = !sidebarCollapsed.value
  }

  // 持久化
  watch(
    [theme, deepThinking, webSearch, sidebarCollapsed, currentKbId],
    () => {
      const s: Settings = {
        theme: theme.value,
        deepThinking: deepThinking.value,
        webSearch: webSearch.value,
        sidebarCollapsed: sidebarCollapsed.value,
        currentKbId: currentKbId.value
      }
      localStorage.setItem(STORAGE_KEY, JSON.stringify(s))
    },
    { deep: false }
  )

  return {
    theme,
    deepThinking,
    webSearch,
    sidebarCollapsed,
    currentKbId,
    toggleTheme,
    toggleSidebar
  }
})