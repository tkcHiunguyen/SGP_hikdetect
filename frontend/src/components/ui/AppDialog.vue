<script setup>
import { useId, useTemplateRef, watchPostEffect } from 'vue'
import AppButton from './AppButton.vue'
import AppIcon from './AppIcon.vue'
import AppSpinner from './AppSpinner.vue'

defineProps({
  title: { type: String, required: true },
  notice: Boolean,
  icon: String,
  iconMotion: String,
  loading: Boolean,
})
const open = defineModel('open', { type: Boolean, default: false })
const dialog = useTemplateRef('dialog')
const titleId = useId()

watchPostEffect(() => {
  const element = dialog.value
  if (!element || element.open === open.value) return
  if (open.value) element.showModal()
  else element.close()
})

// Close button and Escape. Ignore a delayed close event if the dialog has reopened.
function handleClose(event) {
  if (!event.currentTarget.open) open.value = false
}
</script>

<template>
  <div
    v-if="notice"
    v-show="open"
    class="app-notice absolute inset-0 grid place-items-center overflow-hidden rounded-[inherit]"
    role="status"
    aria-atomic="true"
    @animationend.self="open = false"
  >
    <div class="notice-content flex flex-col items-center gap-2">
      <span v-if="icon" class="notice-dial relative grid size-12 shrink-0 place-items-center rounded-full">
        <AppIcon :src="icon" :hover-motion="iconMotion" size="lg" />
      </span>
      <span class="text-center text-sm font-bold">
        {{ title }} <strong class="notice-value whitespace-nowrap text-lg tabular-nums"><slot /></strong>
      </span>
    </div>
  </div>
  <dialog
    v-else
    ref="dialog"
    class="app-dialog"
    :class="{ 'app-dialog-loading': loading }"
    :aria-labelledby="titleId"
    @cancel="loading && $event.preventDefault()"
    @close="handleClose"
  >
    <div v-if="loading" class="grid place-items-center gap-4 py-3 text-center">
      <AppSpinner large color="var(--hk-accent-ink)" aria-hidden="true" />
      <h2 :id="titleId" class="m-0 min-w-0 text-base font-bold text-balance wrap-anywhere">{{ title }}</h2>
    </div>
    <template v-else>
      <header class="mb-3 flex items-center justify-between gap-4">
        <h2 :id="titleId" class="m-0 text-lg font-bold">{{ title }}</h2>
        <AppButton variant="ghost" compact icon-only aria-label="Close" @click="open = false">
          <span aria-hidden="true">×</span>
        </AppButton>
      </header>
      <slot />
      <footer v-if="$slots.actions" class="mt-4 flex flex-wrap justify-end gap-2">
        <slot name="actions" />
      </footer>
    </template>
  </dialog>
</template>

<style scoped>
.app-dialog {
  width: min(var(--hk-content-width), calc(100% - 2rem));
  max-height: calc(100% - 2rem);
  margin: auto;
  padding: 1rem;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  background: var(--hk-surface-soft);
  color: var(--hk-text);
}

.app-dialog::backdrop {
  background: var(--hk-dialog-backdrop);
}

.app-dialog-loading {
  max-width: var(--hk-loading-dialog-width);
  border-radius: var(--hk-card-radius);
  cursor: default;
}

.app-dialog-loading::backdrop { cursor: default; }

.app-notice {
  container-type: size;
  color: var(--hk-ink);
  background: radial-gradient(ellipse at center, var(--hk-page-bg), color-mix(in srgb, var(--hk-page-bg) 62%, transparent));
  backdrop-filter: blur(5px);
  animation: notice var(--hk-motion-notice) ease-in-out both;
}

.notice-dial, .notice-value { color: var(--hk-accent-ink); }
.notice-dial {
  background: color-mix(in srgb, var(--hk-primary) 12%, transparent);
  box-shadow: 0 0 24px color-mix(in srgb, var(--hk-primary) 16%, transparent);
}

.notice-dial::before {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: inherit;
  background: conic-gradient(from 30deg, transparent, var(--hk-primary));
  mask: radial-gradient(closest-side, transparent calc(100% - 2px), var(--hk-black) calc(100% - 1.5px));
  animation: sweep var(--hk-motion-notice) linear;
}

@container (height < 6rem) {
  .notice-content { flex-direction: row; }
  .notice-dial { width: 2rem; height: 2rem; }
}

@keyframes sweep { to { transform: rotate(1turn); } }

@keyframes notice {
  0%, 100% { opacity: 0; }
  10%, 55% { opacity: 1; }
}
</style>
