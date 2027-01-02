<script setup>
import { nextTick, useTemplateRef, watch } from 'vue'
import AppButton from './AppButton.vue'
import { useToast } from './useToast.js'

const { toasts, dismiss, pause, resume } = useToast()
const toastRegion = useTemplateRef('toastRegion')

function promoteRegion() {
  const element = toastRegion.value
  if (!element || typeof element.showPopover !== 'function' || !toasts.value.length) return
  try {
    if (element.matches(':popover-open')) element.hidePopover()
    element.showPopover()
  } catch { /* Ignore detached element or unsupported popover state */ }
}

function hideRegionIfEmpty() {
  const element = toastRegion.value
  if (!element || typeof element.hidePopover !== 'function' || toasts.value.length) return
  try {
    if (element.matches(':popover-open')) element.hidePopover()
  } catch { /* Ignore detached element or unsupported popover state */ }
}

// Promote once after Vue's post-flush (after any modal showModal() in the same tick) to avoid bounce flicker.
watch(
  () => toasts.value.map(item => item.id).join(','),
  ids => {
    if (!ids) return
    nextTick(promoteRegion)
  },
  { flush: 'post', immediate: true },
)

// Toast dismissal and hover timer control.
function handleDismiss(id) { dismiss(id) }
function handlePause(id) { pause(id) }
function handleResume(id) { resume(id) }
function handleAfterLeave() { hideRegionIfEmpty() }
</script>

<template>
  <Teleport to="body">
    <div
      ref="toastRegion"
      popover="manual"
      role="region"
      aria-label="Notifications"
      class="toast-region pointer-events-none fixed right-4 bottom-4 z-50 w-[min(17.5rem,calc(100vw-2rem))]"
    >
      <TransitionGroup
        name="toast"
        tag="div"
        class="toast-stack flex flex-col gap-2"
        @after-leave="handleAfterLeave"
      >
        <article
          v-for="item in toasts"
          :key="item.id"
          class="toast-card pointer-events-auto relative grid grid-cols-[4px_auto_minmax(0,1fr)_auto] items-center gap-2.5 overflow-hidden rounded-[10px] px-2.5 pt-2 pb-2.5 select-none"
          :data-tone="item.tone"
          :data-paused="item.paused || undefined"
          :role="item.tone === 'error' ? 'alert' : 'status'"
          :aria-live="item.tone === 'error' ? 'assertive' : 'polite'"
          @pointerenter="handlePause(item.id)"
          @pointerleave="handleResume(item.id)"
        >
          <span class="toast-bar my-0.5 self-stretch rounded-full" aria-hidden="true" />

          <span class="toast-icon grid size-5.5 shrink-0 place-items-center rounded-full" aria-hidden="true">
            <svg v-if="item.tone === 'success'" viewBox="0 0 20 20" class="size-3" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round" stroke-linejoin="round">
              <path d="M4.5 10.4 8.2 14l7.3-7.6" />
            </svg>
            <svg v-else-if="item.tone === 'warning'" viewBox="0 0 20 20" class="size-3" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round">
              <path d="M10 5.5v5.6M10 14.4h.01" />
            </svg>
            <svg v-else-if="item.tone === 'error'" viewBox="0 0 20 20" class="size-3" fill="none" stroke="currentColor" stroke-width="2.8" stroke-linecap="round">
              <path d="m6 6 8 8m0-8-8 8" />
            </svg>
            <svg v-else viewBox="0 0 20 20" class="size-3" fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round">
              <path d="M10 9v5.2M10 5.6h.01" />
            </svg>
          </span>

          <div class="min-w-0">
            <p class="toast-title m-0 text-[length:var(--hk-font-size-panel-title)] leading-tight font-bold">
              {{ item.title }}
            </p>
            <p
              v-if="item.message"
              class="toast-message m-0 mt-0.5 text-[length:var(--hk-font-size-panel-body)] leading-tight wrap-anywhere tabular-nums"
            >
              {{ item.message }}
            </p>
          </div>

          <AppButton
            variant="ghost"
            icon-only
            compact
            class="toast-close -me-0.5 self-start shrink-0"
            text-color="var(--hk-stone)"
            hover-color="color-mix(in srgb, var(--hk-charcoal) 8%, transparent)"
            hover-text-color="var(--hk-charcoal)"
            aria-label="Dismiss notification"
            @click="handleDismiss(item.id)"
          >
            ×
          </AppButton>

          <span v-if="item.durationMs > 0" class="toast-track pointer-events-none absolute inset-x-0 bottom-0 h-[3px]" aria-hidden="true">
            <span
              class="toast-progress block h-full"
              :style="{ '--toast-duration': `${item.durationMs}ms` }"
            />
          </span>
        </article>
      </TransitionGroup>
    </div>
  </Teleport>
