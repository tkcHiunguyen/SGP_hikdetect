<script setup>
import { computed } from 'vue'

const props = defineProps({ frameInfo: Object })
const displayMetrics = computed(() => [
  { label: 'FPS', value: '--' },
  { label: 'FRAME', value: props.frameInfo?.frame_index ?? '--' },
  { label: 'EXPOSURE', value: '--', unit: 'us' },
  { label: 'GAIN', value: '--', unit: 'dB' },
  { label: 'BANDWIDTH', value: '--', unit: 'Mbps' },
  { label: 'SIZE', value: props.frameInfo ? props.frameInfo.width + ' x ' + props.frameInfo.height : '-- x --' },
])
</script>

<template>
  <header class="stream-display-header flex min-h-[var(--hk-compact-control-height)] flex-wrap items-center gap-2">
    <h2
      id="stream-display-title"
      class="m-0 flex shrink-0 items-center gap-2 text-[length:var(--hk-font-size-panel-title)] leading-tight font-bold uppercase
             before:size-2.5 before:shrink-0 before:bg-[var(--hk-primary)]"
    >
      Live View
    </h2>
    <div class="stream-display-metrics flex min-w-0 flex-1 flex-wrap justify-end gap-2" aria-label="Stream metrics">
      <div v-for="metric in displayMetrics" :key="metric.label" class="stream-display-metric">
        <span>{{ metric.label }}</span>
        <strong>{{ metric.value }}<small v-if="metric.unit"> {{ metric.unit }}</small></strong>
      </div>
    </div>
  </header>
</template>

<style scoped>
.stream-display-metric {
  display: inline-flex;
  min-height: var(--hk-compact-control-height);
  align-items: center;
  gap: .5rem;
  border: 1px solid var(--hk-hairline);
  border-radius: var(--hk-radius);
  padding: 0 .625rem;
  color: var(--hk-text);
  font-size: .6875rem;
  font-weight: 700;
  line-height: 1;
  white-space: nowrap;
  cursor: default;
  user-select: none;
  background: linear-gradient(90deg, var(--hk-primary), var(--hk-green-light)) left center / 0% 100% no-repeat;
  transition: background-size var(--hk-motion-slide) var(--hk-motion-ease-out),
              border-color var(--hk-motion-fast), color var(--hk-motion-fast);
}

@media (hover: hover) {
  .stream-display-metric:hover {
    background-size: 100% 100%;
    border-color: var(--hk-green-light);
    color: var(--hk-black);
  }
}

.stream-display-metric strong { font-weight: inherit; }
.stream-display-metric small { font-size: .9em; }
</style>
