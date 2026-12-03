<template>
  <div class="topbar-area">
    <div class="brand">
      <div class="brand-logo">豆</div>
      <span>eol-knowledge-agent</span>
    </div>
    <div class="right-actions">
      <button class="icon-btn" :title="theme === 'light' ? '切换深色' : '切换浅色'" @click="settings.toggleTheme()">
        <svg v-if="theme === 'light'" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <path d="M21 12.79A9 9 0 1 1 11.21 3 7 7 0 0 0 21 12.79z" />
        </svg>
        <svg v-else width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <circle cx="12" cy="12" r="5" />
          <line x1="12" y1="1" x2="12" y2="3" />
          <line x1="12" y1="21" x2="12" y2="23" />
          <line x1="4.22" y1="4.22" x2="5.64" y2="5.64" />
          <line x1="18.36" y1="18.36" x2="19.78" y2="19.78" />
          <line x1="1" y1="12" x2="3" y2="12" />
          <line x1="21" y1="12" x2="23" y2="12" />
          <line x1="4.22" y1="19.78" x2="5.64" y2="18.36" />
          <line x1="18.36" y1="5.64" x2="19.78" y2="4.22" />
        </svg>
      </button>
      <div
        class="user-avatar"
        style="width: 32px; height: 32px; border-radius: 50%; background: linear-gradient(135deg, #3d6bf0, #4e72ff); color: white; display: flex; align-items: center; justify-content: center; font-weight: 600; font-size: 13px;"
      >
        U
      </div>
    </div>
  </div>
</template>

<script setup lang="ts">
import { useSettingsStore } from '@/stores/settingsStore'

const settings = useSettingsStore()
const theme = settings.theme
</script>