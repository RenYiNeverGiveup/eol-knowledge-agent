<template>
  <div class="markdown-body" v-html="rendered"></div>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { useMarkdown } from '@/composables/useMarkdown'

const props = defineProps<{ source: string }>()

const { render } = useMarkdown()
const rendered = computed(() => render(props.source || ''))
</script>

<style>
@import '@/styles/markdown.css';
</style>