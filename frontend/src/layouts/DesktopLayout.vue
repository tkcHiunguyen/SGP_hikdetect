<script setup>
import AppToast from '@/components/ui/AppToast.vue'
import AppHeader from './AppHeader.vue'
</script>

<template>
  <div class="desktop-layout flex h-dvh min-w-0 flex-col overflow-clip">
    <AppHeader class="shrink-0" />
    <main class="grid min-h-0 min-w-0 flex-1 grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] overflow-clip">
      <slot />
    </main>
    <AppToast />
  </div>
</template>

<style scoped>
.desktop-layout {
  background-color: var(--hk-page-bg);
  transition: background-color var(--hk-motion-color);
}
</style>