</template>

<style scoped>
.toast-region {
  inset: auto 1rem 1rem auto;
  margin: 0;
  padding: 0;
  border: 0;
  background: transparent;
  overflow: visible;
}

.toast-card {
  --toast-accent: var(--hk-primary);
  --toast-halo: color-mix(in srgb, var(--hk-primary) 24%, transparent);
  background: var(--hk-white);
  color: var(--hk-charcoal);
  box-shadow: 0 10px 24px rgb(0 0 0 / .16), 0 2px 6px rgb(0 0 0 / .08);
  contain: layout style;
}

.toast-card[data-tone='warning'] {
  --toast-accent: var(--hk-toast-warning);
  --toast-halo: color-mix(in srgb, var(--hk-toast-warning) 24%, transparent);
}

.toast-card[data-tone='error'] {
  --toast-accent: var(--hk-toast-error);
  --toast-halo: color-mix(in srgb, var(--hk-toast-error) 24%, transparent);
}

.toast-bar { background: var(--toast-accent); }

.toast-icon {
  background: var(--toast-accent);
  color: var(--hk-white);
  box-shadow: 0 0 0 3px var(--toast-halo);
  will-change: transform;
  animation: toast-icon-pop 420ms cubic-bezier(.34, 1.56, .64, 1) 100ms both;
}

.toast-title { color: var(--toast-accent); }
.toast-message { color: var(--hk-toast-body); }

.toast-close {
  min-width: 1.25rem;
  min-height: 1.25rem;
  font-size: .95rem;
  line-height: 1;
}

.toast-track { background: var(--toast-halo); }

.toast-progress {
  background: var(--toast-accent);
  transform-origin: left center;
  will-change: transform;
  animation: toast-countdown var(--toast-duration, 4000ms) linear forwards;
}

.toast-card[data-paused] .toast-progress { animation-play-state: paused; }

.toast-enter-active {
  will-change: transform, opacity;
  animation: toast-slide-bounce-in 440ms cubic-bezier(.22, 1.32, .36, 1) both;
}

.toast-leave-active {
  will-change: transform, opacity;
  animation: toast-slide-out 260ms cubic-bezier(.55, -.28, .85, .36) both;
}

.toast-move {
  transition: transform 300ms cubic-bezier(.22, 1.25, .36, 1);
}

@media (prefers-reduced-motion: reduce) {
  .toast-enter-active,
  .toast-leave-active,
  .toast-move,
  .toast-icon {
    animation-duration: 0.01ms;
    transition-duration: 0.01ms;
  }
}

@keyframes toast-slide-bounce-in {
  from { opacity: 0; transform: translate3d(calc(100% + 24px), 0, 0); }
  to { opacity: 1; transform: translate3d(0, 0, 0); }
}

@keyframes toast-slide-out {
  from { opacity: 1; transform: translate3d(0, 0, 0); }
  to { opacity: 0; transform: translate3d(calc(100% + 24px), 0, 0); }
}

@keyframes toast-icon-pop {
  from { transform: scale3d(.55, .55, 1); }
  to { transform: scale3d(1, 1, 1); }
}

@keyframes toast-countdown {
  from { transform: scale3d(1, 1, 1); }
  to { transform: scale3d(0, 1, 1); }
}
</style>
