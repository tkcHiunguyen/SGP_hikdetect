<script setup>
import AppIcon from './AppIcon.vue'

defineProps({
  title: String, emptyText: String, emptyHint: String,
  titleTag: { type: String, default: 'h3' },
  titleId: String, wrapHeader: Boolean,
  emptyIcon: String, emptyIconMotion: String, outlinedBody: Boolean,
})
</script>

<template>
  <section class="app-panel flex min-h-0 min-w-0 flex-col gap-2 p-[9px]" :aria-labelledby="titleId">
    <header
      v-if="title || $slots.actions"
      class="flex shrink-0 items-center gap-2"
      :class="{ 'min-h-[var(--hk-compact-control-height)] flex-wrap': wrapHeader }"
    >
      <component
        :is="titleTag"
        v-if="title"
        :id="titleId"
        class="app-panel-title m-0 flex select-none items-center gap-2 text-[length:var(--hk-font-size-panel-title)] leading-tight font-bold uppercase"
        :class="wrapHeader ? 'shrink-0' : 'min-w-0'"
      >
        {{ title }}
      </component>
      <div
        v-if="$slots.actions"
        class="ml-auto flex items-center gap-2"
        :class="wrapHeader ? 'min-w-0 flex-1' : 'shrink-0'"
      >
        <slot name="actions" />
      </div>
    </header>
    <div class="relative flex min-h-0 min-w-0 flex-1 flex-col" :class="{ 'app-panel-outlined-body': outlinedBody }">
      <div
        class="min-h-0 flex-1 overflow-auto text-[length:var(--hk-font-size-panel-body)] leading-normal"
        :class="{ 'p-2': outlinedBody }"
        :inert="!!$slots.overlay"
      >
        <slot>
          <div
            v-if="emptyText"
            class="text-[color:var(--hk-text-muted)]"
            :class="{ 'grid min-h-full content-center justify-items-center gap-1 text-center text-balance': outlinedBody }"
          >
            <AppIcon
              v-if="emptyIcon"
              :src="emptyIcon"
              :hover-motion="emptyIconMotion"
              size="xl"
              color="var(--hk-accent-ink)"
              class="mb-1"
            />
            <span :class="{ 'font-bold text-[length:var(--hk-font-size-panel-title)] text-[color:var(--hk-text)]': outlinedBody }">
              {{ emptyText }}
            </span>
            <span v-if="emptyHint">{{ emptyHint }}</span>
          </div>
        </slot>
      </div>
      <slot name="overlay" />
    </div>
  </section>
</template>

<style scoped>
.app-panel {
  border: 1px solid var(--hk-hairline);
  border-block-start: 2px solid var(--hk-primary);
  border-radius: var(--hk-radius);
  background-color: var(--hk-panel-bg);
  transition: background-color var(--hk-motion-color), border-color var(--hk-motion-color);
}

.app-panel-outlined-body {
  min-block-size: 4rem;
  border: 1px solid var(--hk-primary);
  border-radius: var(--hk-radius);
}

.app-panel-title {
  color: var(--hk-accent-ink);
  transition: color var(--hk-motion-color);
}

h2.app-panel-title { color: var(--hk-text); }

.app-panel-title::before {
  content: '';
  inline-size: 10px;
  block-size: 10px;
  flex-shrink: 0;
  background-color: var(--hk-primary);
}
</style>
