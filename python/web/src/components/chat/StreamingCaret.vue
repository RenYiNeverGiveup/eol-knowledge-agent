<template>
  <span v-if="visible" class="streaming-caret"></span>
</template>

<script setup lang="ts">
defineProps<{ visible: boolean }>()
</script>