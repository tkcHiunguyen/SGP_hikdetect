<script setup>
import { computed, onActivated, onDeactivated, onUnmounted, ref, watch } from 'vue'

const TICK_INTERVAL_MS = 250

const props = defineProps({
  startedAtUnixMs: { type: Number, default: null },
})

const nowMs = ref(Date.now())
let timer
let active = true

function syncClock() {
  nowMs.value = Date.now()
}

function stopClock() {
  clearInterval(timer)
  timer = undefined
}

function startClock() {
  syncClock()
  stopClock()
  timer = setInterval(syncClock, TICK_INTERVAL_MS)
}

// Keep the elapsed counter accurate across page switches without ticking while KeepAlive-hidden.
watch(() => props.startedAtUnixMs, () => {
  if (active) startClock()
}, { immediate: true })

onActivated(() => {
  active = true
  startClock()
})

onDeactivated(() => {
  active = false
  stopClock()
})

onUnmounted(stopClock)

const elapsedLabel = computed(() => {
  const start = props.startedAtUnixMs ?? nowMs.value
  const totalSeconds = Math.max(0, Math.floor((nowMs.value - start) / 1000))
  const hours = Math.floor(totalSeconds / 3600)
  const minutes = Math.floor((totalSeconds % 3600) / 60)
  const seconds = totalSeconds % 60
  const pad = value => String(value).padStart(2, '0')
  return hours > 0 ? `${pad(hours)}:${pad(minutes)}:${pad(seconds)}` : `${pad(minutes)}:${pad(seconds)}`
})
</script>

<template>
  <div
    class="recording-overlay pointer-events-none inline-flex items-center gap-2 rounded-[var(--hk-radius)] px-2.5 py-1.5 select-none"
    role="status"
    aria-label="Recording active"
  >
    <span class="recording-dot relative inline-flex size-2.5 shrink-0 items-center justify-center" aria-hidden="true">
      <span class="recording-ring absolute inset-0 rounded-full" />
      <span class="recording-core relative size-2 rounded-full" />
    </span>
    <span class="recording-tag text-[.6875rem] font-bold tracking-widest uppercase">REC</span>
    <span class="recording-divider h-3 w-px" aria-hidden="true" />
    <span class="recording-time text-[length:var(--hk-font-size-panel-body)] font-bold tabular-nums">
      {{ elapsedLabel }}
    </span>
  </div>
</template>

<style scoped>
.recording-overlay {
  border: 1px solid var(--hk-danger-border);
  border-inline-start: 3px solid var(--hk-danger-border);
  background: var(--hk-charcoal);
  color: var(--hk-white);
  box-shadow: 0 2px 8px rgb(0 0 0 / .45);
}

.recording-core { background: var(--hk-danger-border); }

.recording-ring {
  background: var(--hk-danger-border);
  animation: recording-pulse 1.4s cubic-bezier(0, 0, .2, 1) infinite;
}

.recording-tag { color: var(--hk-danger-border); }
.recording-divider { background: #3a3a3a; }
.recording-time { letter-spacing: .04em; }

@keyframes recording-pulse {
  0% { transform: scale(.9); opacity: .8; }
  75%, 100% { transform: scale(2.2); opacity: 0; }
}
</style>
