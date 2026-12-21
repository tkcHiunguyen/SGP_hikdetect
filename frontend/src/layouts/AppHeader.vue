<script setup>
import { useRoute, useRouter } from 'vue-router'
import AppButton from '@/components/ui/AppButton.vue'
import { PAGE_ROUTES } from '@/router.js'

const route = useRoute()
const router = useRouter()
</script>

<template>
  <header class="app-header flex flex-wrap items-center">
    <div class="header-brand flex min-w-0 items-center">
      <span class="brand-square shrink-0" aria-hidden="true"></span>
      <span class="app-title font-bold">HIK DETECT CONTROL</span>
    </div>
    <nav class="header-nav ms-auto flex flex-wrap justify-end" aria-label="Main navigation">
      <AppButton
        v-for="page in PAGE_ROUTES"
        :key="page.name"
        variant="navigation"
        :selected="route.name === page.name"
        @click="router.push({ name: page.name })"
      >
        {{ page.meta.label }}
      </AppButton>
    </nav>
  </header>
</template>

<style scoped>
.app-header {
  min-height: var(--hk-header-height);
  padding: 8px 18px;
  box-shadow: inset 0 -1px var(--hk-hairline);
  color: var(--hk-header-text);
  transition: box-shadow var(--hk-motion-color), color var(--hk-motion-color);
}

.app-header, .header-brand, .header-nav { gap: 10px; }

.brand-square {
  width: 10px;
  height: 10px;
  background-color: var(--hk-primary);
}

.app-title { font-size: 17pt; line-height: 1.2; }

@media (max-width: 640px) {
  .app-header { padding-inline: 12px; }
  .app-title { font-size: 14px; }
  .header-nav { gap: 6px; }
}
</style>
